# Algorithm patterns

Read this file for in-memory loops over two or more inputs, recursion, searches, rankings and regexes on long text in any language.

These are standard algorithm results. n and m = input sizes, q = number of queries, k = result size.

| pattern (code shape) | cost before | cost after | fix |
|---|---|---|---|
| Memoization: recursion with overlapping sub-calls (`f(n-1) + f(n-2)`), or a graph walk with no `visited` set | exponential, for example O(2ⁿ) | O(states × work per state) | Memoize with a `Map` cache or `@functools.cache`. Or use bottom-up DP. Add a `visited` set for graphs. |
| Sort + two pointers: pair search over all (i, j), for example two items that sum to X, or interval overlap | O(n²) | O(n log n), or O(n) with a hash set | Sort, then move two pointers. Or keep a Set of complements. |
| Binary search: linear search on sorted data (`stream().filter(x -> x.ts >= t).findFirst()`) | O(n) per query | O(log n) per query | Use `Collections.binarySearch`, `TreeMap.floorKey` or `ceilingKey`, or Python `bisect`. |
| Prefix sums: a loop that sums `arr[l..r]` for each of q queries | O(n·q) | O(n+q) | Build a prefix-sum array once. Then `sum(l, r) = pre[r+1] - pre[l]`. |
| Precomputed map: an inner scan for a match per outer element (a list lookup or a nested join loop) | O(n·m) | O(n+m), plus O(m) memory | Build a Map or Set of the inner collection once, before the loop. |
| Early exit: a loop that continues after it finds the answer, `filter(...).count() > 0`, `filter(...).toList().isEmpty()` | O(n) always | O(position of first match) | Use `break`, `anyMatch` or `findFirst`. |
| Invariant work in the loop body: `new ObjectMapper()`, `DateTimeFormatter.ofPattern`, regex compile, config lookup, a DB or HTTP call with the same arguments | k·c | c once | Move it before the loop. Keep it in a `static final` field. |
| Top-k by full sort: `sorted(...).limit(k)`, or sort then slice | O(n log n) | O(n log k) | Use a `PriorityQueue` of size k, or `heapq.nlargest`. |
| Bounding-box prefilter: an exact geometry or per-cell test against every shape | n·m exact tests (unverified) | same class, exact tests only on box hits (unverified) | Test the bounding box first. Run the exact test only on the hits. |
| Regex where two quantifiers can match the same text (`(a+)+`, `(\w\|\d)+`, `\s*#?\s*$`), or an unanchored `\s+$`, on a long text L that a user controls | O(L²) or more, some O(2^L) | O(L) | Use `strip()` or `stripTrailing()`, or rewrite the regex so that only one quantifier can match each character. A length limit is a fix only when the growth is not exponential. |

- A regex with this shape is a candidate, not a finding: in npm and PyPI, more than 90% of them were linear (Davis et al., 2018). Prove it: time a string that almost matches (many spaces, then `x`) at growing lengths. Java, Python, JavaScript, PHP, Ruby and the default .NET engine backtrack. Go `regexp`, Rust `regex` and .NET `NonBacktracking` do not.
- Each map fix costs O(m) extra memory. If m is a full table, do the work in the database.
- Do not buffer a full streamed payload (for example a blob upload) to fix a loop.
- If the fast version needs much more code and n is bounded, keep the simple version. Add a one-line comment with the bound.

## Bounded and amortized cases: do not flag

- A loop over enum values, fixed config lists, or an input with a documented small limit.
- Append to a growing array, and insert into a hash map: one call can cost O(n) at a resize, n calls cost O(n) in total.
- A list scan over fewer than about 50 elements. It is often faster than a hash set (a rule of thumb).
- A sort of data that is almost sorted: the Java and Python sorts are adaptive.
- One-time startup code, unless it reads data that grows.
- A hash lookup with keys from an untrusted source and a weak hash can become O(n). A map is not always a win.
