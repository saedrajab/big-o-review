#!/usr/bin/env python3
"""Check a Big O review report (JSON) and render it as a Markdown file that a developer can work from.

  render_report.py REPORT.json --root DIR        write DIR/big-o-reports/<date>-<time>.md ("-" reads stdin)
  render_report.py --last SCOPE --root DIR       print the last report of the same scope as JSON, or null

The script writes nothing and exits with 2 when a finding lacks its evidence, location, input or class. Fix the
listed fields and run it again. It compares the report with the last one of the same scope, and it removes the
findings that DIR/.big-o-review-suppress.json dismisses. The last line of the report is a Markdown comment with the
data for the next run, so the reports are the only record of earlier runs.

The skill describes the fields of the input JSON. Standard library only. Python 3.10 or later. No network access.
"""
import argparse
import datetime
import json
import os
import re
import subprocess
import sys
from urllib.parse import quote

SEVERITIES = ("high", "medium", "low")
# Word limits per field. Over the limit gives a warning, not an error.
LIMITS = {"title": 10, "summary": 60, "pattern": 6, "n": 8, "current": 8, "after": 8, "change": 15,
          "why": 40, "trade_off": 40, "check": 30, "reason": 15, "not_checked": 20}
CODE_LINES = 15

# Growth classes from worst to best. Each: (label, test on the text). The first match wins.
SUP = {"²": "^2", "³": "^3", "⁴": "^4", "⁵": "^5", "ⁿ": "^n", "ᵈ": "^d", "ᵏ": "^k", "ᵐ": "^m"}
VAR = r"[a-z]\w*"
CLASSES = [
    ("exponential", re.compile(rf"(\d|{VAR}|φ)\s*\^\s*\(?[a-z]|\bphi\b|{VAR}!|exponential")),
    ("cubic or worse", re.compile(r"\^\s*([3-9]|\d\d)")),
    ("quadratic", re.compile(rf"\^\s*2|\b({VAR})\s*[·*×]\s*\1\b|quadratic")),
    ("n log n", re.compile(rf"{VAR}\s*[·*×]?\s*log|\)\s*[·*×]?\s*log")),
    ("product of two inputs", re.compile(rf"o\(.*({VAR}|\))\s*[·*×]\s*({VAR}|\()")),
    ("constant", re.compile(r"o\(\s*1\s*\)|constant|^\s*(about\s+)?[0-9][0-9,.]*\s*(quer|rows?|calls?|statement|requests?|round trip|reads?|writes?)")),
    ("round trips", re.compile(r"quer|round trip|statement|calls?\b|requests?\b|rows?\b|reads?\b|writes?\b")),
    ("logarithmic", re.compile(r"o\(\s*log[^+]*\)")),
    ("linear or less", re.compile(r"o\(.+\)")),
    ("same class", re.compile(r"\bsame class\b")),
]


def text(value) -> str:
    """One line of Markdown. A `<` outside `backticks` is escaped, or viewers hide text such as List<String>."""
    parts = " ".join(str("" if value is None else value).split()).split("`")
    return "`".join(p if i % 2 and i < len(parts) - 1 else p.replace("<", "&lt;") for i, p in enumerate(parts))


def code(value) -> str:
    return "`" + " ".join(str(value or "?").replace("`", "").split()) + "`"


def classify(big_o) -> str:
    plain = "".join(SUP.get(ch, ch) for ch in str(big_o or "")).lower()
    return next((label for label, rx in CLASSES if rx.search(plain)), "")


def severity(item: dict) -> str:
    sev = str(item.get("severity", "")).lower()
    return sev if sev in SEVERITIES else "medium"


def table(headers: list[str], rows: list[list[str]]) -> str:
    lines = [headers, ["---"] * len(headers), *rows]
    return "\n".join("| " + " | ".join(str(c).replace("|", "\\|") for c in line) + " |" for line in lines)


def fmt_num(x) -> str:
    return f"{x:,.0f}" if abs(x) >= 10 else f"{x:g}"


def link(f: dict, label: str = "") -> str:
    """A link to the line. The report is one folder below the project root."""
    path = str(f.get("path", "")).removeprefix("./")
    line = f.get("line")
    return f"[{code(label or f'{path}:{line}')}](../{quote(path)}#L{line})"


