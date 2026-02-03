def filter_tags(tags, query: str):
    """
    Filter OPC UA tags by browse_name.

    :param tags: list of dicts [{node_id, browse_name}]
    :param query: search string
    :return: filtered list
    """
    if not query:
        return tags

    q = query.lower()

    return [
        tag for tag in tags
        if q in tag["browse_name"].lower()
    ]
