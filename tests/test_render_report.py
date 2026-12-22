"""Run: python3 -m unittest discover tests"""
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest

SCRIPT = os.path.join(os.path.dirname(__file__), "..", "skills", "big-o-review", "scripts", "render_report.py")
sys.path.insert(0, os.path.dirname(SCRIPT))
from render_report import DATA, apply_suppressions, classify, compare, length_warnings, render, validate  # noqa: E402

FINDING = {"title": "Query per order", "pattern": "N+1 query", "rule_id": "db-call-in-loop", "path": "src/Demo.java", "line": 3,
           "method": "load", "location": "Demo.java:3", "n": "n = orders", "current": "n + 1 queries", "after": "2 queries",
           "evidence": "measured", "severity": "high", "why": "One SELECT per loop pass.", "change": "Load in one batch",
           "impact": {"now": 20001, "after": 2, "unit": "queries", "at": "n = 20,000"},
           "before_code": "for (id : ids) repo.findById(id);", "after_code": "repo.findAllById(ids);"}
LOW = {"title": "Set lookup", "location": "Demo.java:9", "path": "src/Demo.java", "rule_id": "linear-lookup-in-loop", "method": "clean",
       "line": 9, "n": "n = orders, m = tags", "evidence": "derived", "why": "One scan per order.", "current": "O(n·m)", "after": "O(n + m)", "severity": "low", "change": "Use a HashSet"}


def report(*findings, **more):
    return {"title": "Demo", "scope": "src", "summary": "One `N+1` finding.", "findings": [dict(f) for f in findings], **more}


class ClassifyTest(unittest.TestCase):
    def test_classes(self):
        cases = {"O(n²)": "quadratic", "O(n·m)": "product of two inputs", "O(n log n)": "n log n", "O(1)": "constant",
                 "n + 1 queries": "round trips", "2 queries": "constant", "O(2^n)": "exponential", "O(b^d)": "exponential",
                 "O(log n)": "logarithmic", "O(√n)": "linear or less", "O(offset + size)": "linear or less",
                 "O(n^4)": "cubic or worse", "same class, about 3x fewer steps": "same class", "much faster": ""}
        for text, expected in cases.items():
            with self.subTest(text=text):
                self.assertEqual(expected, classify(text))


class ReportTest(unittest.TestCase):
    def test_a_finding_has_the_place_the_cost_the_fix_and_the_code(self):
        page = render(report(LOW, FINDING))
        self.assertLess(page.index("### 1. Query per order (high)"), page.index("### 2. Set lookup (low)"))
        for part in ("- **Where:** [`src/Demo.java:3`](../src/Demo.java#L3) in `load`", "- **Problem (N+1 query):** One SELECT per loop pass.",
                     "`n + 1 queries` → `2 queries` (measured; n = orders). At n = 20,000: 20,001 → 2 queries, 10,000x less.",
                     "- **Fix:** Load in one batch", "Before:\n\n```java\nfor (id : ids) repo.findById(id);\n```"):
            self.assertIn(part, page)

    def test_project_text_cannot_break_the_markdown(self):
        page = render(report(dict(FINDING, title="List<String> a|b `Map<K>`\n# x", before_code="a = 1\n```\nb"),
                             no_action=[{"location": "A.java:1", "class": "O(1)", "reason": "a | b"}]))
        self.assertIn("### 1. List&lt;String> a|b `Map<K>` # x (high)", page)
        self.assertIn("| List&lt;String> a\\|b `Map<K>` # x |", page)
        self.assertIn("````java\na = 1\n```\nb\n````", page)

    def test_measurements_show_their_unit(self):
        page = render(report(measurements=[{"metric": "stdout", "unit": "ms", "symbol": "o", "sizes": [10, 20], "median_costs": [1.0, 20000]}]))
        self.assertIn("| o | median (ms) |\n| --- | --- |\n| 10 | 1 |\n| 20 | 20,000 |", page)

    def test_missing_keys_fail(self):
        with self.assertRaises(ValueError):
            render({"title": "x"})

    def test_length_warning(self):
        self.assertEqual([], length_warnings(report(FINDING)))
        self.assertEqual(["summary: 61 words, limit 60"], length_warnings(dict(report(FINDING), summary="word " * 61)))

    def test_validation(self):
        good = report(FINDING, inputs=[{"symbol": "n", "size": "1,000", "source": "assumption"}])
        self.assertEqual([], validate(good))
        for key in ("rule_id", "evidence", "n", "path", "severity", "current"):
            with self.subTest(missing=key):
                self.assertEqual(1, len(validate(report({k: v for k, v in FINDING.items() if k != key}))))
        self.assertEqual([], validate(report(dict(FINDING, after="same class, about 3x fewer steps"))))
        self.assertEqual(1, len(validate(report(dict(FINDING, current="same class")))))


class CommandTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = tmp.name
        os.makedirs(os.path.join(self.root, "src"))
        for name in ("Demo.java", "Other.java"):
            open(os.path.join(self.root, "src", name), "w").close()

    def call(self, *args, data=None):
        p = subprocess.run([sys.executable, SCRIPT, *args, "--root", self.root], input=json.dumps(data), capture_output=True, text=True)
        return p.returncode, p.stdout, p.stderr

    def read(self, path):
        with open(path, encoding="utf-8") as fh:
            return fh.read()

    def test_an_invalid_report_writes_nothing(self):
        for bad in (dict(FINDING, evidence=None), dict(FINDING, path="src/Gone.java"), dict(FINDING, path="../secret")):
            code, _, err = self.call("-", data=report(bad))
            self.assertEqual((2, True, False), (code, "Invalid" in err, os.path.exists(os.path.join(self.root, "big-o-reports"))))

    def git(self, *args):
        p = subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com", "-c", "commit.gpgsign=false", *args],
                           cwd=self.root, capture_output=True, text=True, check=True)
        return p.stdout.strip()

    def test_a_branch_report_can_name_a_file_that_is_not_checked_out(self):
        self.git("init", "-q")
        self.git("add", ".")
        self.git("commit", "-qm", "base")
        base = self.git("rev-parse", "HEAD")
        with open(os.path.join(self.root, "src", "New.java"), "w") as fh:
            fh.write("class New {}")
        self.git("add", ".")
        self.git("commit", "-qm", "branch")
        tip = self.git("rev-parse", "HEAD")
        self.git("checkout", "-q", base)
        data = dict(report(dict(FINDING, path="src/New.java")), scope="branch feature/x")
        for commit, expected in ((tip, 0), (base, 2), ("", 2)):
            with self.subTest(commit=commit):
                self.assertEqual(expected, self.call("-", data=dict(data, commit=commit))[0])

    def test_the_reports_are_the_record_of_earlier_runs(self):
        self.assertEqual("null", self.call("--last", "src")[1].strip())
        other = dict(FINDING, path="src/Other.java", title="Other file")
        self.assertEqual(0, self.call("-", data=report(FINDING, other, commit="abc123", checked_files="all"))[0])
        last = json.loads(self.call("--last", "src")[1])
        self.assertEqual(("abc123", 2), (last["commit"], len(last["findings"])))
        self.assertEqual("null", self.call("--last", "diff")[1].strip())
        # --replace corrects the same file and does not add a second report.
        self.assertEqual(0, self.call("--replace", "-", data=report(FINDING, other, commit="def456", checked_files="all"))[0])
        self.assertEqual(1, len(os.listdir(os.path.join(self.root, "big-o-reports"))))
        self.assertEqual("def456", json.loads(self.call("--last", "src")[1])["commit"])
        # An incremental run that checks one file keeps the open finding of the other file, also for the run after it.
        time.sleep(1.1)  # the file name has a resolution of one second
        page = self.read(self.call("-", data=report(checked_files=["src/Demo.java"]))[1].strip())
        self.assertIn("## Still open in files not checked again\n\n- Other file: `n + 1 queries`", page)
        self.assertIn("0 new, 1 still open, 1 fixed", page)
        self.assertEqual(["src/Other.java"], [f["path"] for f in json.loads(self.call("--last", "src")[1])["findings"]])

    def test_a_commit_that_is_not_a_hash_is_refused(self):
        bad = "HEAD; touch x"
        self.assertEqual(2, self.call("-", data=report(FINDING, commit=bad))[0])
        path = self.call("-", data=report(FINDING, commit="abc123"))[1].strip()
        page = self.read(path)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(page.replace('"commit": "abc123"', f'"commit": "{bad}"'))
        self.assertEqual("null", self.call("--last", "src")[1].strip())

    def test_the_suppression_file_removes_a_finding(self):
        with open(os.path.join(self.root, ".big-o-review-suppress.json"), "w") as fh:
            json.dump([{"path": "src/Demo.java", "rule_id": "db-call-in-loop", "method": "load", "reason": "cached upstream"}], fh)
        page = self.read(self.call("-", data=report(FINDING))[1].strip())
        self.assertIn("cached upstream", page)
        self.assertIn("No findings.", page)

    def test_a_dismissed_finding_is_not_fixed_and_not_open(self):
        self.assertEqual(0, self.call("-", data=report(FINDING, checked_files="all"))[0])
        with open(os.path.join(self.root, ".big-o-review-suppress.json"), "w") as fh:
            json.dump([{"path": "src/Demo.java", "rule_id": "db-call-in-loop", "method": "load", "reason": "cached upstream"}], fh)
        for checked in (["src/Demo.java"], ["src/Other.java"]):
            time.sleep(1.1)  # the file name has a resolution of one second
            page = self.read(self.call("-", data=report(checked_files=checked))[1].strip())
            self.assertIn("0 new, 0 still open, 0 fixed", page)


class CompareTest(unittest.TestCase):
    def test_the_embedded_data_is_the_previous_report_of_the_next_run(self):
        previous = json.loads(DATA.findall(render(report(dict(FINDING, title="a --> b"), LOW, date="2026-01-02 10:00")))[0])
        now = report(dict(FINDING, title="Other words", location="Demo.java:30"), dict(LOW, method="other"), checked_files=["src/Demo.java"])
        delta = compare(now, previous)
        self.assertEqual(["open", "new"], [f["status"] for f in now["findings"]])
        self.assertEqual("2026-01-02", now["findings"][0]["since"])
        self.assertEqual(["Set lookup"], [f["title"] for f in delta["fixed"]])

    def test_a_gone_finding_is_fixed_only_when_its_file_was_checked(self):
        old = {"findings": [FINDING]}
        self.assertEqual([FINDING], compare(report(checked_files="all"), old)["fixed"])
        self.assertEqual([FINDING], compare(report(checked_files=["src/Other.java"]), old)["carried"])
        self.assertEqual([FINDING], compare(report(), old)["not_found"])

    def test_suppression_keeps_the_reason(self):
        run = report(FINDING)
        entry = {"path": "src/Demo.java", "rule_id": "db-call-in-loop", "method": "load", "reason": "cached"}
        self.assertEqual(["cached"], [f["reason"] for f in apply_suppressions(run, [entry])])
        self.assertEqual([], run["findings"])


if __name__ == "__main__":
    unittest.main()
