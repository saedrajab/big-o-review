# Report format

The script turns this JSON into a Markdown file. The reader is a developer who fixes the findings one by one, without this conversation. So write each finding as a work item that stands alone: what is wrong, what to change, and how to know that it is done. Use short, plain sentences, and show the problem with classes, numbers and code. Put each fact in one field only. Put names from the code in backticks, except in `location`, `method`, `current` and `after`.

```json
{
  "title": "Big O review: order export",
  "scope": "src/orders",
  "summary": "The export loads each order and its customer with its own query. At 20,000 orders that is 40,001 queries. Load both in two batches.",
  "inputs": [{"symbol": "o", "meaning": "orders in one export", "size": "20,000", "source": "user"}],
  "findings": [{
    "title": "Export runs two queries per order",
    "pattern": "N+1 query",
    "rule_id": "db-call-in-loop",
    "path": "src/orders/export.py",
    "line": 41,
    "method": "build_csv",
    "location": "export.py:41",
    "frequency": "per request",
    "n": "o = orders",
    "current": "2o + 1 queries",
    "after": "3 queries",
    "evidence": "derived",
    "severity": "high",
    "why": "The loop over `order_ids` runs two SELECTs per pass, 40,001 at 20,000 orders.",
    "change": "Load orders and customers with `IN` queries before the loop",
    "impact": {"now": 40001, "after": 3, "unit": "queries", "at": "o = 20,000"},
    "before_code": "for id in order_ids:\n    order = orders.get(id)",
    "after_code": "by_id = {o.id: o for o in orders.get_many(order_ids)}",
    "trade_off": "All orders are in memory at once. Use batches of 1,000 if that is too much.",
    "check": "Count the queries of one export with 10 and with 100 orders. The numbers must be equal."
  }],
  "no_action": [{"location": "export.py:80", "class": "O(1)", "reason": "The loop runs over 5 status values."}],
  "not_checked": ["12 lower-priority scanner candidates. Run again with a path to check them."],
  "measurements": [],
  "scan": {"files": 12},
  "checked_files": "all"
}
```

| Field | Rule |
|---|---|
| `title`, `scope`, `summary`, `findings` | Required. `findings` can be an empty list. |
| `scope` | The scope string from step 1 of SKILL.md: `diff`, `branch <name>`, `Class#method`, or a path. |
| `rule_id`, `path`, `line`, `n`, `current`, `after`, `evidence`, `severity` | Required for each finding. |
| `path` | Relative to the project root. The file must exist. |
| `path` + `rule_id` + `method` | These three identify a finding across runs and in the suppression file. Do not invent a new id for a known pattern. |
| `current`, `after` | Only a class or a count: `O(o·i)`, `n + 1 queries`, `2 queries`. Use the letters from `n`. `after` is what the change really gives. If only the constant changes, write `same class, about 3x fewer steps`. |
| `evidence` | `derived`, `counted`, `measured`, or `measured, low confidence`. |
| `why` | The first sentence holds the full claim: what grows, with which call, at what size. |
| `impact` | Steps, rows, queries or milliseconds at the realistic size. Leave it out if you have no numbers. If you measured or timed the numbers, say so in `why`. |
| `inputs` | Each one needs a `size` and a `source` (`user`, `config`, `row count`, `assumption`). |
| `measurements` | The output of `measure_growth.py --json`, plus a `label`. With `--metric stdout`, add `unit` (`ms`, `queries`). Add `symbol` if the input has another letter than `n`. |
| `checked_files` | `"all"` for the whole scope, or the list of files that an incremental run checked. Open findings of the other files carry over from the last report. |
| `commit` | Required for a branch scope, and only there: the output of `git rev-parse <branch>`. The script fills in `HEAD` for the other scopes. |

Word limits: `title` 10, `summary` 60, `pattern` 6, `n` 8, `current` and `after` 8, `change` 15, `why` 40, `trade_off` 40, `check` 30, `reason` 15, each `not_checked` entry 20. Code: 15 lines.

The report starts with a table of all findings. Then each finding has its own section: where, problem, cost, fix, code before and after, trade-off, how to check. Leave out the code of a low finding when the fix is clear without it. New findings come first, then severity, then `frequency`.
