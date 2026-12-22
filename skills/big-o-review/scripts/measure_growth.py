#!/usr/bin/env python3
"""Measure how the cost of a command grows with input size n, and fit a Big O class.

The command template must contain {n}. The script runs it at each size in a mixed order, takes
the median of the repeats, and fits each candidate model cost = a + c * f(n). Then it fits again
without the largest size and checks how well the model predicts that size.

Cost is wall-clock time by default. With --metric stdout, the command must print
the cost as the last number on stdout (for example an SQL statement count).
A count does not have timing noise, so prefer it when you can get one.
A program that times itself (a JVM after warm-up) can print its time too. Then give --repeats 5
or more: each repeat is a new process, and only new processes are independent samples.

Examples:
  measure_growth.py --cmd "python3 bench.py {n}" --sizes 1000,2000,4000,8000,16000
  measure_growth.py --cmd "curl -sf -o /dev/null -H 'Authorization: Bearer $TOKEN' http://localhost:8080/api/v1/items?size={n}" \\
      --sizes 50,100,200,400,800 --shell
  measure_growth.py --cmd "./count-queries.sh {n}" --metric stdout --sizes 10,20,40,80

Standard library only. Python 3.10 or later.
"""
import argparse
import json
import math
import random
import re
import shlex
import statistics
import subprocess
import sys
import time

MODELS = {
    "O(1)": lambda n: 0.0,
    "O(log n)": lambda n: math.log2(n),
    "O(n)": lambda n: float(n),
    "O(n log n)": lambda n: n * math.log2(n),
    "O(n^2)": lambda n: float(n) ** 2,
    "O(n^3)": lambda n: float(n) ** 3,
    "O(2^n)": lambda n: 2.0 ** n,
}
# Models that a fit with noise often cannot separate. Report both when they are close.
NEIGHBOURS = {("O(n)", "O(n log n)"), ("O(1)", "O(log n)"), ("O(n log n)", "O(n^2)")}
AMBIGUITY_RATIO = 1.5
CV_WARN = 0.2
PREDICTION_WARN = 0.2  # relative error at the held-out largest size
MIN_TOTAL_SECONDS = 0.05


def run_once(cmd: str, n: int, use_shell: bool, metric: str, timeout: float) -> float:
    command = cmd.replace("{n}", str(n))
    # Windows parses the command string itself. shlex would remove the backslashes from its paths.
    args = command if use_shell or sys.platform == "win32" else shlex.split(command)
    start = time.perf_counter()
    proc = subprocess.run(args, shell=use_shell, capture_output=True, text=True, timeout=timeout)
    elapsed = time.perf_counter() - start
    if proc.returncode != 0:
        raise RuntimeError(f"Command failed with exit code {proc.returncode} at n={n}: {proc.stderr.strip()[:300]}")
    if metric == "time":
        return elapsed
    numbers = re.findall(r"-?\d+(?:\.\d+)?", proc.stdout)
    if not numbers:
        raise RuntimeError(f"No number on stdout at n={n}. With --metric stdout the command must print the cost.")
    return float(numbers[-1])


def measure(cmd, sizes, repeats, warmup, use_shell, metric, timeout, seed=0):
    """Run the sizes in a new random order in each round. Slow drift (heat, a filling cache, other load) then
    hits all sizes alike and does not look like growth."""
    samples = {n: [] for n in sizes}
    rng = random.Random(seed)
    for round_no in range(warmup + repeats):
        for n in rng.sample(sizes, len(sizes)):
            cost = run_once(cmd, n, use_shell, metric, timeout)
            if round_no >= warmup:
                samples[n].append(cost)
    for n in sizes:
        print(f"n={n}: median={statistics.median(samples[n]):.6g}", file=sys.stderr)
    return samples


