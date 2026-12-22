# Go, Rust, Ruby and PHP patterns

Letters: n = size of the scanned collection, m = passes of the loop, N = parent rows, Q = round trips.

## Contents

1. Go
2. Rust
3. Ruby and Rails
4. PHP and Laravel

## 1. Go

| Shape | Before | After | Fix |
|---|---|---|---|
| `slices.Contains(xs, x)` or `slices.Index` in a loop | O(n·m) | O(n + m) | `map[T]struct{}` once, before the loop |
| `append([]T{x}, xs...)`, `slices.Insert(xs, 0, x)`, `slices.Delete` one by one | O(n) per call | O(n) in total | Append and reverse once. Delete all together, or `slices.DeleteFunc` |
| `s += x` on a string | O(L²) | O(L) | `strings.Builder` |
| `regexp.MustCompile` or `regexp.MatchString` in a loop | compile per pass | once | A package variable |
| `db.Query`, `QueryRow` or `Exec` per element | Q = N | Q = 1 | `WHERE id = ANY($1)` or an `IN` list. For writes, a multi-row `INSERT` or `COPY` |
| GORM: `db.Where("user_id = ?", u.ID).Find(&orders)` per user | Q = 1 + N | Q = 2 | `Preload("Orders")`. `Joins` works for has-one and belongs-to only |
| GORM: `db.Create(&x)` per element | Q = N | Q = N / batch | `db.Create(&slice)` or `CreateInBatches(xs, 100)` |

Do not flag `q = q[1:]` (it copies nothing), `rows.Scan` in `for rows.Next()`, or `append(xs, x)` (amortized O(1)).

Sources: [slices](https://pkg.go.dev/slices), [GORM preload](https://gorm.io/docs/preload.html), [GORM create](https://gorm.io/docs/create.html).

## 2. Rust

| Shape | Before | After | Fix |
|---|---|---|---|
| `vec.contains(&x)` or `iter().position(..)` in a loop | O(n·m) | O(n + m) | `HashSet` or `HashMap` |
| `vec.remove(0)`, `vec.insert(0, x)` | O(n) per call | O(1) | `VecDeque`. `swap_remove` when the order is not important |
| `Regex::new` in a loop | compile per pass | once | `std::sync::LazyLock` |
| sqlx or Diesel query per element | Q = N | Q = 1 or 2 | sqlx: `QueryBuilder::push_values`, or arrays with `UNNEST`. Diesel: `belonging_to(&parents)` with `grouped_by` |
| `.await` on an independent request in a loop | one after the other | in parallel | `futures::stream` with `buffer_unordered(k)` |

Costs: `HashMap` get is O(1) expected, `BTreeMap` get is O(log n), `VecDeque` is O(1) at both ends. `HashSet::contains(&x)` looks the same as `Vec::contains(&x)`: find the declaration.

Sources: [std::collections](https://doc.rust-lang.org/std/collections/index.html), [Vec](https://doc.rust-lang.org/std/vec/struct.Vec.html), [Diesel relations](https://diesel.rs/guides/relations.html).

## 3. Ruby and Rails

First look for `strict_loading_by_default` and `.strict_loading`. They turn a lazy load into an error or a log line.

| Shape | Before | After | Fix |
|---|---|---|---|
| `books.each { \|b\| b.author.name }` | Q = 1 + N | Q = 2, or 1 | `includes(:author)`. `preload` forces 2 queries, `eager_load` forces a join |
| `User.find(id)` or `User.find_by` per element | Q = N | Q = 1 | `User.where(id: ids).index_by(&:id)` |
| `create` or `save` per element | Q = N | Q = 1 | `insert_all`. It runs no callbacks and no validations |
| `Model.all.each` on a large table | all rows in memory | 1,000 rows at a time | `find_each` |
| `array.include?(x)` in a loop | O(n·m) | O(n + m) | `Set.new(array)` |
| `s += x`, `arr += [x]` | O(n²) copies | O(n) | `<<` |

Do not flag `find_each` and `in_batches` (one query per batch: report 1 + N / 1000), `Set#include?`, or `where(...)` that only builds a query. If the project uses Bullet or RuboCop Performance, use their result.

Source: [Active Record querying](https://guides.rubyonrails.org/active_record_querying.html).

## 4. PHP and Laravel

First look for `Model::automaticallyEagerLoadRelationships`. With it, the first access loads the relation for the whole collection, so a relation property in a loop is not an N+1. `preventLazyLoading` is often on in development only.

| Shape | Before | After | Fix |
|---|---|---|---|
| `foreach ($users as $u) { $u->posts }` | Q = 1 + N | Q = 2 | `User::with('posts')`, or `$users->loadMissing('posts')` |
| `$post->comments` is loaded, but `$comment->post->title` runs a query | Q = N | Q = 0 | `chaperone()` on the relation |
| `User::find($id)` per element | Q = N | Q = 1 | `User::whereIn('id', $ids)->get()->keyBy('id')` |
| `->save()` or `::create()` per element | Q = N | Q = 1 | `insert([...])` or `upsert`. They send no model events |
| `in_array($x, $list)` or `array_search` in a loop | O(n·m) | O(n + m) | `array_flip($list)`, then `isset` |
| `$all = array_merge($all, $x)` in a loop | O(n²) copies | O(n) | Collect the parts, then `array_merge(...$parts)` once |
| `array_shift($queue)` in a loop | O(n) per call | O(1) | `SplQueue`, or a head index |

Do not flag `$s .= $x` on a local string, or `chunkById` (one query per chunk).

Source: [Eloquent relationships](https://laravel.com/docs/12.x/eloquent-relationships).
