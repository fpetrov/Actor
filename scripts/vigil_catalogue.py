"""Project only the historical rule differences for offline measurement replays."""


def catalogue(book, version):
    if type(version) is not int or version not in (1, 2, 3) or version > book.version:
        raise ValueError("Unknown rule catalogue version")
    result = book.model_dump(mode="json")
    if version < 3:
        # Neither the travel cost nor the trade receipt uses the council
        # discussion length. Everything else must still match the archive.
        result["discussionSeconds"] = 23.
        # The archived schemas predate these fields. A non-default value
        # must still affect the digest so that it cannot pass as an old match.
        if book.watchWorkGoal == 2:
            result.pop("watchWorkGoal")
        if book.preparationScale == 1.:
            result.pop("preparationScale")
    if version == 1:
        result.pop("clock")
        result.pop("speech")
    result["version"] = version
    return result
