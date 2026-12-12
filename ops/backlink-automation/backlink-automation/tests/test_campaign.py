import json
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from campaign import CHECKS, Ledger, canonical, validate_payload
from inspect_link import inspect


class CampaignTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name) / "ledger.sqlite"
        self.ledger = Ledger(self.path)
        self.profile = {"id": "brand-a", "name": "Brand A", "url": "https://brand.example/", "facts_verified": True}
        with self.ledger.conn:
            self.ledger.put_product(self.profile)
            self.target = self.ledger.import_targets("brand-a", [{"url": "https://directory.example/submit"}])["added"][0]

    def tearDown(self):
        self.ledger.close()
        self.temp.cleanup()

    def ready(self):
        self.ledger.review(self.target, {"eligible": True, "checks": {k: True for k in CHECKS}, "evidence": "test-review"})
        self.ledger.grant("brand-a", {"domains": ["directory.example"], "actions": ["register", "fill", "submit"], "evidence": "test-authorization"})

    def start(self, action="submit"):
        return self.ledger.start(self.target, {"action": action, "evidence": "test-preflight"})["attempt"]

    def test_deduplicate_by_product_platform_and_isolate_other_products(self):
        with self.ledger.conn:
            result = self.ledger.import_targets("brand-a", [{"url": "https://www.directory.example/another?utm_source=x"}])
            self.assertEqual(result["duplicates"], [self.target])
            self.ledger.put_product({**self.profile, "id": "brand-b", "url": "https://second.example/"})
            second = self.ledger.import_targets("brand-b", [{"url": "https://directory.example/submit"}])["added"][0]
            self.assertNotEqual(self.target, second)

    def test_hosted_form_explicit_platform_identity(self):
        with self.ledger.conn:
            result = self.ledger.import_targets("brand-a", [{"url": "https://forms.example/form/123", "platform_domain": "directory.example"}])
            self.assertEqual(result["duplicates"], [self.target])

    def test_canonicalization_preserves_meaning_and_rejects_secrets(self):
        self.assertEqual(canonical("HTTPS://EXAMPLE.com:443/?b=2&utm_source=x&a=1#top"), "https://example.com/?a=1&b=2")
        self.assertNotEqual(canonical("https://x.example/A"), canonical("https://x.example/a"))
        for url in ("https://user:pass@example.com/", "https://example.com/?token=secret", "javascript:alert(1)"):
            with self.assertRaises(ValueError):
                canonical(url)

    def test_no_execution_without_review_facts_and_scope(self):
        with self.assertRaises(ValueError):
            self.start()
        self.ledger.review(self.target, {"eligible": True, "checks": {k: True for k in CHECKS}, "evidence": "r"})
        with self.assertRaises(ValueError):
            self.start()
        self.ready()
        self.ledger.put_product({**self.profile, "facts_verified": False})
        with self.assertRaises(ValueError):
            self.start()

    def test_failed_quality_check_cannot_be_ready(self):
        with self.assertRaises(ValueError):
            self.ledger.review(self.target, {"eligible": True, "checks": {}, "evidence": "r"})

    def test_intent_survives_crash_and_blocks_reexecution(self):
        with self.ledger.conn:
            self.ready()
            attempt = self.start()
        self.ledger.close()
        self.ledger = Ledger(self.path)
        self.assertEqual(self.ledger.target(self.target)["state"], "in_flight")
        self.assertEqual(self.ledger.listing(executable=True), [])
        with self.assertRaises(ValueError):
            self.start()
        with self.ledger.conn:
            self.ledger.finish(attempt, {"outcome": "unknown", "evidence": "timeout-after-click"})
        with self.assertRaises(ValueError):
            self.ledger.resolve(self.target, {"state": "ready", "evidence": "not-yet-visible"})

    def test_registered_is_not_submitted_and_cannot_register_again(self):
        self.ready()
        attempt = self.start("register")
        self.ledger.finish(attempt, {"outcome": "registered", "evidence": "account-dashboard"})
        self.assertEqual(self.ledger.target(self.target)["state"], "ready")
        with self.assertRaises(ValueError):
            self.start("register")
        self.start("submit")

    def test_registration_verification_can_resume_without_new_account(self):
        self.ready()
        attempt = self.start("register")
        self.ledger.finish(attempt, {"outcome": "blocked", "evidence": "email-required"})
        self.ledger.resolve(self.target, {"state": "ready", "registration_completed": True, "evidence": "verified-account"})
        with self.assertRaises(ValueError):
            self.start("register")
        self.start("submit")

    def test_pending_submission_cannot_be_reset_by_review_or_resolve(self):
        self.ready()
        self.ledger.finish(self.start(), {"outcome": "awaiting_review", "evidence": "queue-receipt"})
        with self.assertRaises(ValueError):
            self.ready()
        with self.assertRaises(ValueError):
            self.ledger.resolve(self.target, {"state": "ready", "nonreceipt_confirmed": True, "evidence": "bad"})

    def test_failed_requires_nonreceipt_evidence(self):
        self.ready()
        attempt = self.start()
        with self.assertRaises(ValueError):
            self.ledger.finish(attempt, {"outcome": "failed", "evidence": "timeout"})
        self.ledger.finish(attempt, {"outcome": "failed", "nonreceipt_confirmed": True, "evidence": "explicit-rejection"})

    def test_publication_requires_exact_link_and_public_observation(self):
        data = {"public_url": "https://directory.example/company/a", "link_url": self.profile["url"],
                "anonymous_access": True, "identity_matches": True, "visible_link": True, "evidence": "public-page"}
        with self.assertRaises(ValueError):
            self.ledger.publish(self.target, {**data, "link_url": "https://brand.example.evil.example/"})
        with self.assertRaises(ValueError):
            self.ledger.publish(self.target, {**data, "anonymous_access": False})
        self.ledger.publish(self.target, data)
        self.assertEqual(self.ledger.report()["counts"]["brand-a"]["published"], 1)
        self.assertEqual(self.ledger.listing(executable=True), [])

    def test_revoked_scope_is_enforced(self):
        self.ready()
        self.ledger.grant("brand-a", {"domains": ["directory.example"], "actions": ["submit"], "evidence": "user-revoked"}, revoke=True)
        with self.assertRaises(ValueError):
            self.start()

    def test_transaction_rolls_back_partial_import(self):
        with self.assertRaises(ValueError):
            with self.ledger.conn:
                self.ledger.import_targets("brand-a", [{"url": "https://new.example/submit"}, {"url": "bad"}])
        self.assertEqual(len(self.ledger.listing()), 1)

    def test_secret_fields_rejected(self):
        with self.assertRaises(ValueError):
            validate_payload({"public_facts": {"password": "dont-store"}})

    def test_active_profile_update_rejected(self):
        self.ready()
        self.start()
        with self.assertRaises(ValueError):
            self.ledger.put_product({**self.profile, "name": "Different"})

    def test_second_connection_cannot_start_active_target(self):
        with self.ledger.conn:
            self.ready()
            self.start()
        other = Ledger(self.path)
        try:
            with self.assertRaises(ValueError):
                other.start(self.target, {"action": "submit", "evidence": "second-worker"})
        finally:
            other.close()


