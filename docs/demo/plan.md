# Relate Doctor — action plan

Plan built: 46 · rejected: 10 · review required: 3

## 1. Establish uniqueness of Order.id (hidden risk)

Rejected declaration: `examples/shop_app/cypher/schema.cypher`
Dependent queries: 4
Suggested fix (planner-verified): `CREATE CONSTRAINT order_id IF NOT EXISTS FOR (n:Order) REQUIRE n.id IS UNIQUE`

## 2. Some apoc.* procedures/functions not provided — 2 queries in 2 files

## 3. Some gds.* procedures/functions not provided — 2 queries in 1 file

## 4. Database administration command — 1 query in 1 file

## 5. Neo4j 4.x constraint syntax — 1 query in 1 file

## 6. Path length above the hop limit — 1 query in 1 file

## 7. USE of another database — 1 query in 1 file

## 8. exists(variable.property) — 1 query in 1 file

## 9. size() applied to a pattern — 1 query in 1 file
