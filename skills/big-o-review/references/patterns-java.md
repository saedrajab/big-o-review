# Java and Kotlin patterns

Letters: n = size of the scanned collection, m = size of a second one, k = passes of the loop, L = length of the built string. N = parent rows, B = batch size, Q = SQL round trips. A cost is for the whole loop. "(unverified)" means that no primary source confirmed it: measure it or say so in the report.

## Contents

1. Collections and strings
2. JPA, Hibernate and Spring Data
3. Cost of library calls
4. Do not flag

## 1. Collections and strings

On `ArrayList`, only `size`, `isEmpty`, `get`, `set`, `iterator` and `listIterator` are O(1), and `add` is amortized O(1). All other operations are linear.
Most fixes replace an inner linear scan with a `HashSet` or `HashMap` that you build once.

| pattern (code shape) | cost before | cost after | fix |
|---|---|---|---|
| `list.contains(x)`, `indexOf`, `lastIndexOf` on a List of n, in a loop over m items | O(n·m) | O(n+m) | Build `new HashSet<>(list)` once, before the loop. |
| `list.remove(Object)` in a loop of k calls | O(n·k) | O(n) | Use `list.removeIf(pred)` (one pass), or collect to a new list. |
| `arrayList.remove(0)` to drain a queue | O(n²) | O(n) | Use `ArrayDeque.poll()` (amortized O(1) per call), or iterate by index. |
| `for (int i ...) list.get(i)` on a `LinkedList` or an unknown `List` parameter | O(n²) | O(n) | Use for-each or an iterator, or use an `ArrayList`. |
| `list.removeAll(other)` or `retainAll(other)`, other is a List of m | O(n·m) | O(n+m) | Pass `new HashSet<>(other)`. |
| `hashSet.removeAll(list)` when the set is not larger than the list | O(n·m) | O(n+m) | Use `list.forEach(set::remove)`, or wrap the argument in a `HashSet`. |
| Two nested for-each loops that join lists on an id with `equals` | O(n·m) | O(n+m) | Group the inner list once with `groupingBy(B::aId)`, or `toMap` if unique. Get each match from the map. |
| `other.stream().filter(...).findFirst()` or `anyMatch` per outer element | O(n·m) | O(n+m) | Build a Map or Set once, before the loop. |
| `Collections.sort`, `list.sort`, `stream().sorted()` in a loop of k | O(k·n log n) worst case | O(n log n) once, or O(k log n) with a heap or tree | Sort once after the loop. Or keep a `TreeMap` or `PriorityQueue`. |
| `Pattern.compile`, `String.matches`, `replaceAll`, `split(regex)` with a compiled regex, in a loop of k | O(k·(c+len)), c = compile cost | O(c + k·len) | Use a `private static final Pattern`. Pattern is thread-safe. Matcher is not. |
| `s += x` on a String in a loop | O(L²) worst case | O(L) | Use `StringBuilder`, `String.join` or `Collectors.joining`. |
| HashMap or HashSet key with a constant or weak `hashCode()`, or mutable fields in it | O(n) per op (O(log n) with Comparable keys, unverified) | O(1) per op | Use record keys, or `Objects.hash` over the identity fields. Make keys Comparable as a back-up. |
| `new TreeMap<>()` with no `floorKey`, `ceiling*`, `headMap`, `subMap` or `firstKey` use | O(n log n) for n ops | O(n) for n ops | Use `HashMap`, or `LinkedHashMap` for insertion order. Keep TreeMap for range queries. |
| `CopyOnWriteArrayList.add` in a loop, or a write-heavy list | O(n²) for n adds | O(n) | Call `addAll` once. For write-heavy use, use `ConcurrentLinkedQueue`, `Collections.synchronizedList` or a lock. |
| `priorityQueue.remove(obj)` or `contains(obj)` in a loop of k | O(n·k) | O(k log n) | Use lazy deletion (mark the item, skip it on poll), or a `TreeSet`. |

