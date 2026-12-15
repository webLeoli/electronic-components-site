"""Does the rule check catch what it claims to catch?

Each case copies the trial folder, plants one error, and runs the pipeline. A case passes when
the pipeline rejects the copy with the expected check code. The last group are errors the rules
are NOT expected to catch; they are run too, so the gap is measured rather than assumed.

Usage: python3 test_mutations.py <overview.txt> <handbook.txt> <live_page.html>
"""
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
FILES = ["extract_facts.py", "render.py", "validate.py", "facts.json", "manual_facts.json", "sources.json",
         "content.tmpl.md", "content.md"]


def edit(path, old, new):
    text = path.read_text(encoding="utf-8")
    assert text.count(old) == 1, f"{path.name}: expected exactly one {old[:40]!r}, found {text.count(old)}"
    path.write_text(text.replace(old, new), encoding="utf-8")


def json_edit(path, change):
    data = json.loads(path.read_text(encoding="utf-8"))
    change(data)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")


def source_copy(folder, sources, which, old, new):
    """A changed copy of one source text, as if the manufacturer had revised the document."""
    out = list(sources)
    target = folder / f"source{which}.txt"
    text = Path(sources[which]).read_text(encoding="utf-8", errors="replace")
    assert text.count(old) >= 1, f"source text does not contain {old!r}"
    target.write_text(text.replace(old, new, 1), encoding="utf-8")
    out[which] = str(target)
    return out


def set_alm(data):
    data["facts"]["res.alm"]["value"] = "29,800"


def add_path(data):
    data["fig.migration"]["value"]["F256"].append("A5")


CASES = [
    # name, expected code, mutation(folder, sources) -> sources or None
    ("a stored fact is altered by hand", "B0",
     lambda d, s: json_edit(d / "facts.json", set_alm)),
    ("the extractor reads the neighbouring column", "B0",
     lambda d, s: edit(d / "extract_facts.py", "return cells[MEMBERS.index(MEMBER)], squash(line)",
                       "return cells[MEMBERS.index(MEMBER) + 1], squash(line)")),
    ("the source document changes (a bank total is revised)", "B0",
     lambda d, s: source_copy(d, s, 1, "Total          175         224         240", "Total          175         228         240")),
    ("a figure is typed straight into the prose", "A1",
     lambda d, s: edit(d / "content.tmpl.md", "The package plan gives member code {{member}} three packages.",
                       "The package plan gives member code {{member}} three packages with up to 240 I/Os.")),
    ("a sentence loses its fact tag", "A2",
     lambda d, s: edit(d / "content.tmpl.md", "three packages. [[pkg.plan]]", "three packages.")),
    ("a sentence cites a fact that does not exist", "A2",
     lambda d, s: edit(d / "content.tmpl.md", "three packages. [[pkg.plan]]", "three packages. [[pkg.planned]]")),
    ("a sentence marked editorial carries a fact", "A3",
     lambda d, s: edit(d / "content.tmpl.md", "Check the letter after the E before you order. [[editorial]]",
                       "Check the letter after the E before you order {{pc_F}} parts. [[editorial]]")),
    ("a banned claim word is added", "C3",
     lambda d, s: edit(d / "content.tmpl.md", "the documented candidates in the same package",
                       "the documented drop-in candidates in the same package")),
    ("a link points to a page the site does not have", "C4",
     lambda d, s: edit(d / "content.tmpl.md", "The package plan gives member code {{member}} three packages.",
                       "The [package plan](/fpga/cyclone-v-packages) gives member code {{member}} three packages.")),
    ("a quotation is reworded", "C5",
     lambda d, s: edit(d / "content.tmpl.md", '"if the devices have the same dedicated pins, configuration pins, and power pins"',
                       '"if the devices have the same dedicated pins and the same power pins"')),
    ("the figure reading claims a device the package plan does not have", "R0",
     lambda d, s: json_edit(d / "manual_facts.json", add_path)),
    ("the published file is edited after rendering", "R1",
     lambda d, s: edit(d / "content.md", "| PLLs | 6 |", "| PLLs | 8 |")),
]

KNOWN_GAPS = [
    ("two placeholders are swapped (19 mm and 23 mm change places)",
     lambda d, s: edit(d / "content.tmpl.md", "{{mm_U}} mm against {{mm_F}} mm", "{{mm_F}} mm against {{mm_U}} mm")),
    ("an unsupported claim is written without figures or banned words",
     lambda d, s: edit(d / "content.tmpl.md",
                       "so do not assume it; check the migration in Quartus Prime or ask the manufacturer first. [[editorial]]",
                       "but in practice the two can be swapped freely. [[editorial]]")),
]


def run_case(mutation, sources, rerender):
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        for name in FILES:
            shutil.copy(HERE / name, folder / name)
        new_sources = mutation(folder, sources) or sources
        if rerender:      # the author re-renders after changing the template, as the pipeline would
            subprocess.run([sys.executable, str(folder / "render.py"), str(folder)], capture_output=True, text=True)
        result = subprocess.run([sys.executable, str(folder / "validate.py"), str(folder), *new_sources],
                                capture_output=True, text=True)
        return result.returncode, result.stdout


def main(sources):
    code, out = run_case(lambda d, s: None, sources, False)
    print(f"unchanged copy: {'passes' if code == 0 else 'REJECTED ' + out}")
    failures = 0 if code == 0 else 1
    for name, expected, mutation in CASES:
        code, out = run_case(mutation, sources, rerender=expected.startswith(("A", "C")))
        codes = sorted({line.split()[1] for line in out.splitlines() if line.startswith("FAIL")})
        ok = code != 0 and expected in codes
        failures += not ok
        print(f"{'caught' if ok else 'MISSED'}  [{expected}] {name}  (reported: {', '.join(codes) or 'nothing'})")
    print("--- errors the rules are not expected to catch ---")
    for name, mutation in KNOWN_GAPS:
        code, out = run_case(mutation, sources, rerender=True)
        print(f"{'not caught' if code == 0 else 'caught'}  {name}")
    print(f"{len(CASES) - failures}/{len(CASES)} planted errors caught")
    return failures


if __name__ == "__main__":
    sys.exit(1 if main(sys.argv[1:4]) else 0)
