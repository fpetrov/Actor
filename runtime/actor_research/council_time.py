"""Decision times for the first public discussion. No text or cross-owner joins."""
from collections import Counter


SECONDS = 60
METRICS = (
    "clock_lines", "early_lines", "middle_lines", "final_lines", "late_speakers", "late_replies",
    "late_endorsements", "late_reactions", "late_caution", "late_other",
)


class Clock:
    """Check the authority even for observers who never say anything."""

    def __init__(self):
        self.seen = None

    def observe(self, view):
        if view.phase == "discussion" and view.watch.stamp.day == 1:
            if view.watch.phase_duration_seconds != SECONDS:
                raise ValueError("Expected the one-minute authority clock")
            self.seen = SECONDS


def duration(seconds):
    if type(seconds) is not int or seconds != SECONDS:
        raise ValueError("Unknown discussion duration")
    return seconds


def check_assignment(players, seconds):
    if seconds is not None:
        duration(seconds)
    for player in players:
        if seconds is None:
            if "council_clock" in player:
                raise ValueError("Unassigned discussion clock")
            continue
        if "council_clock" not in player or "verdict" not in player:
            raise ValueError("Missing discussion clock or verdict")
        observed = player["council_clock"]
        if player["verdict"]["ballot"] is None:
            if observed is not None:
                raise ValueError("Discussion without a verdict")
        elif type(observed) is not int or observed != seconds:
            raise ValueError("Missing or incorrect discussion duration")


def _integer(value):
    if type(value) is not int or value < 0:
        raise ValueError("Expected a nonnegative integer in the council log")
    return value


def _linked(s, events, me):
    number = _integer(s["reply"])
    if not number:
        return False
    event = events.get(number)
    if (event is None or _integer(event["revision"]) > s["revision"]
            or event["day"] != 1 or event["voice"] == "aside"):
        raise ValueError("Missing, future or private council reference")
    return event["source"] != me and event["voice"] == "council" and event["phase"] == "discussion"


def counts(players):
    check_assignment(players, SECONDS)
    result = Counter(dict.fromkeys(METRICS, 0))
    for player in players:
        events = {_integer(e["number"]): e for e in player["events"]}
        if len(events) != len(player["events"]) or 0 in events:
            raise ValueError("Ambiguous turn number")
        late = False
        previous, revision = -1, -1
        for s in player["speech"]:
            if s["day"] != 1:
                continue
            if s["phase"] != "discussion":
                if s["voice"] == "council" or "discussion_ms" in s or "duration_ms" in s:
                    raise ValueError("Council time recorded outside discussion")
                continue
            elapsed = _integer(s["discussion_ms"])
            duration = _integer(s["duration_ms"])
            current = _integer(s["revision"])
            if (player["council_clock"] is None or duration != 1000 * SECONDS
                    or not previous <= elapsed <= duration or current <= revision):
                raise ValueError("Inconsistent council time or observation order")
            previous, revision = elapsed, current
            if s["status"] != "succeeded":
                continue
            if s["voice"] != "council":
                raise ValueError("Invalid discussion channel")
            linked = _linked(s, events, player["ref"])
            result["clock_lines"] += 1
            if elapsed < 23_000:
                result["early_lines"] += 1
                continue
            late = True
            result["middle_lines" if elapsed < 48_000 else "final_lines"] += 1
            result["late_replies"] += int(linked)
            if s["choice"] == "accuse":
                result["late_endorsements"] += 1
            elif linked:
                result["late_reactions"] += 1
            elif s["choice"] in ("ready", "caution"):
                result["late_caution"] += 1
            else:
                result["late_other"] += 1
        result["late_speakers"] += int(late)
    return dict(result)
