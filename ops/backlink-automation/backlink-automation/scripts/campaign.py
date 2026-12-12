#!/usr/bin/env python3
"""Local submission ledger. Standard library only; never performs network actions."""
import argparse
import csv
import hashlib
import json
import re
import sqlite3
import sys
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

ACTIONS = {"register", "login", "fill", "upload", "accept_terms", "submit"}
CHECKS = {"relevant", "real_audience", "eligible_business", "free_submission",
          "no_forced_reciprocal", "no_existing_listing", "automation_permitted"}
SECRET_KEYS = {"password", "otp", "cookie", "cookies", "token", "access_token",
               "refresh_token", "api_key", "authorization", "secret", "recovery_code"}
SCHEMA = """
CREATE TABLE IF NOT EXISTS products (
 id TEXT PRIMARY KEY, url TEXT NOT NULL UNIQUE, profile TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS targets (
 id TEXT PRIMARY KEY, product TEXT NOT NULL REFERENCES products(id),
 platform TEXT NOT NULL, url TEXT NOT NULL, source TEXT NOT NULL,
 state TEXT NOT NULL DEFAULT 'candidate', review TEXT, publication TEXT,
 updated TEXT NOT NULL, UNIQUE(product, platform));
CREATE TABLE IF NOT EXISTS grants (
 product TEXT NOT NULL REFERENCES products(id), domain TEXT NOT NULL,
 action TEXT NOT NULL, evidence TEXT NOT NULL,
 PRIMARY KEY(product, domain, action));
CREATE TABLE IF NOT EXISTS attempts (
 id INTEGER PRIMARY KEY AUTOINCREMENT, target TEXT NOT NULL REFERENCES targets(id),
 action TEXT NOT NULL, outcome TEXT, evidence TEXT, started TEXT NOT NULL, finished TEXT);
CREATE UNIQUE INDEX IF NOT EXISTS one_active_attempt
 ON attempts(target) WHERE outcome IS NULL;
CREATE TABLE IF NOT EXISTS events (
 id INTEGER PRIMARY KEY AUTOINCREMENT, target TEXT, kind TEXT NOT NULL,
 payload TEXT NOT NULL, time TEXT NOT NULL);
"""


def now():
    return datetime.now(timezone.utc).isoformat()


def dump(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True)


def require(condition, message):
    if not condition:
        raise ValueError(message)


def domain(value):
    value = value.strip().lower().rstrip(".")
    require(bool(value) and not any(c in value for c in "/:@?#* "), "Invalid exact domain")
    value = value.encode("idna").decode("ascii")
    require(bool(re.fullmatch(r"[a-z0-9.-]+", value)), "Invalid domain")
    return value[4:] if value.startswith("www.") else value


def canonical(value):
    u = urlsplit(value.strip())
    require(u.scheme.lower() in {"http", "https"} and u.hostname, "HTTP(S) URL required")
    require(not u.username and not u.password, "Credential-bearing URLs are not allowed")
    host = u.hostname.encode("idna").decode("ascii").lower().rstrip(".")
    require(":" not in host and bool(re.fullmatch(r"[a-z0-9.-]+", host)), "Use a public hostname")
    port = u.port
    netloc = host if not port or (u.scheme.lower(), port) in {("https", 443), ("http", 80)} else f"{host}:{port}"
    pairs = []
    for key, val in parse_qsl(u.query, keep_blank_values=True):
        low = key.lower()
        require(low not in SECRET_KEYS | {"code", "signature", "session", "sessionid", "auth", "key"},
                "Do not store tokenized/authentication URLs")
        if low.startswith("utm_") or low in {"gclid", "fbclid", "msclkid"}:
            continue
        pairs.append((key, val))
    return urlunsplit((u.scheme.lower(), netloc, u.path or "/", urlencode(sorted(pairs)), ""))


def validate_payload(value):
    if isinstance(value, dict):
        for key, val in value.items():
            require(key.lower() not in SECRET_KEYS, f"Secret field is not allowed: {key}")
            validate_payload(val)
    elif isinstance(value, list):
        for val in value:
            validate_payload(val)
    elif isinstance(value, str):
        require(not re.search(r"(?i)bearer\s+\S+|-----BEGIN .*PRIVATE KEY", value),
                "Secret-looking value is not allowed")


def evidence(data):
    ref = data.get("evidence", "")
    require(isinstance(ref, str) and bool(ref.strip()), "A real observation/authorization evidence reference is required")
    return ref.strip()


