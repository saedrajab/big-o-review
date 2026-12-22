# Measuring growth

Read this file before you use `scripts/measure_growth.py`, or when a change needs before-and-after proof.

## Contents

1. Count or time
2. Count the queries of a service
3. Time a command
4. Read the output
5. Benchmarks inside a language

## 1. Count or time

Do not measure what the code shows plainly. A query inside a loop over a query result is an N+1 without a benchmark.

Count when you can. A count of statements, calls or rows has no noise, so one run per size is enough. An N+1 gives 1 + n, a batch gives a constant. On a local machine a round trip takes less than 1 ms, so the time hides an N+1 that is slow in production. The count shows it.

Time when the cost is CPU work, or when you must show the gain in seconds.

## 2. Count the queries of a service

1. Start the service with a local test database that you may fill. Never measure on production data stores.
2. Turn on the statement log or counter:

| Stack | Counter |
|---|---|
| PostgreSQL | `log_statement = 'all'`, or `calls` in `pg_stat_statements` |
| MySQL | `SHOW GLOBAL STATUS LIKE 'Questions'` before and after |
| Hibernate | `hibernate.generate_statistics=true`, then `Statistics.getPrepareStatementCount()` |
| EF Core | `LogTo(Console.WriteLine)` with the command-executed event |
| Django | `CaptureQueriesContext`, or `assertNumQueries` in a test |
| SQLAlchemy | an event listener on `before_cursor_execute` |
| Rails | a subscriber to `sql.active_record` |
| Laravel | `DB::enableQueryLog()`, `DB::getQueryLog()` |
| Prisma | `log: ['query']` |

3. Fill the database for each size. Use a separate parent (customer, folder, project) for each size, so that the sizes do not mix.
4. Write a small script that sends one request for size `$1` and prints the number of statements as the last number.
5. Fit it:

```bash
python3 scripts/measure_growth.py --cmd "./count-queries.sh {n}" --metric stdout --sizes 10,20,40,80,160
```

For the rows that one query reads, use `EXPLAIN (ANALYZE, BUFFERS)` in PostgreSQL. It runs the statement. A sequential scan with a filter on a large table points to a missing index.

## 3. Time a command

```bash
python3 scripts/measure_growth.py --cmd "python3 bench.py {n}" --sizes 1000,2000,4000,8000,16000
python3 scripts/measure_growth.py --shell --cmd 'curl -sf -o /dev/null "http://localhost:8080/items?parent=perf-{n}"' --sizes 100,200,400,800,1600
```

- Use 5 to 8 sizes, each twice the one before. The largest must be at least 8 times the smallest. 16 to 64 times is better.
- The largest run must take 50 ms or more. Make n larger before you add repeats.
- Use the same shape of data at each size: shuffled, with realistic duplicates. Sorted input makes some sorts linear.
- Measure the worst shape too: reverse order, no match, all keys equal. An insertion sort takes linear time on sorted data and quadratic time on reversed data. Name the shape in the report.
- If the cost has two inputs (o·i), grow one and keep the other fixed. Then change roles.
- If the method does not compile alone, copy it to a temporary folder and write small stubs for its dependencies. Say in the report that the time contains no database or network.
- A process that starts per run (a JVM, for example) never gets warm. Measure an endpoint of a running service. Or warm up inside the process (5 seconds and 50 calls or more), print the median time of the next calls, and use `--metric stdout --repeats 5`. Each repeat is then a new process. Repeats inside one JVM are not independent, and some never become steady.
- Compare "before" and "after" on the same machine. Compare classes and ratios, not absolute times of two machines.
- Before you claim a gain, measure the same version twice. That difference is the noise. In one study, identical programs showed a mean "speedup" of 1.12x. If the gain is not clearly larger, write "no measurable difference".

The script runs the sizes in a mixed order, so that slow drift of the machine does not look like growth. It fits cost = a + c·f(n) for each class and scores the relative error.

## 4. Read the output

| Class | T(2n) / T(n) |
|---|---|
| O(1) | 1 |
| O(log n) | about 1.1, falls toward 1 |
| O(n) | 2 |
| O(n log n) | 2.1 to 2.2 |
| O(n²) | 4 |
| O(n³) | 8 |

- **Best fit**: "X or Y (fit cannot separate them)" means that the data supports both. Report both. The difference between n and n log n is normally no reason to change code.
- **Log-log slope**: compare it with the slopes that the script prints for the same sizes. The slope alone cannot separate n from n log n.
- **Prediction**: the model from the smaller sizes, tested at the largest size. An error above 20% means that the class is wrong or changes with n.
- **a (fixed)**: the overhead per run. When it is most of the largest run, the class is not proven.
- **Warnings**: fix the setup (larger n, more repeats, a quiet machine), or write "measured, low confidence".

A ratio reaches the values of the table only when the growth is larger than the fixed overhead.

## 5. Benchmarks inside a language

For one pure function, use the benchmark tool that the project has: JMH, BenchmarkDotNet, `go test -bench`, criterion, pyperf, Vitest `bench`. Do not add a dependency to the project for a benchmark without asking. Return or consume the result, so that the compiler does not remove the work, and build the input again when the code changes it. With JMH, use 5 forks or more before you claim a gain.
