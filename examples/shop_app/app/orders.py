"""Заказы и корзина."""


def place_order(tx, user_id, items):
    tx.run(
        "MATCH (u:User {id: $user_id}) "
        "CREATE (o:Order {id: randomUUID(), created: datetime(), status: 'NEW'})<-[:PLACED]-(u) "
        "WITH o UNWIND $items AS item "
        "MATCH (p:Product {sku: item.sku}) "
        "CREATE (o)-[:CONTAINS {qty: item.qty, price: p.price}]->(p)",
        user_id=user_id, items=items,
    )


def order_total(session, order_id):
    return session.run(
        "MATCH (:Order {id: $order_id})-[c:CONTAINS]->(:Product) RETURN sum(c.qty * c.price) AS total",
        order_id=order_id,
    ).single()


def user_orders(session, user_id):
    return session.run(
        "MATCH (:User {id: $user_id})-[:PLACED]->(o:Order) RETURN o ORDER BY o.created DESC",
        user_id=user_id,
    )


def cancel_order(tx, order_id):
    tx.run("MATCH (o:Order {id: $order_id, status: 'NEW'}) SET o.status = 'CANCELLED', o.cancelled = datetime()", order_id=order_id)


def delete_old_carts(tx):
    tx.run("MATCH (c:Cart) WHERE c.updated < datetime() - duration('P30D') DETACH DELETE c")


def orders_by_status(session, status):
    return session.run("MATCH (o:Order {status: $status}) RETURN count(o) AS n", status=status)


def monthly_revenue(session):
    return session.run(
        "MATCH (o:Order)-[c:CONTAINS]->(:Product) WHERE o.status = 'PAID' "
        "RETURN o.created.year AS year, o.created.month AS month, sum(c.qty * c.price) AS revenue "
        "ORDER BY year, month"
    )


def bulk_import_orders(session):
    return session.run(
        "LOAD CSV WITH HEADERS FROM 'file:///orders.csv' AS row "
        "MERGE (o:Order {id: row.id}) SET o.status = row.status"
    )


def stale_orders(session, days):
    # параметр подставляется в текст запроса через format
    q = "MATCH (o:Order) WHERE o.created < datetime() - duration({days: %d}) RETURN o" % days
    return session.run(q)


def reorder_candidates(session, user_id):
    return session.run(
        "MATCH (:User {id: $user_id})-[:PLACED]->(:Order)-[:CONTAINS]->(p:Product) "
        "RETURN p.sku AS sku, count(*) AS times ORDER BY times DESC LIMIT 5",
        user_id=user_id,
    )
