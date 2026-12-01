"""Рекомендации и анализ графа."""


def also_bought(session, sku):
    return session.run(
        "MATCH (:Product {sku: $sku})<-[:BOUGHT]-(u:User)-[:BOUGHT]->(other:Product) "
        "RETURN other.sku AS sku, count(DISTINCT u) AS buyers ORDER BY buyers DESC LIMIT 10",
        sku=sku,
    )


def similar_users(session, user_id):
    return session.run(
        "MATCH (u:User {id: $user_id})-[:BOUGHT]->(p:Product)<-[:BOUGHT]-(v:User) "
        "WHERE u <> v RETURN v.id AS id, count(p) AS shared ORDER BY shared DESC LIMIT 10",
        user_id=user_id,
    )


def pagerank_products(session):
    # библиотека Graph Data Science
    return session.run("CALL gds.pageRank.stream('products') YIELD nodeId, score RETURN gds.util.asNode(nodeId).sku AS sku, score")


def node_similarity(session):
    return session.run("CALL gds.nodeSimilarity.stream('buyers') YIELD node1, node2, similarity RETURN node1, node2, similarity")


def connection_path(session, a, b):
    return session.run(
        "MATCH (x:User {id: $a}), (y:User {id: $b}), p = shortestPath((x)-[:FRIEND*..6]-(y)) RETURN p",
        a=a, b=b,
    )


def friends_of_friends(session, user_id):
    return session.run(
        "MATCH (:User {id: $user_id})-[:FRIEND*2]-(f:User) RETURN DISTINCT f.id AS id",
        user_id=user_id,
    )


def semantic_search(session, embedding):
    return session.run(
        "CALL db.index.vector.queryNodes('product_embedding', 5, $embedding) YIELD node, score RETURN node.sku AS sku, score",
        embedding=embedding,
    )


def label_all_buyers(session):
    return session.run("MATCH (u:User)-[:BOUGHT]->() WITH DISTINCT u CALL apoc.create.addLabels(u, ['Buyer']) YIELD node RETURN count(node)")


def clone_node(session, sku):
    return session.run("MATCH (p:Product {sku: $sku}) CALL apoc.refactor.cloneNodes([p]) YIELD output RETURN output", sku=sku)


def community_sizes(session):
    return session.run("MATCH (u:User) RETURN u.community AS community, count(*) AS size ORDER BY size DESC")
