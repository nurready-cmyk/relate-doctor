def find_by_label(session, label):
    query = "MATCH (n:" + label + ") RETURN n"
    return session.run(query)
