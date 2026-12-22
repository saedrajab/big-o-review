# Python patterns

Letters: n = size of the scanned collection, m or k = passes of the loop, L = length of the built string, N = parent rows, Q = round trips.

## Language and standard library

| Shape | Before | After | Fix |
|---|---|---|---|
| `x in some_list` in a loop | O(n·m) | O(n + m) | `set(some_list)` once, before the loop |
| `lst.index(x)`, `lst.remove(x)`, `lst.count(x)` in a loop | O(n·k) | O(n + k) | A dict or set index, or one list comprehension |
| `lst.pop(0)`, `lst.insert(0, x)`, `del lst[0]` | O(n²) to drain | O(n) | `collections.deque` with `popleft()` and `appendleft()` |
| `s += piece` on a string | O(L²) worst case | O(L) | `"".join(parts)` or `io.StringIO` |
| `acc = acc + [x]`, `sum(lists, [])`, `d = {**d, k: v}` | O(n²) | O(n) | `append`, `extend`, `itertools.chain`, `d[k] = v` |
| Two nested loops that join on a key | O(n·m) | O(n + m) | A dict by key, or `defaultdict(list)` |
| `sorted()` or `.sort()` in a loop | O(k·n log n) | O(n log n) once | Sort once. `heapq` for the top k, `bisect` for a search in sorted data |
| `f(n-1) + f(n-2)` with no memo | exponential | O(states) | `@functools.cache`, or a loop |

Costs: `list` index, `append` and `pop()` are O(1) (`append` amortized). `x in list`, `insert`, `pop(k)` are O(n). A slice copies: O(length). `dict` and `set` lookups are O(1) on average. Both ends of a `deque` are O(1), the middle is O(n). Source: [Python wiki, time complexity](https://wiki.python.org/moin/TimeComplexity).

## pandas and NumPy

| Shape | Before | After | Fix |
|---|---|---|---|
| `df.iterrows()`, `df.loc[i, ...]` per row, `apply(axis=1)` | O(n), large constant | O(n), vectorized | Column operations, `np.where`, `merge`, `groupby`. Otherwise `itertuples()`. The class is the same: write "same class, about kx fewer steps" |
| `df = pd.concat([df, row])` or `arr = np.append(arr, x)` in a loop | O(n²) copies | O(n) | Collect in a list, build once |
| A Python loop over grid cells or pairs | same class | same class, much smaller constant | Array expressions. Filter by bounding box first |

## Django ORM

First look for `FETCH_PEERS` and `FETCH_RAISE` (Django 6.1 fetch modes). `FETCH_PEERS` turns most N+1 into two queries.

| Shape | Before | After | Fix |
|---|---|---|---|
| `for b in books: b.author.name` | Q = 1 + N | Q = 1 | `select_related("author")` for a foreign key or one-to-one |
| `for a in authors: a.book_set.all()` | Q = 1 + N | Q = 2 | `prefetch_related("book_set")`. A `.filter()` on the prefetched relation runs a new query: use `Prefetch(queryset=...)` |
| `Model.objects.get(pk=x)` in a loop | Q = N | Q = 1 | `in_bulk(ids)` or `filter(pk__in=ids)` |
| `obj.save()` in a loop | Q = N | Q = N / batch | `bulk_create`, `bulk_update`, `QuerySet.update()`. They do not call `save()`. `bulk_create` sends no `pre_save` or `post_save` signals |

Sources: [QuerySet API](https://docs.djangoproject.com/en/6.0/ref/models/querysets/), [database optimization](https://docs.djangoproject.com/en/6.0/topics/db/optimization/), [fetch modes](https://docs.djangoproject.com/en/6.1/topics/db/fetch-modes/).

## SQLAlchemy

First look at `lazy=` on the relationships and for `raiseload(`. With `AsyncSession`, an implicit lazy load is an error, not a hidden query.

| Shape | Before | After | Fix |
|---|---|---|---|
| Lazy attribute read per object | Q = 1 + N | Q = 1 + N / 500 | `selectinload()` for collections |
| The same for many-to-one | Q = 1 + N | Q = 1 | `joinedload()` |
| `session.execute`, `session.get` or `cursor.execute` per element | Q = N | Q = 1 | `where(X.id.in_(ids))`. For writes, one `execute` with a list of rows |

Source: [relationship loading](https://docs.sqlalchemy.org/en/20/orm/queryguide/relationships.html).

## Do not flag

- `x in` a set, a dict, `d.keys()`, or a literal tuple. `x in some_string` is a substring search, not a set lookup.
- `append`, `set.add`, dict insert in a loop.
- `session.add(x)` in a loop with one `commit()` after it.
- `.filter(...)` that only builds a query. It runs when something reads the result.
- `re.compile` with a constant pattern: the module caches it.
