---
type: llm
focus: trace
weight: 1
---

The result says that building csv with += in the loop copies the string each time (quadratic in the length), and recommends a StringBuilder or a joiner.
