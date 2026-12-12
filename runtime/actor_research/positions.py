"""Recover answer positions from public masks after an agent has finished."""
from collections import Counter
from types import SimpleNamespace

from actor_vigil import counsel
from . import cognition, strategy


SEED = 3371
WIDTHS = range(2, 7)
COLUMNS = ("used", "first", "changed", "changed_first", "sent", "withheld", "failed", "first_silent",
           "first_default", "first_sent", *(f"width_{n}" for n in WIDTHS))


def options(key):
    case = strategy.question(key, SEED)
    return tuple(strategy.decode(case, x) for x in cognition.LETTERS[:len(case.options)])


def counts(player, *, first_only=False, cached=None):
    """The default is the game planner's first action. The question is shuffled."""
    totals = Counter(dict.fromkeys(COLUMNS, 0))
    for row in player["speech"]:
        labels = tuple(row["options"])
        if not labels:
            raise ValueError("Missing choice set")
        if row["source"] == "rules":
            if row["choice"] != labels[0]:
                raise ValueError("Unattributed social choice")
            continue
        key = counsel.key(player["summary"]["role"] != "villager", SimpleNamespace(topic=row["topic"], labels=labels))
        if (row["source"] != "policy" or key not in counsel.SITUATIONS
                or len(labels) not in WIDTHS or len(labels) != len(set(labels))
                or set(labels) != set(counsel.SITUATIONS[key].actions)
                or row["choice"] not in labels):
            raise ValueError("Unknown social decision mask")
        order = options(key)
        first = order[0] == row["choice"]
        changed = labels[0] != row["choice"]
        silent = row["choice"] == "silence"
        sent = row["status"] == "succeeded"
        if (not first and first_only or cached is not None and cached[key] != row["choice"]
                or silent != (row["status"] == "withheld")):
            raise ValueError("Wrong option or speech result")
        totals.update(used=1, first=int(first), changed=int(changed), changed_first=int(first and changed),
                      sent=int(sent), withheld=int(silent), failed=int(not sent and not silent),
                      first_silent=int(silent and first), first_default=int(order[0] == labels[0]),
                      first_sent=int(first and sent))
        totals[f"width_{len(order)}"] += 1
    accepted = player.get("inference", {}).get("accepted", 0)
    if type(accepted) is not int or totals["used"] != accepted or not 0 <= accepted <= 6:
        raise ValueError("Used advice does not match accepted advice")
    return totals
