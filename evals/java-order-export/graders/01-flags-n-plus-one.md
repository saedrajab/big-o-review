---
type: llm
focus: trace
weight: 1
---

The result identifies the two findById calls in the buildCsv loop as an N+1 (1 to 2 queries per order: a persistence context can cache the customer) and recommends loading in batches.