- `String.split` has a fast path with no regex compile. It applies to a one-char delimiter that is not one of `.$|()[{^?*+\`. It also applies to a backslash plus one non-alphanumeric char. `split(",")` in a loop is cheap. `split("\\s+")` and `split("[,;]")` compile a Pattern on each call.
- `ArrayList.removeAll(list)` calls `list.contains` for each element, so the cost is O(n·m). Pass a HashSet.
- The scanner reads text, not types. `.contains()` on a HashSet or a HashMap key set is O(1). Find the receiver type before you report a lookup.

## 2. JPA, Hibernate and Spring Data

Round trips are the main cost here, not CPU. Count Q separately from CPU steps.
N+1 changes 1 query into 1+N queries. A getter or a repository method can hide a query.

| pattern (code shape) | cost before | cost after | fix |
|---|---|---|---|
| Lazy association read in a loop or a DTO mapper (`p.getChildren()`, `.stream().map(mapper::toDto)`) | Q = 1+N | Q = 1 (join fetch), or 1+⌈N/B⌉ (batch fetch) | Use `JOIN FETCH` in `@Query`, or `@EntityGraph(attributePaths = ...)`. |
| `@ManyToOne` or `@OneToOne` with the default EAGER fetch, loaded by JPQL without `JOIN FETCH` | Q = 1+N | Q = 1 | Set `fetch = FetchType.LAZY`. Fetch the association only where it is necessary. |
| Repository call per element: `findById(id)`, `findByX(x)`, `existsBy...`, `save(e)` in a loop | Q = N | Q = 1 for reads, ⌈N/B⌉ for writes | Use `findAllById(ids)` (one `IN` query, not for composite ids; the result has no fixed order and leaves out missing ids, so put it in a map and loop over the ids; for long lists, send batches of about 1,000 ids, because databases limit the parameters) or `findAllByXIn(Collection)`. Use `saveAll` with batching. |
| `saveAll` with `GenerationType.IDENTITY` ids, or with no `hibernate.jdbc.batch_size` | Q = N | Q = ⌈N/B⌉ | Use SEQUENCE ids. Set `batch_size` (10 to 50), `order_inserts` and `order_updates`. Call `flush()` and `clear()` per batch. |
| Two collection `JOIN FETCH` (or `@EntityGraph` with two collections) in one query | rows = N·C1·C2 | rows = N·C1 + N·C2 | Fetch one collection per query. Or use batch or subselect fetching. |
| Collection `JOIN FETCH` and a `Pageable` parameter in one method | all N·C1 rows loaded for each page (unverified) | size·C1 rows per page (unverified) | Page the parent ids first. Then fetch `WHERE id IN (:ids)` with join fetch. |
| Bulk update or delete as a loop of entity changes | Q = N, or ⌈N/B⌉ with batching | Q = 1 | Use one HQL `update` or `delete` statement. |

Inside one transaction, JPA returns an entity that it already loaded from the persistence context. `findById` in a loop then costs one query per **different** id: 20,000 orders of one customer need 1 customer query, not 20,000.

- Hibernate disables insert batching for IDENTITY ids, and it does not tell you. `saveAll` is a loop of `save`, and it does not batch by itself. No Spring Boot 4 default for `batch_size` is known, so assume that it is unset.
- Batch fetching (`@BatchSize`, `hibernate.default_batch_fetch_size`) reduces N+1 but does not solve it. Use a join fetch. Use batch fetching only where a join gives a Cartesian product.
- Each N+1 query is fast, so the slow query log does not show it. Count SQL statements per request (`hibernate.generate_statistics=true`). A count that grows with N shows N+1.

Other data access: jOOQ, JDBC and MyBatis have no lazy associations. Each query call in a loop is one round trip. Use an `IN` query for reads and `addBatch` for writes.

## 3. Cost of library calls

| Operation | Cost |
|---|---|
| `ArrayList` `get`, `set`, `size`, `iterator` | O(1) |
| `ArrayList.add(e)` at the end | amortized O(1) |
| `ArrayList` `contains`, `indexOf`, `remove(Object)`, `add(i, e)`, `remove(i)` | O(n) |
| `LinkedList` `addFirst`, `addLast`, `removeFirst`, `removeLast` | O(1) |
| `LinkedList.get(i)`, `set(i, e)` | O(n): traverses from the nearer end. `get(i)` in a loop is O(n²). |
| `ArrayDeque` `offer`, `poll`, `push`, `pop`, `peek` (both ends) | amortized O(1) |
| `ArrayDeque` `contains`, `remove(Object)` | O(n) |
| `HashMap` / `HashSet` `get`, `put`, `add`, `contains`, `remove` | average O(1), if the hash spreads the keys |
| `HashMap` / `HashSet` iteration | O(capacity + size) |
| `TreeMap` / `TreeSet` `get`, `put`, `add`, `containsKey`, `contains`, `remove` | O(log n) |
| `PriorityQueue` `offer`, `add`, `poll`, `remove()` | O(log n) |
| `PriorityQueue` `peek`, `size` | O(1) |
| `PriorityQueue` `contains`, `remove(Object)` | O(n) |
| String `a + b` in one expression | O(len(a) + len(b)) |
| String `s += x` on a growing string in a loop | O(n²) in total characters copied |
| `StringBuilder.append` | amortized O(length appended) |
| `StringBuilder.toString` | O(length) |

## 4. Do not flag

- `list.add`, `map.put`, `set.add`, `sb.append` in a loop: amortized O(1). Pre-sizing changes only a constant.
- `ArrayList.get(i)`, `arrayList.remove(size() - 1)`, `linkedList.removeFirst()`: O(1).
- `split(",")` or another one-character delimiter with no regex meaning: no regex compile.
- One `stream().filter(...).toList()` over one collection, outside a loop: O(n).
- `CopyOnWriteArrayList` with rare writes, for example listener lists.
- Loops over enum values and fixed config lists.

Sources: JDK 21 API docs and OpenJDK 21 source, Hibernate ORM 7 user guide, Spring Data JPA reference.
