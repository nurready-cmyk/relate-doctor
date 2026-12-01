// Отчёты для аналитиков
MATCH (u:User)-[:PLACED]->(o:Order) RETURN u.id AS user, count(o) AS orders ORDER BY orders DESC LIMIT 20;
MATCH (p:Product) RETURN p.sku, p.price ORDER BY p.price DESC LIMIT 10;
MATCH (c:Category)<-[:IN_CATEGORY]-(p:Product) RETURN c.name AS category, count(p) AS products;
MATCH (p:Product), (c:Category) WHERE p.title CONTAINS c.name RETURN p.sku, c.name;
MATCH (n) RETURN id(n) AS node_id, labels(n) AS labels LIMIT 100;
MATCH (p:Product {sku: $sku}) RETURN p;
MATCH (p:Product) RETURN count(p) AS products;
