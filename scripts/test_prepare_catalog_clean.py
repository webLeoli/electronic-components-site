"""Boundary tests for handoff review isolation; never connects to a DB."""
import csv
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


class PrepareTests(unittest.TestCase):
    def test_raw_reviews_and_held_redirects_never_become_mutations(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp); package = root / 'batch'; data = package / 'data'; data.mkdir(parents=True)
            inventory = root / 'inventory'; inventory.mkdir()
            fields = ['url', 'action', 'manufacturer_orig', 'manufacturer_clean', 'part_number_orig',
                      'part_number_clean', 'new_url', 'reason_codes', 'family', 'family_method',
                      'lifecycle', 'lifecycle_confidence', 'lifecycle_basis', 'es_flag', 'pn_syntax', 'product_type']
            def part(pn, action):
                r = dict.fromkeys(fields, '')
                r.update(url=f'https://fpgacenter.com/product/altera/{pn}', action=action,
                         manufacturer_orig='altera', manufacturer_clean='altera', part_number_orig=pn,
                         part_number_clean=pn, lifecycle='Not assessed')
                return r
            parts = [part(f'KEEP{i}', 'keep') for i in range(100)]
            malformed = part('A&#x27;B', 'review'); parts.append(malformed)
            review = part('REVIEW', 'review'); review.update(lifecycle='Obsolete/Discontinued', lifecycle_confidence='high', es_flag='Y'); parts.append(review)
            held = part('HELD', 'redirect'); held['new_url'] = 'https://fpgacenter.com/product/altera/TARGET'; parts.append(held)
            counts = dict.fromkeys(['parts_clean', 'changes_manufacturer', 'changes_partnumber', 'changes_category',
                                    'redirects_301', 'delete_list', 'review_list', 'es_parts', 'lifecycle_vs_site_status',
                                    'coverage_final', 'stratix_v_lifecycle_patch'], 0)
            counts.update(parts_clean=len(parts), redirects_301=1)
            for name in counts:
                content = parts if name == 'parts_clean' else [dict(old_url=held['url'], new_url=held['new_url'], type='duplicate', reason_code='check')] if name == 'redirects_301' else []
                with (data / f'{name}.csv').open('w', encoding='utf-8', newline='') as f:
                    w = csv.DictWriter(f, fieldnames=list(content[0]) if content else ['url', 'action']); w.writeheader(); w.writerows(content)
            (inventory / 'manufacturers.json').write_text('[{"slug":"altera","name":"Altera"}]')
            (inventory / 'categories.json').write_text('[]')
            (inventory / 'inventory.jsonl').write_text('\n'.join(json.dumps(dict(url=r['url'], id=i, partNumber=r['part_number_orig'], manufacturer='Altera', status='active')) for i, r in enumerate(parts) if r is not malformed))
            (root / 'counts.json').write_text(json.dumps(counts))
            (root / 'hold.json').write_text(json.dumps({held['url']: 'Manual confirmation required'}))
            args = [sys.executable, 'scripts/prepare-catalog-clean.py', '--package', str(package), '--inventory', str(inventory), '--out', str(root / 'out'), '--expected-counts', str(root / 'counts.json'), '--hold-redirects', str(root / 'hold.json')]
            result = subprocess.run(args, capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual((root / 'out/plan.jsonl').read_text(), '')
            manifest = json.loads((root / 'out/manifest.json').read_text())
            self.assertEqual(manifest['invalidReviewUrls'], [malformed['url']])
            self.assertEqual(len(manifest['heldRedirects']), 1)
            self.assertEqual(manifest['redirects'], 0)
            staged = [json.loads(l) for l in (root / 'out/staging.jsonl').read_text().splitlines()]
            self.assertEqual(next(r['payload'] for r in staged if r['url'] == held['url'])['action'], 'redirect')
            # Malformed fix URLs must still block the batch, not be repaired.
            malformed['action'] = 'fix'
            with (data / 'parts_clean.csv').open('w', newline='') as f:
                w = csv.DictWriter(f, fieldnames=fields); w.writeheader(); w.writerows(parts)
            result = subprocess.run(args, capture_output=True, text=True)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn('Invalid catalogue URL', result.stderr)


if __name__ == '__main__':
    unittest.main()
