# Agent-style query check — exploratory run

**What this is not:** not a benchmark, not proof of anything about any model or real project. The 45 queries were written by us to mimic what an AI agent produces for Relate. `PLAN_BUILT` means the planner accepted the query, not that results are correct. Fixes are planner-verified rewrites; behaviour preservation is not checked.

Totals on relate-db 1.4.0: 45 queries → first pass PLAN_BUILT 33 / REJECTED 11 / REVIEW_REQUIRED 1; of the 11 rejected, 5 pass planning after one verified rewrite.

| id | task | first check | after verified rewrite |
|---|---|---|---|
| a01 | count nodes per label | PLAN_BUILT | — |
| a02 | find people with a name property (old style) | REJECTED | PLAN_BUILT |
| a03 | find people with a name property (new style) | PLAN_BUILT | — |
| a04 | list labels via procedure | PLAN_BUILT | — |
| a05 | list relationship types via procedure | PLAN_BUILT | — |
| a06 | create node with APOC | REJECTED | no rewrite rule |
| a07 | unique constraint (Neo4j 5 syntax) | PLAN_BUILT | — |
| a08 | unique constraint (Neo4j 4 syntax) | REJECTED | PLAN_BUILT |
| a09 | range index | PLAN_BUILT | — |
| a10 | vector index | PLAN_BUILT | — |
| a11 | vector search via procedure | PLAN_BUILT | — |
| a12 | shortest path | PLAN_BUILT | — |
| a13 | very deep variable path | REJECTED | no rewrite rule |
| a14 | merge with on create | PLAN_BUILT | — |
| a15 | id() function | PLAN_BUILT | — |
| a16 | elementId() function | PLAN_BUILT | — |
| a17 | graph algorithm (GDS) | REJECTED | no rewrite rule |
| a18 | show indexes | PLAN_BUILT | — |
| a19 | show databases | PLAN_BUILT | — |
| a20 | create database | REJECTED | no rewrite rule |
| a21 | use another database | REJECTED | no rewrite rule |
| a22 | old parameter syntax | REJECTED | PLAN_BUILT |
| a23 | call subquery in transactions | PLAN_BUILT | — |
| a24 | count subquery | PLAN_BUILT | — |
| a25 | size of pattern (removed in Neo4j 5) | REJECTED | PLAN_BUILT |
| a26 | quantified path pattern | PLAN_BUILT | — |
| a27 | point distance | PLAN_BUILT | — |
| a28 | load csv remote | PLAN_BUILT | — |
| a29 | foreach create | PLAN_BUILT | — |
| a30 | reduce | PLAN_BUILT | — |
| a31 | datetime now | PLAN_BUILT | — |
| a32 | apoc text function | REJECTED | no rewrite rule |
| a33 | explain | PLAN_BUILT | — |
| a34 | profile | REVIEW_REQUIRED | — |
| a35 | db components | PLAN_BUILT | — |
| a36 | explicit Cypher version directive | REJECTED | PLAN_BUILT |
| a37 | collect with order | PLAN_BUILT | — |
| a38 | optional match with aggregation | PLAN_BUILT | — |
| a39 | fulltext index | PLAN_BUILT | — |
| a40 | unwind with merge relationship | PLAN_BUILT | — |
| a41 | call procedure in transaction batch | PLAN_BUILT | — |
| a42 | labels with colon in where | PLAN_BUILT | — |
| a43 | list comprehension | PLAN_BUILT | — |
| a44 | case expression | PLAN_BUILT | — |
| a45 | set labels dynamically | PLAN_BUILT | — |