def guard_target_domain(url, allow_fpgacenter_vetted=False):
    host = (urlsplit(url).hostname or "").lower()
    if (host == "fpgacenter.com" or host.endswith(".fpgacenter.com")) and not allow_fpgacenter_vetted:
        raise ValueError(
            "Bulk directory campaigns are disabled for fpgacenter.com to prevent link-spam signals; "
            "pass --allow-fpgacenter-vetted only for manually vetted industry directories."
        )


class Ledger:
    def __init__(self, path):
        self.conn = sqlite3.connect(path, timeout=15)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA foreign_keys=ON")
        self.conn.executescript(SCHEMA)

    def close(self):
        self.conn.close()

    def event(self, target, kind, data):
        self.conn.execute("INSERT INTO events(target,kind,payload,time) VALUES(?,?,?,?)",
                          (target, kind, dump(data), now()))

    def target(self, target_id):
        row = self.conn.execute("SELECT * FROM targets WHERE id=?", (target_id,)).fetchone()
        require(row is not None, "Unknown target ID")
        return dict(row)

    def profile(self, product):
        row = self.conn.execute("SELECT profile FROM products WHERE id=?", (product,)).fetchone()
        require(row is not None, "Unknown product ID")
        return json.loads(row[0])

    def state(self, target, state):
        self.conn.execute("UPDATE targets SET state=?,updated=? WHERE id=?", (state, now(), target))

    def put_product(self, data, allow_fpgacenter_vetted=False):
        product = data.get("id", "")
        require(bool(re.fullmatch(r"[a-z0-9][a-z0-9-]{0,63}", product)), "Invalid stable product ID")
        require(isinstance(data.get("name"), str) and data["name"].strip(), "Real product name required")
        url = canonical(data["url"])
        guard_target_domain(url, allow_fpgacenter_vetted=allow_fpgacenter_vetted)
        old = self.conn.execute("SELECT url FROM products WHERE id=?", (product,)).fetchone()
        require(old is None or old[0] == url, "Canonical identity is immutable; handle migrations explicitly")
        active = self.conn.execute("SELECT 1 FROM targets WHERE product=? AND state='in_flight'", (product,)).fetchone()
        require(active is None, "Finish active attempts before changing product facts")
        data = {**data, "url": url}
        self.conn.execute("INSERT INTO products VALUES(?,?,?) ON CONFLICT(id) DO UPDATE SET profile=excluded.profile",
                          (product, url, dump(data)))
        self.event(None, "product", {"product": product, "profile_sha256": hashlib.sha256(dump(data).encode()).hexdigest()})
        return {"product": product, "url": url}

    def import_targets(self, product, rows, allow_fpgacenter_vetted=False):
        profile = self.profile(product)
        guard_target_domain(profile["url"], allow_fpgacenter_vetted=allow_fpgacenter_vetted)
        added, duplicates = [], []
        for row in rows:
            url = canonical(row["url"])
            platform = domain(row.get("platform_domain") or urlsplit(url).hostname)
            existing = self.conn.execute("SELECT id FROM targets WHERE product=? AND platform=?", (product, platform)).fetchone()
            if existing:
                duplicates.append(existing[0])
                continue
            target_id = hashlib.sha256(f"{product}|{platform}".encode()).hexdigest()[:20]
            self.conn.execute("INSERT INTO targets(id,product,platform,url,source,updated) VALUES(?,?,?,?,?,?)",
                              (target_id, product, platform, url, row.get("source", "user-list"), now()))
            self.event(target_id, "import", {"url": url, "platform": platform})
            added.append(target_id)
        return {"added": added, "duplicates": duplicates}

    def review(self, target_id, data):
        target = self.target(target_id)
        require(target["state"] in {"candidate", "ready", "excluded"}, "Cannot requeue an attempted/pending target through review")
        evidence(data)
        require(data.get("eligible") in (True, False) and isinstance(data.get("eligible"), bool), "eligible must be boolean")
        if data["eligible"]:
            require(all(data.get("checks", {}).get(k) is True for k in CHECKS), "Every required channel check must pass")
        state = "ready" if data["eligible"] else "excluded"
        self.conn.execute("UPDATE targets SET review=? WHERE id=?", (dump(data), target_id))
        self.state(target_id, state)
        self.event(target_id, "review", data)
        return {"id": target_id, "state": state}

    def grant(self, product, data, revoke=False):
        self.profile(product)
        ref = evidence(data)
        require(data.get("domains") and data.get("actions"), "Explicit domains and actions required")
        require(set(data["actions"]) <= ACTIONS, "Unknown action")
        for host in data["domains"]:
            host = domain(host)
            for action in data["actions"]:
                if revoke:
                    self.conn.execute("DELETE FROM grants WHERE product=? AND domain=? AND action=?", (product, host, action))
                else:
                    self.conn.execute("INSERT OR REPLACE INTO grants VALUES(?,?,?,?)", (product, host, action, ref))
        self.event(None, "revoke" if revoke else "grant", {"product": product, **data})
        return {"product": product, "revoked" if revoke else "granted": True}

    def check(self, target_id, actions):
        target = self.target(target_id)
        require(actions and set(actions) <= ACTIONS, "Valid actions required")
        for action in actions:
            found = self.conn.execute("SELECT 1 FROM grants WHERE product=? AND domain=? AND action=?",
                                      (target["product"], target["platform"], action)).fetchone()
            require(found is not None, f"Action lacks recorded scope: {action} on {target['platform']}")
        return {"id": target_id, "allowed": actions}

    def start(self, target_id, data):
        target = self.target(target_id)
        require(target["state"] == "ready", f"Not executable: {target['state']}")
        profile = self.profile(target["product"])
        require(profile.get("facts_verified") is True, "Product facts must be verified before mutation")
        action = data.get("action")
        require(action in {"register", "submit"}, "start action must be register or submit")
        evidence(data)
        required = {action} | ({"fill"} if action == "submit" else set()) | set(data.get("used_actions", []))
        self.check(target_id, sorted(required))
        if action == "register":
            registered = self.conn.execute("SELECT 1 FROM attempts WHERE target=? AND action='register' AND outcome='registered'", (target_id,)).fetchone()
            resolved_registration = any(json.loads(row[0]).get("registration_completed") is True for row in
                                        self.conn.execute("SELECT payload FROM events WHERE target=? AND kind='resolve'", (target_id,)))
            require(registered is None and not resolved_registration, "Registration already completed; reuse account")
        cursor = self.conn.execute("INSERT INTO attempts(target,action,started) VALUES(?,?,?)", (target_id, action, now()))
        self.state(target_id, "in_flight")
        self.event(target_id, "start", {"attempt": cursor.lastrowid, **data})
        return {"attempt": cursor.lastrowid, "id": target_id, "state": "in_flight", "action": action}

    def finish(self, attempt_id, data):
        row = self.conn.execute("SELECT * FROM attempts WHERE id=?", (attempt_id,)).fetchone()
        require(row is not None and row["outcome"] is None, "Attempt missing or already closed")
        outcome = data.get("outcome")
        allowed = {"registered", "blocked", "unknown", "failed"} if row["action"] == "register" else {"submitted", "awaiting_review", "blocked", "unknown", "failed"}
        require(outcome in allowed, "Invalid outcome for action")
        ref = evidence(data)
        require(outcome != "failed" or data.get("nonreceipt_confirmed") is True,
                "Use unknown unless non-receipt/non-creation is established")
        self.conn.execute("UPDATE attempts SET outcome=?,evidence=?,finished=? WHERE id=?", (outcome, ref, now(), attempt_id))
        state = "ready" if outcome == "registered" else outcome
        self.state(row["target"], state)
        self.event(row["target"], "finish", {"attempt": attempt_id, **data})
        return {"id": row["target"], "state": state}

    def block(self, target_id, data):
        target = self.target(target_id)
        require(target["state"] in {"candidate", "ready"}, "Finish an active attempt before blocking")
        evidence(data)
        require(data.get("reason"), "Blocker reason required")
        self.state(target_id, "blocked")
        self.event(target_id, "block", data)
        return {"id": target_id, "state": "blocked"}

    def resolve(self, target_id, data):
        target = self.target(target_id)
        require(target["state"] in {"blocked", "unknown", "failed"}, "Only blocked/unknown/failed targets can be resolved")
        evidence(data)
        state = data.get("state")
        require(state in {"ready", "candidate", "submitted", "awaiting_review", "excluded"}, "Invalid resolution state")
        if state in {"ready", "candidate"}:
            attempted = self.conn.execute("SELECT action FROM attempts WHERE target=? ORDER BY id DESC LIMIT 1", (target_id,)).fetchone()
            if attempted:
                completed_registration = attempted[0] == "register" and data.get("registration_completed") is True
                require(data.get("nonreceipt_confirmed") is True or completed_registration,
                        "Re-execution requires evidence of non-receipt; finish/verify prior work instead")
            if state == "ready":
                review = json.loads(target["review"] or "{}")
                require(review.get("eligible") is True, "Channel needs review before ready")
        self.state(target_id, state)
        self.event(target_id, "resolve", data)
        return {"id": target_id, "state": state}

    def publish(self, target_id, data):
        target = self.target(target_id)
        require(target["state"] != "in_flight", "Close active attempt before recording publication")
        evidence(data)
        require(all(data.get(k) is True for k in ("anonymous_access", "identity_matches", "visible_link")),
                "Public access, identity, and visible link observations required")
        profile = self.profile(target["product"])
        require(canonical(data["link_url"]) == profile["url"], "Observed link must match canonical product URL exactly")
        data = {**data, "public_url": canonical(data["public_url"]), "checked_at": now()}
        self.conn.execute("UPDATE targets SET publication=? WHERE id=?", (dump(data), target_id))
        self.state(target_id, "published")
        self.event(target_id, "publish", data)
        return {"id": target_id, "state": "published", "public_url": data["public_url"]}

    def observe(self, target_id, data):
        self.target(target_id)
        evidence(data)
        self.event(target_id, "observe", data)
        return {"id": target_id, "recorded": True}

    def listing(self, product=None, executable=False):
        query, params = "SELECT * FROM targets", []
        if product:
            self.profile(product)
            query += " WHERE product=?"
            params.append(product)
        rows = [dict(row) for row in self.conn.execute(query + " ORDER BY updated,id", params)]
        if executable:
            rows = [row for row in rows if row["state"] in {"candidate", "ready"}]
        for row in rows:
            for key in ("review", "publication"):
                row[key] = json.loads(row[key]) if row[key] else None
        return rows

    def report(self, product=None):
        rows = self.listing(product)
        counts = {}
        for row in rows:
            bucket = counts.setdefault(row["product"], {})
            bucket[row["state"]] = bucket.get(row["state"], 0) + 1
        return {"counts": counts, "targets": rows}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", required=True, help="Reuse a private SQLite ledger across campaigns")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("init")
    p = sub.add_parser("product"); p.add_argument("--file", required=True); p.add_argument("--allow-fpgacenter-vetted", action="store_true")
    p = sub.add_parser("import"); p.add_argument("--product", required=True); p.add_argument("--file", required=True); p.add_argument("--allow-fpgacenter-vetted", action="store_true")
    for cmd in ("grant", "revoke"):
        p = sub.add_parser(cmd); p.add_argument("--product", required=True); p.add_argument("--file", required=True)
    for cmd in ("review", "start", "block", "resolve", "publish", "observe"):
        p = sub.add_parser(cmd); p.add_argument("--id", required=True); p.add_argument("--file", required=True)
    p = sub.add_parser("finish"); p.add_argument("--attempt", type=int, required=True); p.add_argument("--file", required=True)
    p = sub.add_parser("check"); p.add_argument("--id", required=True); p.add_argument("--actions", nargs="+", required=True)
    for cmd in ("next", "report", "events", "attempts"):
        p = sub.add_parser(cmd)
        if cmd in ("next", "report"):
            p.add_argument("--product")
        else:
            p.add_argument("--id", required=True)
    args = parser.parse_args()
    ledger = None
    try:
        require(args.command == "init" or Path(args.db).is_file(), "Initialize the ledger first")
        ledger = Ledger(args.db)
        data = None
        if getattr(args, "file", None) and args.command != "import":
            data = json.loads(Path(args.file).read_text(encoding="utf-8-sig"))
            require(isinstance(data, dict), "JSON object required")
            validate_payload(data)
        with ledger.conn:
            ledger.conn.execute("BEGIN IMMEDIATE")
            cmd = args.command
            if cmd == "init":
                result = {"initialized": True}
            elif cmd == "product":
                result = ledger.put_product(data, allow_fpgacenter_vetted=args.allow_fpgacenter_vetted)
            elif cmd == "import":
                with open(args.file, encoding="utf-8-sig", newline="") as stream:
                    rows = list(csv.DictReader(stream))
                validate_payload(rows)
                result = ledger.import_targets(args.product, rows, allow_fpgacenter_vetted=args.allow_fpgacenter_vetted)
            elif cmd in {"grant", "revoke"}:
                result = ledger.grant(args.product, data, revoke=cmd == "revoke")
            elif cmd in {"review", "start", "block", "resolve", "publish", "observe"}:
                result = getattr(ledger, cmd)(args.id, data)
            elif cmd == "finish":
                result = ledger.finish(args.attempt, data)
            elif cmd == "check":
                result = ledger.check(args.id, args.actions)
            elif cmd == "next":
                result = ledger.listing(args.product, executable=True)
            elif cmd == "report":
                result = ledger.report(args.product)
            else:
                ledger.target(args.id)
                result = [dict(row) for row in ledger.conn.execute(f"SELECT * FROM {cmd} WHERE target=? ORDER BY id", (args.id,))]
        print(dump(result))
        return 0
    except (ValueError, KeyError, TypeError, OSError, sqlite3.Error) as exc:
        print(dump({"error": str(exc)}), file=sys.stderr)
        return 2
    finally:
        if ledger:
            ledger.close()


if __name__ == "__main__":
    sys.exit(main())
