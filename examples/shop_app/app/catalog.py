"""Каталог товаров интернет-магазина (приложение на Neo4j)."""


class Catalog:
    def __init__(self, driver):
        self.driver = driver

    def get_product(self, session, sku):
        return session.run("MATCH (p:Product {sku: $sku}) RETURN p", sku=sku).single()

    def list_by_category(self, session, category, limit):
        return session.run(
            "MATCH (p:Product)-[:IN_CATEGORY]->(c:Category {name: $category}) "
            "RETURN p.sku AS sku, p.title AS title, p.price AS price "
            "ORDER BY p.price LIMIT $limit",
            category=category, limit=limit,
        )

    def category_tree(self, session):
        return session.run("MATCH path = (c:Category)-[:CHILD_OF*1..5]->(root:Category) RETURN path")

    def products_with_discount(self, session):
        # устаревший способ проверить наличие свойства
        return session.run("MATCH (p:Product) WHERE exists(p.discount) RETURN p.sku, p.discount")

    def cheap_products(self, session, max_price):
        return session.run("MATCH (p:Product) WHERE p.price <= $max_price RETURN p ORDER BY p.price", max_price=max_price)

    def products_without_reviews(self, session):
        return session.run("MATCH (p:Product) WHERE NOT (p)<-[:REVIEWS]-() RETURN p.sku")

    def popular_products(self, session):
        # size() от шаблона пути
        return session.run("MATCH (p:Product) WHERE size((p)<-[:BOUGHT]-()) > 100 RETURN p.sku")

    def add_product(self, tx, sku, title, price):
        tx.run("MERGE (p:Product {sku: $sku}) ON CREATE SET p.created = datetime() SET p.title = $title, p.price = $price",
               sku=sku, title=title, price=price)

    def archive_product(self, tx, sku):
        tx.run("MATCH (p:Product {sku: $sku}) SET p:Archived REMOVE p:Active", sku=sku)

    def search(self, session, text):
        return session.run(
            "CALL db.index.fulltext.queryNodes('product_text', $text) YIELD node, score "
            "RETURN node.sku AS sku, score ORDER BY score DESC LIMIT 20",
            text=text,
        )

    def count_by_label(self, session, label):
        # динамический запрос: содержимое инструмент не угадывает
        return session.run(f"MATCH (n:{label}) RETURN count(n) AS c")

    def sorted_products(self, session, field):
        query = "MATCH (p:Product) RETURN p ORDER BY p." + field
        return session.run(query)

    def top_rated(self, session):
        return session.run(
            "MATCH (p:Product)<-[r:REVIEWS]-(:User) "
            "WITH p, avg(r.stars) AS rating, count(r) AS votes WHERE votes >= 5 "
            "RETURN p.sku AS sku, rating ORDER BY rating DESC LIMIT 10"
        )