def fit_model(sizes, costs, f):
    """Least squares for cost = a + c*f(n), with a >= 0 and c >= 0. Score = RMS of relative error."""
    xs = [f(n) for n in sizes]
    if any(math.isinf(x) or math.isnan(x) for x in xs):
        return None
    mean_x, mean_y = statistics.fmean(xs), statistics.fmean(costs)
    var_x = sum((x - mean_x) ** 2 for x in xs)
    if var_x == 0:
        c, a = 0.0, mean_y
    else:
        c = sum((x - mean_x) * (y - mean_y) for x, y in zip(xs, costs)) / var_x
        a = mean_y - c * mean_x
        if c < 0:
            c, a = 0.0, mean_y
        elif a < 0:
            # Fixed overhead cannot be negative: refit through the origin.
            a, c = 0.0, sum(x * y for x, y in zip(xs, costs)) / sum(x * x for x in xs)
    rel = [((a + c * x) - y) / y if y else (a + c * x) for x, y in zip(xs, costs)]
    return {"a": a, "c": c, "score": math.sqrt(statistics.fmean(r * r for r in rel))}


def loglog_slope(sizes, costs):
    pts = [(math.log(n), math.log(y)) for n, y in zip(sizes, costs) if n > 0 and y > 0]
    if len(pts) < 2:
        return None
    mx, my = statistics.fmean(p[0] for p in pts), statistics.fmean(p[1] for p in pts)
    den = sum((x - mx) ** 2 for x, _ in pts)
    return sum((x - mx) * (y - my) for x, y in pts) / den if den else None


def analyse(samples: dict, metric: str) -> dict:
    sizes = sorted(samples)
    costs = [statistics.median(samples[n]) for n in sizes]
    fits = {}
    for name, f in MODELS.items():
        if name == "O(2^n)" and max(sizes) > 60:
            continue
        result = fit_model(sizes, costs, f)
        if result:
            fits[name] = result
    ranked = sorted(fits.items(), key=lambda kv: kv[1]["score"])
    best, second = ranked[0], ranked[1] if len(ranked) > 1 else None
    verdict = best[0]
    if second and (best[0], second[0]) in NEIGHBOURS | {(b, a) for a, b in NEIGHBOURS}:
        if second[1]["score"] <= max(best[1]["score"] * AMBIGUITY_RATIO, 0.02):
            verdict = f"{best[0]} or {second[0]} (fit cannot separate them)"

    warnings = []
    if len(sizes) < 4:
        warnings.append("Fewer than 4 sizes. Use 5 or more sizes for a reliable fit.")
    if sizes[-1] / sizes[0] < 8:
        warnings.append("Size range is less than 8x. Use a wider range (for example 16x or 32x).")
    for n in sizes:
        vals = samples[n]
        if len(vals) > 1 and statistics.fmean(vals) > 0:
            cv = statistics.stdev(vals) / statistics.fmean(vals)
            if cv > CV_WARN:
                warnings.append(f"High noise at n={n} (CV={cv:.2f}). Increase --repeats or close other load.")
    if metric == "time":
        if costs[-1] < MIN_TOTAL_SECONDS:
            warnings.append("Largest run takes less than 50 ms. Fixed overhead can hide the growth. Use larger n.")
        if fits.get(best[0], {}).get("a", 0) > 0.8 * costs[-1]:
            warnings.append("Fixed overhead is more than 80% of the largest run. The growth term is not dominant yet.")

    lowest = [min(samples[n]) for n in sizes]
    if lowest != costs:
        by_min = min((r["score"], name) for name in fits if (r := fit_model(sizes, lowest, MODELS[name])))[1]
        if by_min not in verdict:
            warnings.append(f"The fastest runs fit {by_min}, but the medians fit {best[0]}. The noise decides the result. Add repeats.")

    # A good fit can still predict badly. Fit without the largest size, then compare the prediction with the measurement.
    prediction = None
    held_out = fit_model(sizes[:-1], costs[:-1], MODELS[best[0]]) if len(sizes) >= 4 else None
    if held_out and costs[-1]:
        predicted = held_out["a"] + held_out["c"] * MODELS[best[0]](sizes[-1])
        error = abs(predicted - costs[-1]) / costs[-1]
        prediction = {"n": sizes[-1], "predicted": predicted, "measured": costs[-1], "relative_error": round(error, 3)}
        if error > PREDICTION_WARN:
            warnings.append(f"{best[0]} fitted on the smaller sizes misses the largest size by {error:.0%}. "
                            "The class can change with n. Use larger sizes.")

    ratios = [
        {"from": a, "to": b, "ratio": round(cb / ca, 3) if ca else None}
        for (a, ca), (b, cb) in zip(zip(sizes, costs), zip(sizes[1:], costs[1:]))
    ]
    return {
        "metric": metric,
        "sizes": sizes,
        "median_costs": costs,
        "growth_ratios": ratios,
        "loglog_slope": loglog_slope(sizes, costs),
        "fits": [{"model": k, **{x: float(f"{v:.6g}") for x, v in r.items()}} for k, r in ranked],
        "prediction": prediction,
        "verdict": verdict,
        "warnings": warnings,
    }