def fence(source, path: str) -> str:
    """A code block. The fence is longer than each run of backticks in the code."""
    source = str(source).strip("\n")
    ticks = "`" * max(3, 1 + max(map(len, re.findall("`+", source)), default=0))
    return f"{ticks}{os.path.splitext(path)[1][1:]}\n{source}\n{ticks}"


def cost(f: dict) -> str:
    out = f"{code(f.get('current'))} → {code(f.get('after'))} ({text(f.get('evidence', 'derived'))}; {text(f.get('n'))})."
    impact = f.get("impact") or {}
    now, after = impact.get("now"), impact.get("after")
    if isinstance(now, (int, float)) and isinstance(after, (int, float)):
        at = f"At {text(impact['at'])}: " if impact.get("at") else ""
        ratio = f", {fmt_num(now / after)}x less" if after > 0 and now > after else ""
        out += f" {at}{fmt_num(now)} → {fmt_num(after)} {text(impact.get('unit'))}{ratio}."
    return out


def render_finding(i: int, f: dict) -> str:
    where = link(f) + (f" in {code(f['method'])}" if f.get("method") else "")
    if "," in str(f.get("location", "")):  # more than one place
        where += f", all places: {code(f['location'])}"
    if f.get("frequency"):
        where += f", runs {text(f['frequency'])}"
    pattern = f" ({text(f['pattern'])})" if f.get("pattern") else ""
    out = [f"### {i}. {text(f.get('title'))} ({severity(f)}{', ' + status(f) if status(f) else ''})",
           f"- **Where:** {where}\n- **Problem{pattern}:** {text(f.get('why'))}\n- **Cost:** {cost(f)}\n- **Fix:** {text(f.get('change'))}"]
    for label, name in (("Before", "before_code"), ("After", "after_code")):
        if f.get(name):
            out.append(f"{label}:\n\n{fence(f[name], str(f.get('path', '')))}")
    more = [f"- **{label}:** {text(f[name])}" for label, name in (("Trade-off", "trade_off"), ("How to check", "check")) if f.get(name)]
    return "\n\n".join(out + (["\n".join(more)] if more else []))


def render_measurement(m: dict) -> str:
    unit = m.get("unit") or ("s" if m.get("metric", "time") == "time" else "count")
    rows = [[n, (f"{c:,.0f}" if abs(c) >= 1000 else f"{c:.4g}") if isinstance(c, (int, float)) else c] for n, c in zip(m.get("sizes", []), m.get("median_costs", []))]
    out = [f"**{text(m.get('label', 'Measurement'))}:** {code(m.get('verdict'))}", table([text(m.get("symbol") or "n"), f"median ({text(unit)})"], rows)]
    return "\n\n".join(out + (["\n".join(f"- {text(w)}" for w in m["warnings"])] if m.get("warnings") else []))


def length_warnings(report: dict) -> list[str]:
    def words(x):
        return len(str(x).split()) if x else 0
    out = []
    for name in ("title", "summary"):
        if words(report.get(name)) > LIMITS[name]:
            out.append(f"{name}: {words(report.get(name))} words, limit {LIMITS[name]}")
    for i, f in enumerate(report.get("findings", []), 1):
        for key in ("title", "pattern", "n", "current", "after", "change", "why", "trade_off", "check"):
            if words(f.get(key)) > LIMITS[key]:
                out.append(f"finding {i} {key}: {words(f.get(key))} words, limit {LIMITS[key]}")
        for key in ("before_code", "after_code"):
            lines = len(str(f.get(key) or "").splitlines())
            if lines > CODE_LINES:
                out.append(f"finding {i} {key}: {lines} lines, limit {CODE_LINES}")
    for i, r in enumerate(report.get("no_action", []), 1):
        if words(r.get("reason")) > LIMITS["reason"]:
            out.append(f"no_action {i} reason: {words(r.get('reason'))} words, limit {LIMITS['reason']}")
    for i, x in enumerate(report.get("not_checked", []), 1):
        if words(x) > LIMITS["not_checked"]:
            out.append(f"not_checked {i}: {words(x)} words, limit {LIMITS['not_checked']}")
    return out


DATA = re.compile(r"^<!-- big-o-review-data (\{.*\}) -->$", re.M)
# What the next run needs of each finding: its identity, and one line for the reader.
RECORD = ("title", "path", "line", "rule_id", "method", "location", "severity", "current", "since")
RULE_ID = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")
COMMIT = re.compile(r"[0-9a-f]{4,64}")  # the agent puts this value into a git command, so accept nothing else
EVIDENCE = {"derived", "counted", "measured", "measured, low confidence"}
REPORTS, SUPPRESS = "big-o-reports", ".big-o-review-suppress.json"


