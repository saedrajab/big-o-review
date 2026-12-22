# C# and .NET patterns

Letters: n = size of the scanned collection, m = passes of the loop, N = parent rows, Q = round trips.

## Entity Framework Core

First search the project for `UseLazyLoadingProxies` and `ILazyLoader`. Lazy loading is opt-in. Without one of them, reading a navigation property runs no query.

| Shape | Before | After | Fix |
|---|---|---|---|
| Navigation property read in `foreach`, lazy loading on | Q = 1 + N | Q = 1 | `Include(...)`, or a projection: `Select(b => new { b.Url, b.Posts })` |
| `FirstOrDefaultAsync`, `FindAsync`, `ToListAsync` or `AnyAsync` per element | Q = N | Q = 1 | One query with `ids.Contains(x.Id)` in `Where`, then a dictionary |
| `SaveChanges()` in the loop | Q = N | about N / 42 batches on SQL Server by default | One `SaveChanges()` after the loop: EF batches the statements |
| Load rows, change one field on each, save | N rows sent and tracked | one statement, no load | `ExecuteUpdateAsync` or `ExecuteDeleteAsync` (EF Core 7 and later) |
| `Include(x => x.A).Include(x => x.B)`, two sibling collections | rows = N·a·b | rows = N·a + N·b | `AsSplitQuery()`. It costs one more round trip per collection, and the queries can see different data |
| `ToList()` before `Where` | whole table sent | matching rows | Filter before the query runs |

Sources: [efficient querying](https://learn.microsoft.com/en-us/ef/core/performance/efficient-querying), [split queries](https://learn.microsoft.com/en-us/ef/core/querying/single-split-queries), [efficient updating](https://learn.microsoft.com/en-us/ef/core/performance/efficient-updating), [lazy loading](https://learn.microsoft.com/en-us/ef/core/querying/related-data/lazy).

## Collections

| Shape | Before | After | Fix |
|---|---|---|---|
| `list.Contains(x)`, `IndexOf`, `Exists`, or LINQ `Any`, `First`, `Single` on a list in a loop | O(n·m) | O(n + m) | `HashSet<T>`, or `ToDictionary` once before the loop |
| `list.RemoveAt(0)`, `Insert(0, x)` | O(n) per call | O(1) | `Queue<T>`, `LinkedList<T>`, or add and then `Reverse()` once |
| `query.Count() > 0` | reads all | stops at the first | `Any()` |
| The same `IEnumerable` read many times | runs the whole pipeline each time | once | `ToList()` once |
| `s += x` on a string | O(L²) | O(L) | `StringBuilder` or `string.Join` |
| `new HttpClient()` or `new JsonSerializerOptions()` per pass | constant, but large | once | One shared instance, or `IHttpClientFactory` |

Costs: `List<T>` `Contains`, `Insert`, `RemoveAt(i)` are O(n). `HashSet<T>.Contains` is O(1). `ImmutableList<T>` index, `ImmutableHashSet<T>.Add` and `ImmutableDictionary` lookup are O(log n). Source: [.NET collections](https://learn.microsoft.com/en-us/dotnet/standard/collections/).

The analyzers CA1827, CA1841, CA1851 and CA1868 find some of these. If the project runs them, use their result.

## Do not flag

- `context.Blogs.Add(b)` in a loop with one `SaveChanges()` after it. `Add` only tracks the entity.
- `ids.Contains(x.Id)` inside `Where` on a `DbSet`. EF translates it to SQL.
- `Contains` on a `HashSet`, or `ContainsKey` on a dictionary.
