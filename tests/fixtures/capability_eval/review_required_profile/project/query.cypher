PROFILE
MATCH (o:EvalOrder {id: $id})
OPTIONAL MATCH (o)-[:CONTAINS]->(i:EvalItem)
WITH o, collect(i) AS items
RETURN o, items;