def key(f: dict):
    """Repo-relative path + rule id + enclosing method. It survives line shifts and other words in the title."""
    return (str(f.get("path", "")).removeprefix("./"), f.get("rule_id"), f.get("method") or "")


def load_previous(path: str) -> dict:
    with open(path, encoding="utf-8") as fh:
        found = DATA.findall(fh.read())
    if not found:
        raise ValueError(f"{path} has no data of an earlier run")
    data = json.loads(found[-1])
    if data.get("commit") and not COMMIT.fullmatch(str(data["commit"])):
        raise ValueError(f"{path} has a commit that is not a hash")
    return data


def last_report(root: str, scope: str, skip: str = "") -> dict | None:
    """The newest report of the same scope, without the file `skip`. Its name starts with the date, so the names sort by time."""
    folder = os.path.join(root, REPORTS)
    for name in sorted(os.listdir(folder), reverse=True) if os.path.isdir(folder) else []:
        if name.endswith(".md") and f"{REPORTS}/{name}" != skip:
            try:
                data = load_previous(os.path.join(folder, name))
            except (OSError, ValueError):
                continue
            if data.get("scope") == scope:
                return {**data, "file": f"{REPORTS}/{name}"}
    return None


def git_head(root: str) -> str:
    try:
        p = subprocess.run(["git", "rev-parse", "HEAD"], cwd=root, capture_output=True, text=True)
    except OSError:
        return ""
    return p.stdout.strip() if p.returncode == 0 else ""


def in_commit(root: str, commit: str, path: str) -> bool:
    """True when the file exists in the commit. A reviewed branch is often not checked out."""
    try:
        return subprocess.run(["git", "cat-file", "-e", f"{commit}:./{path}"], cwd=root, capture_output=True).returncode == 0
    except OSError:
        return False


def compare(report: dict, previous: dict) -> dict:
    """Mark each finding new or open. Sort the old findings that are gone into fixed, carried or not found."""
    old = previous.get("findings", [])
    # One method can hold two findings of one rule, so match them in order.
    index = {}
    for i, f in enumerate(old):
        index.setdefault(key(f), []).append(i)
    matched = set()
    old_date = str(previous.get("date", ""))[:10]
    for f in report["findings"]:
        hit = index[key(f)].pop(0) if index.get(key(f)) else None
        matched.add(hit)
        before = old[hit] if hit is not None else None
        f["status"] = "open" if before else "new"
        f["since"] = (before.get("since") or old_date) if before else str(report.get("date", ""))[:10]
    gone = [f for i, f in enumerate(old) if i not in matched]
    checked = report.get("checked_files")
    if checked == "all":
        fixed, carried, not_found = gone, [], []
    elif isinstance(checked, list):
        paths = {str(c).removeprefix("./") for c in checked}
        fixed = [f for f in gone if key(f)[0] in paths]
        carried, not_found = [f for f in gone if key(f)[0] not in paths], []
    else:
        fixed, carried, not_found = [], [], gone
    return {"previous_date": old_date, "previous_file": previous.get("file", ""),
            "fixed": fixed, "carried": carried, "not_found": not_found}


def load_suppressions(path: str) -> list[dict]:
    with open(path, encoding="utf-8") as fh:
        entries = json.load(fh)
    if not isinstance(entries, list):
        raise ValueError(f"{path} must hold a JSON list")
    return entries


def apply_suppressions(report: dict, entries: list[dict]) -> list[dict]:
    """Remove dismissed findings from the report and return them with their reason."""
    wanted = {key(e): e for e in entries if e.get("path") and e.get("rule_id")}
    kept, dismissed = [], []
    for f in report["findings"]:
        entry = wanted.get(key(f))
        if entry:
            dismissed.append({**f, "reason": entry.get("reason", "")})
        else:
            kept.append(f)
    report["findings"] = kept
    return dismissed


