"""Run: python3 -m unittest discover tests"""
import contextlib
import io
import json
import os
import random
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "skills", "big-o-review", "scripts"))
from measure_growth import MODELS, analyse, main, measure, to_markdown  # noqa: E402

SIZES = [1000, 2000, 4000, 8000, 16000, 32000, 64000]


class GrowthTest(unittest.TestCase):
    def test_finds_the_class_of_noisy_samples(self):
        rng = random.Random(42)
        for model in ("O(1)", "O(n)", "O(n log n)", "O(n^2)", "O(n^3)"):
            f = MODELS[model]
            scale = 1.0 / max(f(SIZES[-1]), 1.0)
            samples = {n: [0.02 + f(n) * scale * (1 + rng.uniform(-0.03, 0.03)) for _ in range(5)] for n in SIZES}
            with self.subTest(model=model):
                self.assertIn(model, analyse(samples, "time")["verdict"])

    def test_n_plus_one_queries_are_linear_without_doubt(self):
        self.assertEqual("O(n)", analyse({n: [1.0 + n] for n in (10, 20, 40, 80, 160)}, "stdout")["verdict"])

    def test_a_constant_count_is_constant(self):
        self.assertTrue(analyse({n: [3.0] for n in (10, 20, 40, 80, 160)}, "stdout")["verdict"].startswith("O(1)"))

    def test_warns_when_the_growth_changes_at_the_largest_size(self):
        costs = {10: [10.0], 20: [20.0], 40: [40.0], 80: [80.0], 160: [160.0], 320: [2000.0]}
        self.assertTrue(any("misses the largest size" in w for w in analyse(costs, "stdout")["warnings"]))
        steady = analyse({n: [5.0 + n] for n in costs}, "stdout")
        self.assertEqual(([], 0.0), (steady["warnings"], steady["prediction"]["relative_error"]))

    def test_measure_runs_each_size_and_reads_the_last_number(self):
        cmd = f"{sys.executable} -c 'print(\"rows\", {{n}} * 2)'"
        self.assertEqual({1: [2.0], 2: [4.0], 3: [6.0]}, measure(cmd, [1, 2, 3], 1, 0, False, "stdout", 30))

    def test_a_printed_time_is_repeated_in_new_processes(self):
        with tempfile.TemporaryDirectory() as tmp:
            log = os.path.join(tmp, "runs")
            script = os.path.join(tmp, "bench.py")
            with open(script, "w") as f:
                f.write("import sys\nopen(sys.argv[2], 'a').write('x')\nprint(int(sys.argv[1]) * 2)\n")
            argv = ["x", "--cmd", f"{sys.executable} {script} {{n}} {log}", "--metric", "stdout", "--sizes", "10,20,40,80", "--json"]
            for extra, runs in (([], 4), (["--repeats", "3"], 12)):
                open(log, "w").close()
                out = io.StringIO()
                with mock.patch.object(sys, "argv", argv + extra), contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
                    self.assertEqual(0, main())
                self.assertEqual(runs, os.path.getsize(log))
                self.assertEqual("O(n)", json.loads(out.getvalue())["verdict"])

    def test_noise_in_a_printed_time_gives_a_warning(self):
        report = analyse({n: [n, n * 2.0, n * 3.0] for n in SIZES}, "stdout")
        self.assertTrue(any("High noise" in w for w in report["warnings"]))

    def test_the_slope_is_compared_on_the_same_sizes(self):
        text = to_markdown(analyse({n: [float(MODELS["O(n log n)"](n))] for n in SIZES}, "stdout"))
        self.assertIn("Log-log slope: 1.11. On these sizes without overhead: O(n) 1.00, O(n log n) 1.11, O(n^2) 2.00.", text)


if __name__ == "__main__":
    unittest.main()
