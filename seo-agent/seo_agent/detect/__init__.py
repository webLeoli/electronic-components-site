import hashlib
import json
import math
from dataclasses import dataclass, field

SEVERITY_WEIGHT = {"critical": 100, "high": 30, "medium": 10, "low": 3}


@dataclass
class Finding:
    detector: str
    kind: str                 # technical | search
    basis: str                # fact: objectively wrong or directly measured
                              # heuristic: a threshold-based hypothesis that needs confirming
    scope: str                # page | sample (estimated from a sample) | template (common across a type) | site
    severity: str
    title: str
    hint: str = ""            # how to fix
    lane: str = ""            # data | code | content: which Phase-2 channel would fix it
    page_type: str = ""
    url: str = ""
    affected: int = 1         # pages affected (point estimate when extrapolated from a sample)
    impact: float = 0.0       # technical: severity score; search: est. extra clicks / 28d
    evidence: dict = field(default_factory=dict)

    @property
    def fingerprint(self):
        key = "|".join([self.detector, self.scope == "page" and "page" or "group", self.page_type, self.url])
        return hashlib.sha1(key.encode()).hexdigest()[:16]


def wilson(hits, n, z=1.96):
    """95% Wilson score interval for a proportion observed as hits/n."""
    if not n:
        return 0.0, 1.0
    p, zz = hits / n, z * z
    centre = (p + zz / (2 * n)) / (1 + zz / n)
    half = z * math.sqrt(p * (1 - p) / n + zz / (4 * n * n)) / (1 + zz / n)
    return max(0.0, centre - half), min(1.0, centre + half)


def undetectable_share(n, confidence=0.95):
    """Largest prevalence a problem could have and still show zero hits in a sample of n
    (with the given confidence): the limit of what 'nothing found' can claim."""
    return 1.0 if not n else 1 - (1 - confidence) ** (1 / n)


def score(severity, affected):
    return round(SEVERITY_WEIGHT[severity] * math.log10(1 + affected), 1)


def save(conn, run_id, findings):
    conn.execute("DELETE FROM findings WHERE run_id=?", (run_id,))
    for f in findings:
        conn.execute(
            "INSERT INTO findings VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (run_id, f.fingerprint, f.detector, f.kind, f.basis, f.scope, f.page_type, f.url, f.severity,
             f.title, f.hint, f.lane, f.affected, f.impact, json.dumps(f.evidence, ensure_ascii=False)))
        conn.execute(
            """INSERT INTO finding_state VALUES (?, ?, ?)
               ON CONFLICT(fingerprint) DO UPDATE SET last_run=excluded.last_run""",
            (f.fingerprint, run_id, run_id))
    conn.commit()


def run_all(cfg, conn, run_id, robots=None):
    from . import search, technical
    findings = technical.detect(cfg, conn, robots) + search.detect(cfg, conn)
    save(conn, run_id, findings)
    return findings
