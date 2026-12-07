// A small project that passes the gate.
CREATE CONSTRAINT order_id IF NOT EXISTS FOR (o:Order) REQUIRE o.id IS UNIQUE;
MATCH (o:Order {id: $id}) RETURN o;
