"""Read-only reconciliation of the 2026-10-18 workbook, CSVs and prior batch."""
import collections
import csv
import hashlib
import json
from decimal import Decimal
from pathlib import Path
import openpyxl

ROOT = Path('data/catalog-clean/interim_20261018')
OLD = Path('data/catalog-clean/interim_20261013')
OUT = Path('output/catalog-clean/20261018')
OUT.mkdir(parents=True, exist_ok=True)


def rows(root, name):
    with (root / 'data' / f'{name}.csv').open(encoding='utf-8', newline='') as f:
        yield from csv.DictReader(f)


counts = {p.stem: sum(1 for _ in rows(ROOT, p.stem)) for p in (ROOT / 'data').glob('*.csv')}
expected = dict(parts_clean=685118, changes_manufacturer=209, changes_partnumber=213,
                changes_category=17763, redirects_301=265, delete_list=6, review_list=14125,
                es_parts=744, lifecycle_vs_site_status=376730, coverage_final=328,
                stratix_v_lifecycle_patch=3515)
assert counts == expected, counts
workbook = openpyxl.load_workbook(ROOT / 'data/fpgacenter_clean.xlsx', read_only=True, data_only=True)
checks = {}
for sheet, source in [(n, n) for n in ('redirects_301', 'delete_list', 'review_list',
                                      'changes_manufacturer', 'changes_partnumber', 'changes_category', 'es_parts')] + [('coverage', 'coverage_final'), ('parts_changed_rows', 'parts_clean')]:
    values = iter(workbook[sheet].values)
    headers = next(values)
    expected_rows = rows(ROOT, source)
    if source == 'parts_clean':
        expected_rows = (r for r in expected_rows if r['action'] != 'keep')
    count = 0
    for r in expected_rows:
        actual = next(values)
        for key, value in zip(headers, actual):
            # CSVs preserve textual values; Excel may use numeric count cells.
            if isinstance(value, (int, float)):
                assert Decimal(str(value)) == Decimal(r[key]), (sheet, count + 2, key)
            else:
                assert str(value if value is not None else '') == r[key], (sheet, count + 2, key)
        count += 1
    assert next(values, None) is None, sheet
    checks[sheet] = count
workbook.close()
previous = {r['url']: r['action'] for r in rows(OLD, 'parts_clean')}
actions, transitions = collections.Counter(), collections.Counter()
seen, added = set(), 0
for r in rows(ROOT, 'parts_clean'):
    assert r['url'] not in seen
    seen.add(r['url']); actions[r['action']] += 1
    if r['url'] not in previous:
        added += 1
    elif previous[r['url']] != r['action']:
        transitions[previous[r['url']] + ' -> ' + r['action']] += 1
assert not (previous.keys() - seen)
assert added == 91122
report = dict(allPassed=True, counts=counts, workbookMatchedRows=checks,
              actions=actions, addedUrls=added, removedUrls=0, actionTransitions=transitions,
              unchangedStratix=True)
for n in ['data/stratix_v_lifecycle_patch.csv', 'content/gen_parts.py', 'content/check_desc.py',
          'content/sv_facts.py', 'content/stratix_v_series_page.md']:
    assert (ROOT / n).read_bytes() == (OLD / n).read_bytes(), n
for n in ['data/fpgacenter_clean.xlsx', 'data/data_quality_report.md']:
    assert (Path('C:/Users/Acer/Downloads') / Path(n).name).read_bytes() == (ROOT / n).read_bytes()
report['packageSha256'] = hashlib.sha256(Path('C:/Users/Acer/Downloads/fpgacenter_data_handoff_20261018.zip').read_bytes()).hexdigest()
(OUT / 'expected-counts.json').write_text(json.dumps(counts, indent=2), encoding='utf-8')
(OUT / 'handoff-verification.json').write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
print(json.dumps(report, ensure_ascii=True, indent=2))