class LinkTests(unittest.TestCase):
    def test_exact_link_rel_base_and_noindex(self):
        html = '<base href="https://brand.example/"><meta name="robots" content="noindex"><a href="/?utm_source=dir" rel="ugc nofollow">Brand</a>'
        result = inspect(html, "https://directory.example/company/a", "https://brand.example/")
        self.assertEqual(len(result["matches"]), 1)
        self.assertEqual(result["matches"][0]["rel"], ["ugc", "nofollow"])
        self.assertFalse(result["indexing_verified"])
        self.assertEqual(result["robots"][0]["content"], "noindex")

    def test_decoy_template_hidden_and_redirect_links_not_verified(self):
        html = ('<template><a href="https://brand.example/">Hidden</a></template>'
                '<a hidden href="https://brand.example/">Hidden</a>'
                '<a href="https://evil.example/?next=https://brand.example/">Redirect</a>'
                '<a href="https://brand.example.evil.example/">Decoy</a>')
        self.assertEqual(inspect(html, "https://directory.example/", "https://brand.example/")["matches"], [])


class CLITests(unittest.TestCase):
    def test_real_cli_roundtrip_and_error_code(self):
        script = str(Path(__file__).resolve().parents[1] / "scripts" / "campaign.py")
        with tempfile.TemporaryDirectory() as temp:
            db = str(Path(temp) / "ledger.sqlite")
            init = subprocess.run([sys.executable, script, "--db", db, "init"], capture_output=True, text=True)
            self.assertEqual(init.returncode, 0, init.stderr)
            report = subprocess.run([sys.executable, script, "--db", db, "report"], capture_output=True, text=True)
            self.assertEqual(json.loads(report.stdout)["counts"], {})
            bad = subprocess.run([sys.executable, script, "--db", db, "check", "--id", "missing", "--actions", "submit"], capture_output=True, text=True)
            self.assertEqual(bad.returncode, 2)


if __name__ == "__main__":
    unittest.main()
