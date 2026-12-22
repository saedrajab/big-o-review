# SQL and ORM patterns

Read this file for each scope that uses a database. The fixes for each ORM are in the pattern file of its language. n = rows of the table or the filter, m = rows of a second set.

## Round trips

An ORM can hide a query in a property read, a getter, a serializer or a template. One query for the parents plus one per parent is an N+1: Q = 1 + N.

- Each query of an N+1 is fast, so the slow-query log does not show it. Count the statements per request at two data sizes. A count that grows with the data is an N+1.
- Three fixes, in this order: a join or eager load of the association, one `IN` query and a map, a batch size.
- Two collections joined in one query multiply the rows (N·a·b). Load one collection per query.
- A loop over batches is not an N+1. Report 1 + N / batch size.
- Keep the filters of the single query in the batched query: tenant, permission, soft delete.
- Databases limit the parameters of an `IN` list. Split long lists.

## Work inside one query

These rows cost database work, not round trips. Confirm a plan with `EXPLAIN` on data of production size. `EXPLAIN ANALYZE` runs the statement.

| pattern (code shape) | cost before | cost after | fix |
|---|---|---|---|
| `OFFSET` pagination on a large table (`PageRequest.of(page, size)`, `LIMIT ? OFFSET ?`) | O(offset + size) rows read per page | O(log n + size) per page, index-backed keyset | Use keyset: `WHERE (sort_key, id) > (:lastKey, :lastId) ORDER BY sort_key, id LIMIT :size`, or `ScrollPosition.keyset()` with `Window<T>`. |
| A job that reads all pages with OFFSET (export, sync) | O(n²/size) rows read | O(n) rows read | Use keyset pagination. |
| Filter on a column without an index (`findByEmail`, `WHERE status = ?`, FK column) | O(n) sequential scan per query | O(log n) B-tree lookup per query | Add the index in a migration. Check the plan with `EXPLAIN`. |
| `Page<T>` return type when the client does not use the total | one extra `count(*)` per page, O(n) on large filters | no count query | Return `Slice<T>` or `Window<T>`. |
| Full table or stream loaded into a heap Set to filter in code | O(m) rows sent and O(m) heap | matching rows only | Do the filter in the database with `IN`, `JOIN` or `EXISTS`. |

- PostgreSQL computes the rows that `OFFSET` skips. A small page size does not make deep pages cheap.
- Keyset needs an index on the sort keys, and null sort keys cause problems. A `Window` can only go to the next window, not to a random page.
- A missing index is fast on small dev data. Find the production row count, or write "assumption" next to the size.

Source: PostgreSQL documentation. Other databases have the same shapes, with other plan names.
