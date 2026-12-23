<div align="center">

# big-o-review

**Find the code that is fast today and slow when your data grows.**

[![Tests](https://github.com/saedrajab/big-o-review/actions/workflows/validate.yml/badge.svg)](https://github.com/saedrajab/big-o-review/actions/workflows/validate.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-black.svg)](LICENSE)
[![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B-black.svg)](#install)

[Example](#example) · [Install](#install) · [Use](#use) · [How it works](#how-it-works) · [Limits](#limits) · [Contributing](#contributing)

</div>

An export with 50 orders is fast. The same export with 20,000 orders times out. `big-o-review` is a skill for AI coding agents that finds such code and shows the evidence.

It looks for N+1 queries, network calls in loops, nested loops, hidden linear scans, growing copies, slow regexes and exponential recursion. It reads Python, Java, Kotlin, C#, JavaScript, TypeScript, Go, Rust, PHP and Ruby.

For each finding, you get what grows, how large it gets, the Big O now and after the fix, the evidence, and the smallest change. The skill does not change your code.

## Example

You ask:

> The order CSV export gets really slow for customers with around 20k orders. What should I change?

The report starts with the findings, the most severe first:

| # | Severity | Problem | Now | After the fix |
|---|---|---|---|---|
| 1 | high | Export runs two queries per order | `up to 2o queries` | `2 queries` |
| 2 | medium | CSV string is copied for each row | `O(o²)` | `O(o)` |
| 3 | medium | Unused list is searched for each order | `O(o²)` | `O(1)` |

At 20,000 orders, the first fix replaces up to **40,000 queries with 2**.

<details>
<summary><b>Show the full first finding</b></summary>

### 1. Export runs two queries per order (high)

- **Where:** `OrderReportService.java:26` in `buildCsv`, runs per request (assumption)
- **Problem (N+1 query):** The loop over `orderIds` calls `findById` for the order and for its customer, up to 40,000 queries at 20,000 orders.
- **Cost:** `up to 2o queries` → `2 queries` (derived; o = orders). At o = 20,000: 40,000 → 2 queries, 20,000x less.
- **Fix:** Load orders and customers with `findAllById` before the loop

Before:

```java
for (Long id : orderIds) {
    Order order = orderRepository.findById(id).orElseThrow();
    Customer customer = customerRepository.findById(order.getCustomerId()).orElseThrow();
```

After:

```java
Map<Long, Order> orders = orderRepository.findAllById(orderIds).stream()
    .collect(toMap(Order::getId, identity()));
Set<Long> customerIds = orders.values().stream()
    .map(Order::getCustomerId).collect(toSet());
Map<Long, Customer> customers = customerRepository.findAllById(customerIds).stream()
    .collect(toMap(Customer::getId, identity()));
for (Long id : orderIds) {
    Order order = Optional.ofNullable(orders.get(id)).orElseThrow();
    Customer customer = Optional.ofNullable(customers.get(order.getCustomerId())).orElseThrow();
```

- **Trade-off:** All orders are in memory at once. Some databases limit the number of values in one query. Then load in batches of 1,000, which gives up to 40 queries.
- **How to check:** Count the queries of one export with 10 and with 100 orders. The numbers must be equal.

</details>

<sub>Shortened report for a [sample file](evals/java-order-export/files/OrderReportService.java) with planted problems. The costs are derived from the code, not measured.</sub>

## Install

```bash
npx skills add saedrajab/big-o-review
```

This works for Claude Code, Codex, Cursor, Gemini CLI, GitHub Copilot and the other agents that the `skills` tool supports. You need Python 3.10 or later. The scripts use only the standard library.

<details>
<summary><b>Other ways to install</b></summary>

As a Claude Code plugin:

```bash
claude plugin install big-o-review --marketplace saedrajab/big-o-review
```

By hand: copy the folder `skills/big-o-review` to `~/.claude/skills/` (Claude Code) or to `~/.agents/skills/` (most other agents).

</details>

## Use

Ask in your own words, for example "Why does the export get slow with 20,000 orders?", or give a scope:

| Claude Code, Cursor, Copilot | Checks |
|---|---|
| `/big-o-review` | the main sources of the project |
| `/big-o-review src/orders` | a folder or a file |
| `/big-o-review OrderService#export` | one method and what it calls |
| `/big-o-review diff` | the uncommitted changes |
| `/big-o-review branch feature/search` | the files that a branch changed |

In Codex, use `$big-o-review`.

**The report** goes to `big-o-reports/<date>-<time>.md` in your project. Each finding is a small work item that you can paste into a ticket or give to an agent. The report also names places outside the scope that have the same shape.

**The next run** of the same scope checks only the files that changed, and marks each finding as new, open or fixed.

**To dismiss a finding**, tell the agent why. It adds a line to `.big-o-review-suppress.json`, which your team can share.

**Automatic start:** the skill runs when you ask for it. Claude Code can also start it by itself when your request fits its description. To prevent that, add the line `disable-model-invocation: true` to the frontmatter of the installed `SKILL.md`. It is not in this repository, because other tools reject files with this field.

## How it works

1. **Scan.** `scan_hotspots.py` lists the places to read, with the function and the loop of each one. It reads Python (with the `ast` module), Java, Kotlin, C#, JavaScript, TypeScript, Go, Rust, PHP and Ruby.
2. **Derive.** The agent reads these functions and counts. It uses a pattern file for each stack, with the fixes that JPA, EF Core, Django, SQLAlchemy, Rails, Laravel, Prisma, TypeORM and GORM document.
3. **Prove.** Each finding is labelled *derived*, *counted* or *measured*. `measure_growth.py` runs a command at growing sizes, fits a class, and tests the fit at the largest size. For a program that prints its own time or count, use `--metric stdout`.
4. **Check.** `render_report.py` refuses a report that has a finding without its evidence, location, input or class.

### The research behind it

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

## Contributing

Issues, forks and pull requests are welcome. The most useful report is a real false alarm or a real problem that the skill missed. [CONTRIBUTING.md](CONTRIBUTING.md) shows how to run the tests and add a rule.

If the skill finds a slow path in your code, a star helps other developers find it.

## License

[MIT](LICENSE)