def validate(report: dict, root: str = "") -> list[str]:
    """Errors that make the report untrustworthy. The skill fixes them and renders again."""
    errors = [f"{k} is required" for k in ("title", "summary", "scope", "findings") if k not in report]
    commit = str(report.get("commit") or "")
    if commit and not COMMIT.fullmatch(commit):
        errors.append("commit must be a hash, the output of git rev-parse")
    if str(report.get("scope", "")).startswith("branch ") and not commit:
        errors.append("commit is required for a branch scope: give the output of git rev-parse <branch>")
    for i, x in enumerate(report.get("inputs", []), 1):
        if not x.get("size") or not x.get("source"):
            errors.append(f"input {i} ({x.get('symbol')}): size and source are required")
    for i, f in enumerate(report.get("findings", []), 1):
        label = f"finding {i} ({f.get('title', '?')})"
        if not RULE_ID.match(str(f.get("rule_id", ""))):
            errors.append(f"{label}: rule_id must be a kebab-case id, e.g. db-call-in-loop")
        if f.get("evidence") not in EVIDENCE:
            errors.append(f"{label}: evidence must be one of: {', '.join(sorted(EVIDENCE))}")
        if not f.get("n"):
            errors.append(f"{label}: n (what grows) is required")
        for key in ("current", "after"):
            label_of = classify(f.get(key))
            if not label_of or (key == "current" and label_of == "same class"):
                errors.append(f"{label}: {key} must be a Big O class or a count, got {f.get(key)!r}")
        if not f.get("path") or not f.get("line"):
            errors.append(f"{label}: path (repo-relative) and line are required")
        elif os.path.isabs(str(f["path"])) or ".." in str(f["path"]).split("/"):
            errors.append(f"{label}: path must be relative to the project root")
        elif root and not os.path.isfile(os.path.join(root, str(f["path"]))) and not (COMMIT.fullmatch(commit) and in_commit(root, commit, str(f["path"]).removeprefix("./"))):
            errors.append(f"{label}: path {f['path']} does not exist under {root}{f' or in commit {commit}' if commit else ''}")
        if str(f.get("severity", "")).lower() not in SEVERITIES:
            errors.append(f"{label}: severity must be high, medium or low")
    return errors


FREQUENCY = [(re.compile(r"request|call|second|event|message", re.I), 0), (re.compile(r"minute|tick", re.I), 1),
             (re.compile(r"hour", re.I), 2), (re.compile(r"day|daily", re.I), 3),
             (re.compile(r"week|month|startup|once|manual", re.I), 4)]


def frequency_rank(f: dict) -> int:
    text = str(f.get("frequency", ""))
    return next((rank for rx, rank in FREQUENCY if rx.search(text)), 2)


def order(f: dict) -> tuple:
    """New findings first, then severity, then how often the code runs."""
    return (f.get("status") == "open", SEVERITIES.index(severity(f)), frequency_rank(f))


def status(f: dict) -> str:
    return f"open since {f.get('since')}" if f.get("status") == "open" else f.get("status", "")


def old_findings(items: list[dict]) -> str:
    return "\n".join(f"- {text(f.get('title'))}: {code(f.get('current'))}, {link(f, f.get('location'))}, found {f.get('since')}" for f in items)


def render(report: dict) -> str:
    missing = [k for k in ("title", "summary", "findings") if k not in report]
    if missing:
        raise ValueError(f"Report JSON is missing required keys: {', '.join(missing)}")
    findings = sorted(report["findings"], key=order)
    when = report.setdefault("date", datetime.datetime.now().strftime("%Y-%m-%d %H:%M"))
    delta = report.get("_delta")
    files = (report.get("scan") or {}).get("files")
    meta = [f"Scope: {code(report.get('scope'))}", when]
    if report.get("commit"):
        meta.append(f"commit {code(report['commit'][:10])}")
    if files:
        meta.append(f"{files} {'file' if files == 1 else 'files'} scanned")
    out = [f"# {text(report['title'])}", " · ".join(meta), text(report["summary"])]
    if delta:
        new = sum(1 for f in findings if f.get("status") == "new")
        still = len(findings) - new + len(delta["carried"])
        out.append(f"Since the last report ({delta['previous_date']}): {new} new, {still} still open, {len(delta['fixed'])} fixed.")

    def section(title: str, *body: str) -> None:
        out.extend([f"## {title}", *body])

    if findings:
        section("Findings", table(["#", "Severity", "Problem", "Now", "After the fix", "Where"],
                                  [[i, severity(f), text(f.get("title")), code(f.get("current")), code(f.get("after")), link(f, f.get("location"))]
                                   for i, f in enumerate(findings, 1)]),
                *(render_finding(i, f) for i, f in enumerate(findings, 1)))
    else:
        section("Findings", "No findings. Nothing that this run checked needs a change.")
    if delta and delta["carried"]:
        section("Still open in files not checked again", old_findings(delta["carried"]))
    if delta and delta["not_found"]:
        section("Not found this run", "Check these before you call them fixed.", old_findings(delta["not_found"]))
    if delta and delta["fixed"]:
        section("Fixed since the last report", old_findings(delta["fixed"]))
    if report.get("inputs"):
        section("Sizes used", table(["Input", "Meaning", "Size", "Source"],
                                    [[code(x.get("symbol")), text(x.get("meaning")), text(x.get("size")), text(x.get("source"))] for x in report["inputs"]]))
    if report.get("measurements"):
        section("Measurements", *(render_measurement(m) for m in report["measurements"]))
    if report.get("no_action"):
        section("Checked, no action", table(["Where", "Big O", "Why it is fine"],
                                            [[code(r.get("location")), code(r.get("class")), text(r.get("reason"))] for r in report["no_action"]]))
    if report.get("_dismissed"):
        section("Dismissed by the suppression file", table(["Problem", "Where", "Reason"],
                                                           [[text(f.get("title")), link(f, f.get("location")), text(f.get("reason"))] for f in report["_dismissed"]]))
    if report.get("not_checked"):
        section("Not checked", "\n".join(f"- {text(x)}" for x in report["not_checked"]))
    return "\n\n".join([*out, record(report)]) + "\n"


