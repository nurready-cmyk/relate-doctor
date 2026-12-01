// Схема приложения (синтаксис Neo4j 4.x)
CREATE CONSTRAINT ON (p:Person) ASSERT p.id IS UNIQUE;
CREATE INDEX person_name IF NOT EXISTS FOR (p:Person) ON (p.name);

// Служебные запросы
CREATE DATABASE analytics;
MATCH (a:Person), (b:Company) RETURN a.name, b.name LIMIT 10;
MATCH (n) RETURN id(n) AS internal_id LIMIT 5;
