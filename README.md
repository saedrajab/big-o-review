# big-o-review

An agent skill that finds what makes your code slow **as data grows**, and proves it.

It looks for N+1 queries, network calls in loops, nested loops, hidden linear scans, growing copies, slow regexes and exponential recursion. For each finding, the Markdown report shows what grows, how large it gets, the Big O now and after the fix, the evidence, and the smallest change. The skill does not change your code.

## Install

```bash
npx skills add saedrajab/big-o-review
```

This works for Claude Code, Codex, Cursor, Gemini CLI, GitHub Copilot and the other agents that the `skills` tool supports.

As a Claude Code plugin:

```bash
claude plugin install big-o-review --marketplace saedrajab/big-o-review
```

By hand: copy the folder `skills/big-o-review` to `~/.claude/skills/` (Claude Code) or to `~/.agents/skills/` (most other agents).

You need Python 3.10 or later. The scripts use only the standard library.

The skill runs when you ask for it. Claude Code can also start it by itself when your request fits its description. To prevent that, add the line `disable-model-invocation: true` to the frontmatter of the installed `SKILL.md`. It is not in this repository, because other tools reject files with this field.

## Use

| Claude Code, Cursor, Copilot | Checks |
|---|---|
| `/big-o-review` | the main sources of the project |
| `/big-o-review src/orders` | a folder or a file |
| `/big-o-review OrderService#export` | one method and what it calls |
| `/big-o-review diff` | the uncommitted changes |
| `/big-o-review branch feature/search` | the files that a branch changed |

In Codex, use `$big-o-review`. In any agent, you can also ask: "Why does the export get slow with 20,000 orders?"

The report goes to `big-o-reports/<date>-<time>.md` in your project. Each finding is a small work item: where, the problem, the cost, the fix, the code before and after, and how to check it. The report also names places outside the scope that have the same shape. You can paste it into a ticket or give it to an agent. The next run of the same scope checks only the files that changed, and marks each finding as new, open or fixed. To dismiss a finding, tell the agent why. It adds a line to `.big-o-review-suppress.json`, which your team can share.

## How it works

1. **Scan.** `scan_hotspots.py` lists the places to read, with the function and the loop of each one. It reads Python (with the `ast` module), Java, Kotlin, C#, JavaScript, TypeScript, Go, Rust, PHP and Ruby.
2. **Derive.** The agent reads these functions and counts. It uses a pattern file for each stack, with the fixes that JPA, EF Core, Django, SQLAlchemy, Rails, Laravel, Prisma, TypeORM and GORM document.
3. **Prove.** Each finding is labelled *derived*, *counted* or *measured*. `measure_growth.py` runs a command at growing sizes, fits a class, and tests the fit at the largest size. For a program that prints its own time or count, use `--metric stdout`.
4. **Check.** `render_report.py` refuses a report that has a finding without its evidence, location, input or class.

The method follows published results:

| Result | What the skill does |
|---|---|
| A fitted exponent cannot separate n from n log n: a fit with R² = 0.999 was about 60% too high at a larger size ([Goldsmith et al., 2007](https://web.stanford.edu/class/archive/cs/cs295/cs295.1086/papers/trend-prof.pdf)) | It compares models, reports both when they are close, and tests the largest size |
| Some JVM runs never become steady: about 11% of 5,860 forks ([Traini et al., 2022](https://arxiv.org/pdf/2209.15369)) | It repeats a JVM measurement in new processes |
| Identical programs showed a mean "speedup" of 1.12x ([PIE, 2024](https://arxiv.org/pdf/2302.07867)) | It measures the same version twice before it claims a gain |
| 17 of 25 rules from fixed bugs found more places with the same problem, 125 in total ([Jin et al., 2012](https://ece.uwaterloo.ca/~wshang/soen691/current/papers/pldi118-jin.pdf)) | It searches the project for the same shape after each finding |
| More than 90% of the regexes with a "dangerous" shape were linear ([Davis et al., 2018](https://par.nsf.gov/servlets/purl/10105720)) | It treats such a regex as a candidate, and times it |

These studies did not use this skill.

## Limits

- A derived class is a reviewed estimate, not a proof. Language models make mistakes when they name a class. Measure before you start a large change.
- The scanner knows no types. It misses a query that a property read hides, and it can list a lookup that is cheap. The agent must read the code.
- The scanner was tried on real code in Java, Python, C#, TypeScript and Ruby to find crashes and noise. Go, Rust and PHP have only the small samples in `tests/`. Nobody has measured its precision or recall.
- A strong model finds much of this without the skill. In a small test of an earlier version (3 cases in `evals/`, one run each, Claude), both found every real problem and gave no false alarm. The skill added the evidence labels, the report and the record for the next run. It used about 25,000 more tokens per review.

## What the scripts do on your machine

They read source files, and they write one Markdown file per run to `big-o-reports/`. They use no network. `measure_growth.py` runs the command that you or the agent give it.

## Develop

```bash
python3 -m unittest discover tests          # the scripts
claude plugin eval . --scaffold --allow-tools Bash Write Edit   # the skill, with and without it (costs tokens)
```

A new scanner rule needs a line in `tests/test_scan_hotspots.py` that it must find, and one that it must not find. Pull requests with real false alarms are welcome.

License: [MIT](LICENSE)
