"""Служебные операции."""


def list_databases(session):
    return session.run("SHOW DATABASES")


def create_analytics_db(session):
    return session.run("CREATE DATABASE analytics IF NOT EXISTS")


def count_in_analytics(session):
    return session.run("USE analytics MATCH (e:Event) RETURN count(e) AS n")


def db_version(session):
    return session.run("CALL dbms.components() YIELD name, versions RETURN name, versions")


def schema_overview(session):
    return session.run("CALL db.schema.visualization()")


def labels(session):
    return session.run("CALL db.labels() YIELD label RETURN label ORDER BY label")


def batch_cleanup(session):
    return session.run(
        "CALL apoc.periodic.iterate('MATCH (n:Temp) RETURN n', 'DETACH DELETE n', {batchSize: 1000})"
    )


def explain_orders(session):
    return session.run("EXPLAIN MATCH (o:Order) WHERE o.status = 'NEW' RETURN o")


def export_for_billing(cursor):
    # это SQL, не Cypher
    cursor.execute("SELECT id, total FROM billing_orders WHERE paid = 1")


def delete_everything(session):
    return session.run("MATCH (n) DETACH DELETE n")
