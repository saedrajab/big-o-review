# JavaScript and TypeScript patterns

Letters: n = size of the scanned array, m = passes of the loop, N = parent rows, Q = round trips.

## Language

| Shape | Before | After | Fix |
|---|---|---|---|
| `arr.includes`, `indexOf`, `find`, `findIndex`, `some`, `filter` in a loop or in a callback over another array | O(n·m) | O(n + m) | `new Set(arr)` or `new Map(arr.map(o => [o.id, o]))` once |
| `reduce((acc, x) => ({...acc, [k]: v}), {})`, `acc = [...acc, x]`, `acc = acc.concat(x)` | O(n²) | O(n) | Change the local accumulator, or `Object.fromEntries`, `flatMap`, `Map` |
| `queue.shift()` in a `while` loop | O(n²) by the specification | O(n) | A head index (`q[head++]`) or a ring buffer |
| `arr.unshift(x)` in a loop | O(n²) | O(n) | `push`, then `reverse()` once |
| `arr.splice(i, 1)` in a loop | O(n·k) | O(n) | One `filter` |
| `structuredClone(x)` or `JSON.parse(JSON.stringify(x))` in a loop | O(size) per pass | once | Clone once, outside the loop |
| `await` in a `for` loop, passes independent | round trips one after the other | same number, in parallel | `Promise.all` with a limit on parallel calls. A batch endpoint is better: it lowers the number |

Costs: `push` and `pop` are amortized O(1). `shift`, `unshift` and `splice` move elements: O(n) by the specification algorithm. Some engines optimize `shift`: measure before you call it high. `Map` and `Set` operations are O(1) on average in the common engines.

`await` in a loop is correct when a pass needs the result of the pass before it (cursors, retries, ordered writes, rate limits). Source: [ESLint no-await-in-loop](https://eslint.org/docs/latest/rules/no-await-in-loop).

## Prisma

| Shape | Before | After | Fix |
|---|---|---|---|
| `prisma.post.findMany({ where: { authorId: u.id } })` per user | Q = 1 + N | Q = 2 (Q = 1 with the `join` strategy, see below) | `include: { posts: true }`, or one query with `{ authorId: { in: ids } }` |
| `create` or `update` per element | Q = N | Q = 1 | `createMany`, `updateMany` |
| `cursor` with `take`, and an `orderBy` on a column that is not unique or can be null | can read all rows after the cursor: the SQL has no `LIMIT` | O(log n + take) with an index | Add a required unique column as the last sort key: `orderBy: [{ createdAt: 'desc' }, { id: 'desc' }]`. Check the SQL log |

`include` sends one query per table by default. It sends one query with the `join` strategy: that needs the preview feature `relationJoins` (PostgreSQL, CockroachDB, MySQL), and `join` is then the default. Both are a constant number of queries. Source: [Prisma join strategies](https://www.prisma.io/blog/prisma-orm-now-lets-you-choose-the-best-join-strategy-preview).

Do not flag `cursor` with `take` and a required unique sort key. Source for the missing `LIMIT`: [Prisma issue 15710](https://github.com/prisma/orm/issues/15710), open in December 2026.

`Promise.all(ids.map(id => prisma.user.findUnique(...)))` is fine: Prisma batches `findUnique` calls of the same tick. It does not batch `findMany`. A sequential `await` in a `for` loop is probably not batched: count the queries. Source: [Prisma query optimization](https://www.prisma.io/docs/orm/prisma-client/queries/advanced/query-optimization-performance).

## TypeORM

| Shape | Before | After | Fix |
|---|---|---|---|
| `await question.categories` in a loop (lazy relation, type `Promise<...>`) | Q = 1 + N | Q = 1 | `find({ relations: { categories: true } })` or `leftJoinAndSelect` |
| `repository.findOneBy({ id })` per element | Q = N | Q = 1 | `findBy({ id: In(ids) })` |
| `repository.save(x)` per element | Q = N or more | fewer | `insert([...])`, or `save([...])` |

`eager: true` works with `find*`, not with `QueryBuilder`. Source: [eager and lazy relations](https://typeorm.io/docs/relations/eager-and-lazy-relations).

GraphQL: a resolver that loads one parent's children runs once per parent. Use a DataLoader per request.

## Do not flag

- `{ ...item, extra }` in `map`: it copies one small object, not the growing result.
- `new Set(...).has(x)`, `map.get(x)`.
- `s += piece` in the common engines: they build strings as ropes. Measure it before you report it.
