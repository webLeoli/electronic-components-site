"""Generate and gate the entire Stratix V batch; never publish WARN/FAIL.

The reconstructed PDN membership file is derived from the delivered lifecycle
patch, not a new independent verification of the original notice PDFs.
"""
import argparse
import collections
import csv
import hashlib
import itertools
import json
from pathlib import Path
import re
import sys

sys.path.insert(0, str(Path(__file__).parent / 'catalog-content'))
from sv_facts import decode
from gen_parts import build
from check_desc import check_row, shingles, skeleton, sibling_key, jacc, FORBIDDEN, COMMERCIAL


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--package', default='data/catalog-clean/interim_20261013')
    ap.add_argument('--out', default='output/catalog-clean/pilot')
    args = ap.parse_args()
    out = Path(args.out); out.mkdir(parents=True, exist_ok=True)
    patch = {r['url']: r for r in csv.DictReader((Path(args.package) / 'data/stratix_v_lifecycle_patch.csv').open(encoding='utf-8', newline=''))}
    issues, generated, manual = {}, {}, []
    for r in csv.DictReader((Path(args.package) / 'data/parts_clean.csv').open(encoding='utf-8', newline='')):
        if r['url'] not in patch: continue
        pn = r['part_number_clean']; d = decode(pn)
        if r['pn_syntax'] != 'valid' or not d['valid'] or d['suffix_dec'].get('es') or r['action'] == 'review':
            manual.append({'url': r['url'], 'partNumber': pn, 'pnSyntax': r['pn_syntax'], 'notes': d['notes']})
            continue
        b = build(pn)
        b['url'] = r['url']
        generated[pn] = b
        issues[pn] = check_row({'PN': pn, **b})
    print(f'Generated {len(generated)} candidates; {len(manual)} require manual content', flush=True)
    # Check every pair with the same thresholds as the supplied R8 rule. Using
    # integer shingle IDs reduces memory and speeds the full 6M-pair audit.
    vocab = {}
    def ids(text):
        return {vocab.setdefault(s, len(vocab)) for s in shingles(text)}
    raw = {pn: ids(b['description']) for pn, b in generated.items()}
    skel = {pn: ids(skeleton(b['description'])) for pn, b in generated.items()}
    pairs, worst = collections.Counter(), 0
    sibling_keys = {pn: sibling_key(pn) for pn in generated}
    for a, b in itertools.combinations(generated, 2):
        similarity = jacc(raw[a], raw[b]); worst = max(worst, similarity)
        sibling = sibling_keys[a] == sibling_keys[b]
        limit, warning = (.92, .55) if sibling else (.60, .30)
        if similarity > warning:
            severity = 'FAIL' if similarity > limit else 'WARN'
            pairs[severity] += 1
            for pn, other in [(a, b), (b, a)]:
                issues[pn].append((severity, 'R8-duplicate' if severity == 'FAIL' else 'R8-similar', f'{other}: raw 5-gram Jaccard {similarity:.4f}'))
        if jacc(skel[a], skel[b]) > .85:
            pairs['skeletonWARN'] += 1
            issues[a].append(('WARN', 'R8-template-skeleton', b))
            issues[b].append(('WARN', 'R8-template-skeleton', a))
    for field in ['title', 'meta', 'description']:
        seen = {}
        for pn, b in generated.items():
            if b[field] in seen:
                other = seen[b[field]]
                issues[pn].append(('FAIL', 'R9-unique', f'{field} identical to {other}'))
                issues[other].append(('FAIL', 'R9-unique', f'{field} identical to {pn}'))
            seen[b[field]] = pn
    series = Path('src/data/stratix-v-series.md').read_text(encoding='utf-8')
    series_tokens = ids(series)
    for pn in generated:
        overlap = len(raw[pn] & series_tokens) / max(1, len(raw[pn]))
        if overlap > .25: issues[pn].append(('WARN', 'R8-series-overlap', f'{overlap:.0%} of description 5-grams also on series page'))
    states, rules = collections.Counter(), collections.Counter()
    with (out / 'content.jsonl').open('w', encoding='utf-8') as fh:
        for pn, b in generated.items():
            state = 'blocked' if any(i[0] == 'FAIL' for i in issues[pn]) else 'review' if any(i[0] == 'WARN' for i in issues[pn]) else 'approved'
            states[state] += 1
            rules.update(f'{sev}:{rule}' for sev, rule, msg in issues[pn])
            content = {k: b[k] for k in ['title', 'meta', 'description', 'spec']}
            content.update(state=state, rulesVersion='handoff-R0-R14-title60', findings=issues[pn], source='interim_20261013 lifecycle patch + supplied SV fact tables')
            fh.write(json.dumps({'url': b['url'], 'partNumber': pn, 'content': content}, ensure_ascii=False) + '\n')
    series_fail = [p for p in FORBIDDEN + COMMERCIAL[:6] + COMMERCIAL[8:] if re.search(p, series, re.I)]
    report = {'total': len(patch), 'generated': len(generated), 'manual': len(manual), 'states': dict(states), 'findingsByRule': dict(rules), 'pairFindings': dict(pairs), 'worstRawJaccard': worst, 'seriesPassed': not series_fail,
        'contentDigest': hashlib.sha256((out / 'content.jsonl').read_bytes()).hexdigest(),
        'seriesDigest': hashlib.sha256(Path('src/data/stratix-v-series.json').read_bytes()).hexdigest()}
    (out / 'gate-report.json').write_text(json.dumps(report, indent=2), encoding='utf-8')
    (out / 'manual-content.json').write_text(json.dumps(manual, indent=2), encoding='utf-8')
    print(json.dumps(report, indent=2))
    if series_fail: raise SystemExit('Series page content gate failed')


if __name__ == '__main__': main()
