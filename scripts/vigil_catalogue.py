"""Project only the historical rule differences for offline measurement replays."""


def catalogue(book, version):
    if type(version) is not int or version not in (1, 2, 3) or version > book.version:
        raise ValueError("Unknown rule catalogue version")
    result = book.model_dump(mode="json")
    if version < 3:
        # Neither the travel cost nor the trade receipt uses the council
        # discussion length. Everything else must still match the archive.
        result["discussionSeconds"] = 23.
    if version == 1:
        result.pop("clock")
        result.pop("speech")
    result["version"] = version
    return result