def record(report: dict) -> str:
    """The data that the next run compares against, as one comment line that Markdown viewers hide."""
    # The open findings of files that this run did not check stay part of the record.
    findings = report["findings"] + (report.get("_delta") or {}).get("carried", [])
    data = {**{k: report.get(k) for k in ("scope", "date", "commit")},
            "findings": [{k: f[k] for k in RECORD if f.get(k)} | {"since": f.get("since") or report["date"][:10]} for f in findings]}
    return f"<!-- big-o-review-data {json.dumps(data, ensure_ascii=False).replace('>', chr(92) + 'u003e')} -->"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("input", nargs="?", help="Report JSON file, or - for stdin.")
    parser.add_argument("--root", required=True, help="The project root.")
    parser.add_argument("--last", metavar="SCOPE", help="Print the last report of this scope and exit.")
    parser.add_argument("--replace", action="store_true", help="Overwrite the last report of the same scope.")
    args = parser.parse_args()
    if args.last is not None:
        last = last_report(args.root, args.last)
        print(json.dumps(last and {**{k: last.get(k) for k in ("file", "date", "commit", "scope")},
                                   "findings": [{k: f.get(k) for k in ("path", "method", "rule_id", "severity")} for f in last["findings"]]}, indent=1))
        return 0
    if not args.input:
        parser.error("give the report JSON, or - for stdin")
    try:
        if args.input == "-":
            report = json.loads(sys.stdin.read())
        else:
            with open(args.input, encoding="utf-8") as fh:
                report = json.load(fh)
        errors = validate(report, args.root)
        if errors:
            print("\n".join(f"Invalid: {e}" for e in errors) + "\nNothing was written. Fix these fields and run again.", file=sys.stderr)
            return 2
        now = datetime.datetime.now()
        report.setdefault("commit", git_head(args.root))
        report["date"] = now.strftime("%Y-%m-%d %H:%M")
        suppress = os.path.join(args.root, SUPPRESS)
        dismissed = load_suppressions(suppress) if os.path.isfile(suppress) else []
        report["_dismissed"] = apply_suppressions(report, dismissed)
        old = (last_report(args.root, report["scope"]) or {}).get("file", "") if args.replace else ""
        if last := last_report(args.root, report["scope"], skip=old):
            apply_suppressions(last, dismissed)  # a dismissed finding is not fixed and not open
            report["_delta"] = compare(report, last)
        page = render(report)
    except (OSError, ValueError) as exc:
        print(f"Cannot render the report: {exc}", file=sys.stderr)
        return 1
    out = os.path.join(args.root, old or f"{REPORTS}/{now:%Y%m%d-%H%M%S}.md")
    os.makedirs(os.path.dirname(out), exist_ok=True)
    with open(out, "w", encoding="utf-8") as fh:
        fh.write(page)
    for warning in length_warnings(report):
        print(f"Long text: {warning}", file=sys.stderr)
    print(out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
