# Big O rules

Read this file for recursion, amortized cost, space, or a class that you are not sure of. The cost of library calls is in the pattern file of each stack.

## Contents

1. Derivation rules
2. Loop patterns
3. Recursion
4. Amortized analysis
5. Space complexity
6. Feasible sizes

## 1. Derivation rules

Count the dominant operation as a function of each input size. Then apply these rules.

- **Drop constants and lower-order terms.** 5n² + 6n + 4 is O(n²). 2n, 3n and 4n + 10 are all O(n).
- **Sequential steps add.** A loop over n, then a second loop over n, is n + n = O(n).
- **Nested steps multiply.** A loop over n inside a loop over n is O(n²). A nesting depth of m is O(n^m).
- **Different inputs get different variables.** Loops over a and b in sequence are O(a + b). Nested, they are O(a·b). Combine variables only when they refer to the same input. 6m²n is O(m²n), not O(n³).
- **Log base is a constant factor.** O(log₂ n) = O(log n).
- **A call costs what its body costs.** This includes library calls, framework calls and calls into other classes. Some cheat sheets list "calling a function" as O(1). That is wrong for this purpose when the called body loops, sorts, searches or does I/O. Find the cost of the body, then multiply it by the number of calls.
- **A database or network call is one round trip.** A repository call or a lazy association inside a loop is one query per iteration. Count round trips separately from CPU steps.
- **Early exit does not change the worst case.** A `break` or `return` on the first match lowers the best case only. A search that can fail still scans all n elements.
- **State the case.** Write "worst", "average" or "amortized" next to each class.

Two different axes apply. The case selects which cost function you analyse. The bound says how tight the statement about that function is.

| Term | Meaning |
|---|---|
| Worst case | The cost function for the most expensive input of size n |
| Average case | The expected cost over a distribution of inputs (for example, a hash map with a good hash) |
| Amortized | A guaranteed bound per operation, averaged over a sequence of operations. It is not an average over inputs. |
| O(f) | Upper bound: the cost grows no faster than f |
| Ω(f) | Lower bound: the cost grows at least as fast as f |
| Θ(f) | Tight bound: both O(f) and Ω(f) |

"Big O means worst case" is a common simplification, not the definition. Each case can have O, Ω and Θ bounds. In the report, the class is normally an O bound on the worst case. Say so when you report an average or amortized class.

## 2. Loop patterns

Find the iteration count from the start value, the end condition and the step. Then multiply nested counts and add sequential blocks.

| Loop shape | Iterations | Class |
|---|---|---|
| `for (i = 0; i < n; i++)` (step `+= c`) | n / c | O(n) |
| `for (i = 1; i < n; i *= 2)` or `i /= 2` | log₂ n | O(log n) |
| Outer `i` to n, inner `j` to `i` (triangular) | n(n+1)/2 | O(n²) |
| Outer `i` to n, inner loop halves or doubles to n | n · log n | O(n log n) |
| Outer loop halves `i`, inner loop runs `i` times | n + n/2 + n/4 + ... ≤ 2n | O(n) |
| `for (i = 1; i * i <= n; i++)` | √n | O(√n) |
| Two pointers that move toward each other, or both forward | at most n moves in total | O(n) |
| Sliding window (right edge forward, left edge forward) | at most 2n moves in total | O(n) |

Two-pointer and sliding-window code often has a `while` inside a `for`. It is still O(n), because each pointer only moves forward and never resets. Check that no pointer resets on each outer iteration. If one does, the code is O(n²).

A stream pipeline is a loop. `list.stream().filter(...).map(...)` over n elements is O(n) times the cost of each lambda. A lambda that calls `contains` on a list is a nested loop.

## 3. Recursion

### Recursion tree method

1. Write the recurrence: T(n) = (number of calls) · T(size of each call) + (work outside the calls).
2. Draw the tree. Each level shows the subproblem sizes and the work at that level.
3. Find the depth of the tree and the work per level.
4. Add the work over all levels.

A recursion with branching factor b and depth d makes O(b^d) calls. A brute-force search over 26 letters to length n is O(26^n).

### Common recurrences

| Recurrence | Class | Example |
|---|---|---|
| T(n) = T(n−1) + O(1) | O(n) | Recursive list traversal, factorial |
| T(n) = T(n−1) + O(n) | O(n²) | Selection sort written recursively |
| T(n) = 2T(n−1) + O(1) | O(2ⁿ) | Naive Fibonacci (bound), Towers of Hanoi |
| T(n) = T(n/2) + O(1) | O(log n) | Binary search |
| T(n) = 2T(n/2) + O(n) | O(n log n) | Merge sort |
| T(n) = 2T(n/2) + O(1) | O(n) | Recursive traversal of a balanced binary tree |