def to_markdown(report: dict) -> str:
    unit = "s" if report["metric"] == "time" else "units"
    lines = [f"## Growth measurement ({report['metric']})", "", f"**Best fit:** {report['verdict']}", ""]
    lines += ["| n | median cost (" + unit + ") | ratio to previous n |", "|---|---|---|"]
    prev = {r["to"]: r["ratio"] for r in report["growth_ratios"]}
    for n, cost in zip(report["sizes"], report["median_costs"]):
        lines.append(f"| {n} | {cost:.6g} | {prev.get(n, '-')} |")
    slope = report["loglog_slope"]
    if slope is not None:
        # The slope of n log n depends on the sizes, so compare with the slope of each model on the same sizes.
        same = ", ".join(f"{m} {loglog_slope(report['sizes'], [MODELS[m](n) for n in report['sizes']]):.2f}"
                         for m in ("O(n)", "O(n log n)", "O(n^2)"))
        lines += ["", f"Log-log slope: {slope:.2f}. On these sizes without overhead: {same}."]
    lines.append("")
    lines += ["| model | relative error | a (fixed) | c |", "|---|---|---|---|"]
    for fit in report["fits"]:
        lines.append(f"| {fit['model']} | {fit['score']:.4f} | {fit['a']:.4g} | {fit['c']:.4g} |")
    if p := report["prediction"]:
        lines += ["", f"Prediction for n = {p['n']} from the smaller sizes: {p['predicted']:.4g}. "
                      f"Measured: {p['measured']:.4g} ({p['relative_error']:.0%} off)."]
    if report["warnings"]:
        lines += ["", "**Warnings:**"] + [f"- {w}" for w in report["warnings"]]
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--cmd", help="Command template. It must contain {n}.")
    parser.add_argument("--sizes", help="Comma-separated input sizes, for example 1000,2000,4000,8000,16000.")
    parser.add_argument("--repeats", type=int, help="Runs per size. The median is used. Default 5 for time, 1 for stdout.")
    parser.add_argument("--warmup", type=int, default=1, help="Untimed runs per size before the timed runs. Default 1.")
    parser.add_argument("--metric", choices=["time", "stdout"], default="time")
    parser.add_argument("--shell", action="store_true", help="Run the command through the shell (pipes, $VARS).")
    parser.add_argument("--timeout", type=float, default=300, help="Seconds per run. Default 300.")
    parser.add_argument("--json", action="store_true", help="Print JSON instead of Markdown.")
    args = parser.parse_args()

    if not args.cmd or "{n}" not in args.cmd:
        parser.error("--cmd is required and must contain {n}")
    if not args.sizes:
        parser.error("--sizes is required")
    sizes = sorted({int(s) for s in args.sizes.split(",") if s.strip()})
    if len(sizes) < 3 or sizes[0] <= 0:
        parser.error("--sizes needs 3 or more positive values")
    repeats = args.repeats if args.repeats is not None else 5 if args.metric == "time" else 1
    if repeats < 1:
        parser.error("--repeats must be 1 or more")

    warmup = args.warmup if args.metric == "time" else 0  # a count needs no warm-up
    try:
        samples = measure(args.cmd, sizes, repeats, warmup, args.shell, args.metric, args.timeout)
    except (RuntimeError, OSError, subprocess.TimeoutExpired) as exc:
        print(exc, file=sys.stderr)
        return 1
    report = analyse(samples, args.metric)
    print(json.dumps(report, indent=2) if args.json else to_markdown(report))
    return 0


if __name__ == "__main__":
    sys.exit(main())
