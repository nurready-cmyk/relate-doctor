"""Небольшое приложение, написанное под Neo4j. Используется как пример входных данных для relate-doctor."""


def find_people(session, name):
    return session.run("MATCH (p:Person) WHERE p.name = $name RETURN p", name=name)


def people_with_email(session):
    # устаревший синтаксис Neo4j: exists(p.email)
    return session.run("MATCH (p:Person) WHERE exists(p.email) RETURN p.name AS name")


def popular_people(session):
    # size(pattern) удалён из современного Cypher
    return session.run("MATCH (p:Person) WHERE size((p)-[:KNOWS]->()) > 2 RETURN p.name AS name")


def friends_of_friends(session, person_id):
    return session.run(
        "MATCH (p:Person {id: $id})-[:KNOWS*2]-(f:Person) RETURN DISTINCT f.name AS name",
        id=person_id,
    )


def rank_people(session):
    # библиотека Graph Data Science отсутствует в Relate
    return session.run("CALL gds.pageRank.stream('people') YIELD nodeId, score RETURN nodeId, score")


def by_label(session, label):
    # запрос собирается динамически: инструмент не пытается угадать его содержимое
    return session.run(f"MATCH (n:{label}) RETURN count(n) AS c")


def export_report(cursor):
    # это SQL, а не Cypher: пропускается
    cursor.execute("SELECT id, name FROM people")