### Master Theorem

Let a ≥ 1 and b > 1 be constants, and T(n) = a·T(n/b) + f(n). Compare f(n) with n^(log_b a).

| Case | Condition | Result |
|---|---|---|
| 1 | f(n) = O(n^(log_b a − ε)) for some ε > 0 | T(n) = Θ(n^(log_b a)) |
| 2 | f(n) = Θ(n^(log_b a)) | T(n) = Θ(n^(log_b a) · log n) |
| 3 | f(n) = Ω(n^(log_b a + ε)) for some ε > 0, and a·f(n/b) ≤ c·f(n) for a constant c < 1 and all large n | T(n) = Θ(f(n)) |

The case-3 inequality is the regularity condition. Check it before you use case 3.

Limits of the theorem:
- It applies only to the form a·T(n/b) + f(n). It does not apply to T(n−1) recurrences. For those, sum the terms or use a recursion tree.
- There are gaps between the cases, for example f(n) = n^(log_b a) / log n. Use a recursion tree or substitution there.

### Memoization

Overlapping subproblems make plain recursion exponential. Memoization or a dynamic-programming table computes each state once. The cost then becomes:

cost = (number of distinct states) × (work per state, not counting the recursive calls)

Fibonacci with a memo has n states and O(1) work per state, so it is O(n). A memo keyed on (i, j) with i < n and j < m and O(k) work per state is O(n·m·k). Memory is O(number of states) for the memo, plus the stack depth.

## 4. Amortized analysis

Amortized cost applies to a sequence of operations on a data structure, not to one call. The aggregate method divides the total cost of m operations by m. The bound holds for every sequence. It does not depend on the input distribution.

- **Dynamic array append** (`ArrayList.add`, Python `list.append`, JS `push`): a full array allocates a larger array, for example double the size. It then copies all elements. One append can cost O(n). n appends cost O(n) in total, so each append is amortized O(1).
- **Hash table resize** (`HashMap.put`, Python `dict`): the map rehashes when the entry count exceeds load factor × capacity. The new table has about twice the buckets. One `put` can then cost O(n). The resize cost is amortized O(1) for each `put`. The lookup cost is average O(1) with a good hash.

Amortized O(1) is not enough in these cases:
- **Latency in a request path.** One request can pay the full O(n) copy or rehash. If a p99 or a timeout matters, report the worst single operation as well.
- **A bad hash.** Many keys in the same bucket make `get` and `put` slower than O(1). The amortized argument does not protect against this.

## 5. Space complexity

- **Auxiliary space** is the extra memory the code allocates. **Total space** also counts the input. Report auxiliary space unless the caller asks otherwise.
- Loop counters and accumulators are O(1).
- **Recursion stack.** A recursion of depth d uses O(d) stack frames, even with O(1) locals per frame. Recursive binary search uses O(log n) stack. A naive recursive traversal of a list or a deep tree uses O(n) stack and can overflow the stack. The O(log n) space of quicksort is stack space.
- **Copies.** These calls allocate a new structure of size k each time:
  - Python slices `a[i:j]` and JS `slice`, `concat`, `[...a]`, `{...o}`.
  - Java `new ArrayList<>(list.subList(i, j))`, `toArray`, `stream().toList()`. `List.copyOf` can skip the copy when its input is already unmodifiable.
  - A copy inside a loop or inside a recursive call multiplies time and memory. Java `subList` without a copy is a view and costs O(1) to create.
- **Streaming instead of buffering.** Reading a whole file, result set or response into memory is O(n) space. A stream, an iterator, a cursor or paged reads keep the memory O(1) or O(page size). For file uploads, stream the bytes. Do not hold the full file in the heap.

## 6. Feasible sizes

Rule of thumb only. The table assumes about 10^8 simple in-memory steps in one second. It does not count round trips. One database or network call costs far more than one step, so count round trips separately (section 1).

| Class | Rough max n for about one second |
|---|---|
| O(log n) | any n |
| O(√n) | about 10^16 |
| O(n) | about 10^8 |
| O(n log n) | about 4 × 10^6 |
| O(n²) | about 10^4 |
| O(n³) | about 450 |
| O(2ⁿ) | about 26 |
| O(n!) | about 11 |

Sources: MIT 6.1200J (Spring 2024) lecture 7 notes, CMU 15-451 (S25) lecture 7 notes, Java 21 API docs, docs.python.org, MDN.
