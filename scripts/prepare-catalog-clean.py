"""Validate an interim handoff and prepare a URL-keyed, database-bound plan.

Reads CSV with the standard RFC4180 parser. Does not modify a database.
"""
import argparse
import collections
import csv
import hashlib
import json
from pathlib import Path
from urllib.parse import quote, urlsplit

EXPECTED = {
    'parts_clean': 593996, 'changes_manufacturer': 177,
    'changes_partnumber': 163, 'changes_category': 7408,
    'redirects_301': 221, 'delete_list': 6, 'review_list': 3225,
    'es_parts': 513, 'lifecycle_vs_site_status': 106318,
    'coverage_final': 328, 'stratix_v_lifecycle_patch': 3515,
}
SAFE = "-_.!~*'()"
ORIGIN = 'https://fpgacenter.com'


def product_url(mfr, pn):
    return f'{ORIGIN}/product/{mfr}/{quote(pn, safe=SAFE)}'


def path(url):
    parsed = urlsplit(url)
    if parsed.scheme != 'https' or parsed.netloc != 'fpgacenter.com' or parsed.query or parsed.fragment:
        raise ValueError(f'Invalid catalogue URL: {url}')
    return parsed.path


def read_csv(root, name):
    with (root / 'data' / f'{name}.csv').open(encoding='utf-8', newline='') as fh:
        yield from csv.DictReader(fh)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--package', default='data/catalog-clean/interim_20261013')
    ap.add_argument('--inventory', default='output/catalog-clean')
    ap.add_argument('--out', default='output/catalog-clean/prepared')
    ap.add_argument('--category-map', help='Approved product_type -> category slug JSON')
    ap.add_argument('--expected-counts', help='Expected count JSON for a later batch')
    ap.add_argument('--hold-redirects', help='URL -> reason JSON for redirects requiring manual review')
    args = ap.parse_args()
    root, inventory_dir, out = map(Path, (args.package, args.inventory, args.out))
    out.mkdir(parents=True, exist_ok=True)
    counts = json.loads(Path(args.expected_counts).read_text(encoding='utf-8')) if args.expected_counts else EXPECTED
    held = json.loads(Path(args.hold_redirects).read_text(encoding='utf-8')) if args.hold_redirects else {}
    held_reviews = []
    inventory = {}
    with (inventory_dir / 'inventory.jsonl').open(encoding='utf-8') as fh:
        for line in fh:
            row = json.loads(line)
            if row['url'] in inventory: raise ValueError('Duplicate inventory URL')
            inventory[row['url']] = row
    categories = json.loads((inventory_dir / 'categories.json').read_text(encoding='utf-8'))
    manufacturers = json.loads((inventory_dir / 'manufacturers.json').read_text(encoding='utf-8'))
    names = {m['slug']: m['name'] for m in manufacturers}
    new_manufacturers = {
        'amd': 'AMD', 'sk-hynix': 'SK hynix', 'critical-link': 'Critical Link',
    }
    names.update({k: v for k, v in new_manufacturers.items() if k not in names})
    approved_map = json.loads(Path(args.category_map).read_text(encoding='utf-8')) if args.category_map else {}
    category_slugs = {c['slug'] for c in categories} | {'boards-modules-accessories'}
    if set(approved_map.values()) - category_slugs: raise ValueError('Category map references nonexistent categories')
    auxiliary = {name: list(read_csv(root, name)) for name in EXPECTED if name != 'parts_clean'}
    fixes = {
        'manufacturer': {r['url']: r for r in auxiliary['changes_manufacturer'] if r['action'] == 'fix'},
        'partnumber': {r['url']: r for r in auxiliary['changes_partnumber'] if r['action'] == 'fix'},
        'category': {r['url']: r for r in auxiliary['changes_category'] if r['action'] == 'fix'},
    }
    patch = {r['url']: r for r in auxiliary['stratix_v_lifecycle_patch']}
    redirects = {r['old_url']: r for r in auxiliary['redirects_301']}
    if set(held) - redirects.keys(): raise ValueError('Held URL is not a supplied redirect')
    for url in held: del redirects[url]
    for row in auxiliary['delete_list']:
        if row['url'] in redirects: raise ValueError('Duplicate delete/redirect source')
        redirects[row['url']] = {'old_url': row['url'], 'new_url': row['recommended_redirect'], 'type': 'delete', 'reason_code': row['reason_code']}
    seen, destinations = set(), set()
    staged_counts = collections.Counter()
    actions, lifecycles, applied_fields = collections.Counter(), collections.Counter(), collections.Counter()
    missing, missing_actionable, withheld_categories = [], [], collections.Counter()
    invalid_review_urls = []
    redirect_targets = set(r['new_url'] for r in redirects.values() if r['type'] != 'delete')
    target_rows = {}
    digest = hashlib.sha256()
    with (out / 'staging.jsonl').open('w', encoding='utf-8') as stage, (out / 'plan.jsonl').open('w', encoding='utf-8') as plan:
        def write_stage(kind, key, row):
            record = json.dumps({'kind': kind, 'url': key, 'payload': row}, ensure_ascii=False, separators=(',', ':'))
            stage.write(record + '\n'); digest.update(record.encode('utf-8')); staged_counts[kind] += 1

        for row in read_csv(root, 'parts_clean'):
            url, action = row['url'], row['action']
            if url in seen: raise ValueError(f'Duplicate URL: {url}')
            seen.add(url)
            try:
                path(url)
                if product_url(row['manufacturer_orig'], row['part_number_orig']) != url: raise ValueError(f'Original URL encoding mismatch: {url}')
            except ValueError:
                parsed = urlsplit(url)
                if action != 'review' or parsed.scheme != 'https' or parsed.netloc != 'fpgacenter.com': raise
                # Keep malformed scraped review URLs as audit keys, never as
                # routes or mutation targets. A '#' in an HTML entity is not
                # an encoded catalogue URL and must not be silently repaired.
                invalid_review_urls.append(url)
            if action not in {'keep', 'fix', 'review', 'redirect', 'delete'}: raise ValueError('Unknown action')
            if row['new_url'] and action != 'redirect' and row['new_url'] != product_url(row['manufacturer_clean'], row['part_number_clean']): raise ValueError('New URL encoding mismatch')
            if 'MFR_PREFIX_ANOMALY' in row['reason_codes'] and action not in {'review', 'delete', 'redirect'}: raise ValueError('Unsafe manufacturer anomaly action')
            write_stage('parts_clean', url, row)
            actions[action] += 1; lifecycles[row['lifecycle']] += 1
            if url in redirect_targets: target_rows[url] = row
            if row['new_url'] in redirect_targets: target_rows[row['new_url']] = row
            if url in patch and (row['lifecycle'] != 'Obsolete/Discontinued' or row['lifecycle_confidence'] != 'high'): raise ValueError('Stratix V patch not incorporated')
            original = inventory.get(url)
            if not original:
                missing.append(url)
                if action in {'fix', 'delete', 'redirect'}: missing_actionable.append({'url': url, 'action': action})
                continue
            if url in held:
                held_reviews.append({'url': url, 'manufacturer_orig': row['manufacturer_orig'],
                    'part_number_orig': row['part_number_orig'], 'manufacturer_clean': row['manufacturer_clean'],
                    'part_number_clean': row['part_number_clean'], 'product_type': row['product_type'],
                    'review_reasons': 'HANDOFF_REDIRECT_REVIEW', 'reason': held[url], 'notes': row['new_url']})
                continue
            if action == 'review': continue  # No mutation, including lifecycle/ES.
            update = {}
            if action in {'fix', 'redirect'}:
                if url in fixes['manufacturer']:
                    proposed = fixes['manufacturer'][url]['manufacturer_proposed']
                    if proposed not in names: raise ValueError(f'Missing approved manufacturer: {proposed}')
                    update['manufacturer'] = names[proposed]
                if url in fixes['partnumber']: update['partNumber'] = fixes['partnumber'][url]['part_number_clean']
                if url in fixes['category']:
                    pt = fixes['category'][url]['product_type']
                    update['productType'] = pt
                    if pt.startswith('Non-chip:'): update['_categorySlug'] = 'boards-modules-accessories'
                    elif pt in approved_map: update['_categorySlug'] = approved_map[pt]
                    else: withheld_categories[pt] += 1
            if action not in {'delete', 'redirect'}:
                if row['lifecycle'] not in {'Not assessed', ''}:
                    update.update(lifecycle=row['lifecycle'], lifecycleConfidence=row['lifecycle_confidence'], lifecycleBasis=row['lifecycle_basis'])
                    lc, confidence = row['lifecycle'].lower(), row['lifecycle_confidence']
                    if confidence in {'high', 'medium'}:
                        if 'obsolete' in lc or 'discontinued' in lc: update['status'] = 'obsolete'
                        elif lc.startswith('legacy'): update['status'] = 'nrnd'
                        elif lc.startswith('mature'): update['status'] = 'mature'
                        elif lc.startswith('active'): update['status'] = 'active'
                    elif confidence == 'low' and original['status'] == 'active' and any(x in lc for x in ('obsolete', 'discontinued', 'legacy')):
                        update['status'] = 'unknown'
                if row['family_method'].startswith('rule-') and row['family']: update['catalogFamily'] = row['family']
                if row['es_flag'] == 'Y': update['engineeringSample'] = True
                if row['pn_syntax']: update['pnSyntax'] = row['pn_syntax']
                if url in patch: update['pdnReplacement'] = patch[url]['pdn_replacement'] or None
            redir = redirects.get(url)
            if redir:
                if redir['type'] == 'delete': update.update(catalogState='deleted', indexable=False, sitemapEligible=False)
                elif redir['type'].startswith('duplicate'):
                    update.update(catalogState='merged', indexable=False, sitemapEligible=False)
                    update['_canonicalUrl'] = redir['new_url']
                else:
                    update['partNumber'] = row['part_number_clean']
                    if row['manufacturer_clean'] not in names: raise ValueError('Missing manufacturer for renamed URL')
                    update['manufacturer'] = names[row['manufacturer_clean']]
            if update:
                plan.write(json.dumps({'url': url, 'productId': original['id'], 'expectedPartNumber': original['partNumber'], 'expectedManufacturer': original['manufacturer'], 'action': action, 'update': update}, ensure_ascii=False) + '\n')
                applied_fields.update(update.keys())
        for kind, rows in auxiliary.items():
            keys = set()
            for row in rows:
                key = row.get('url') or row.get('old_url') or row.get('manufacturer')
                if not key or key in keys: raise ValueError(f'Invalid/duplicate key in {kind}')
                keys.add(key); write_stage(kind, key, row)
    for kind, expected in counts.items():
        if staged_counts[kind] != expected: raise ValueError(f'{kind}: {staged_counts[kind]} != {expected}')
    redirect_plan = []
    for old, row in redirects.items():
        target = row['new_url']
        if old == target or target in redirects: raise ValueError('Self redirect or chain')
        if old not in seen: raise ValueError('Redirect source missing from master')
        if row['type'] != 'delete' and target not in seen and target not in target_rows and target not in inventory: raise ValueError(f'Missing canonical target: {target}')
        redirect_plan.append({'oldPath': path(old), 'newPath': path(target), 'sourceUrl': old, 'targetUrl': target, 'type': row['type'], 'targetProductId': inventory.get(target, {}).get('id') or inventory.get(target_rows.get(target, {}).get('url'), {}).get('id')})
    if approved_map:
        digest.update(json.dumps(approved_map, sort_keys=True).encode('utf-8'))
    if held:
        digest.update(json.dumps(held, sort_keys=True).encode('utf-8'))
    report = {
        'batchId': root.name, 'digest': digest.hexdigest(), 'counts': dict(staged_counts),
        'actions': dict(actions), 'lifecycles': dict(lifecycles), 'inventoryCount': len(inventory),
        'matched': len(seen) - len(missing), 'unmatched': len(missing),
        'joinRate': (len(seen) - len(missing)) / len(seen),
        'redirects': len(redirect_plan), 'unmatchedActionable': len(missing_actionable),
        'plannedFields': dict(applied_fields), 'categoryMappingPending': dict(withheld_categories),
        'newManufacturers': {k: v for k, v in new_manufacturers.items() if k not in {m['slug'] for m in manufacturers}},
        'heldRedirects': held_reviews,
        'invalidReviewUrls': invalid_review_urls,
        'preparedFiles': {name: hashlib.sha256((out / name).read_bytes()).hexdigest() for name in ('staging.jsonl', 'plan.jsonl')},
    }
    for name, value in [('manifest', report), ('redirects', redirect_plan), ('unmatched', missing), ('unmatched-actionable', missing_actionable)]:
        (out / f'{name}.json').write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps(report, ensure_ascii=True, indent=2))
    if report['joinRate'] < .99: raise SystemExit('STOP: URL join rate below 99%; database updates prohibited.')


if __name__ == '__main__': main()
