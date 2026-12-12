"""After-watch availability of spare bandages. No inter-seat information at decision time."""
from __future__ import annotations

from collections import Counter, defaultdict
import math

from actor_vigil import pb, sharing
from actor_vigil.play import distance


COUNT = ("spare_calls", "lay_replies", "stock_pairs", "talk_pairs", "close_pairs",
         "give_attempts", "take_attempts", "successful_drops", "successful_collections",
         "matched_exchanges", "exchange_wait_s", "subsequent_help",
         "exchange_addressed", "exchange_overheard", "marked_overheard", "exchange_private")


class Diary:
    """One owner only. Keep no positions, conversations, times of day or inventory lists."""

    def __init__(self):
        self.rows = []
        self.last = -1

    def __call__(self, frame, v):
        x = frame.facts
        revision = x["revision"]
        if revision <= self.last:
            return
        self.last = revision
        if (frame.status != "playing" or x["role"] != "villager" or not sharing.safe(v)
                or x["heard_request"] or x["heard_danger"]
                or v.phase == "day" and .56 <= x["clock"] < .755):
            return
        need = x["item.bandage"] == 0 and len(v.watch.inventory) < 5 and (
            v.phase == "night" or x["coins"] < 3 and x["clock"] >= .36)
        supply = x["item.bandage"] >= 2 and v.available(pb.ACTION_KIND_DROP)
        if not need and not supply:
            return
        contacts = []
        for p in v.nearby.people:
            if p.flying or "talk" not in p.addressable:
                continue
            nearby = distance(p.at, v.watch.position) <= sharing.CONTACT and not sharing.piles(v, p)
            contacts.append(p.ref if nearby else -p.ref)
        self.rows.append((revision, x["day"], "need" if need else "supply", contacts))


def contacts(players):
    """No interpolation across revisions. Require each member to see the other in range."""
    pairs, talk, close = set(), set(), set()
    snapshots = defaultdict(dict)
    members = {p["ref"] for p in players}
    for p in players:
        me, last = p["ref"], 0
        for revision, day, condition, peers in p["stock"]:
            if (type(revision) is not int or revision <= last or type(day) is not int or day < 1
                    or condition not in ("need", "supply") or p["summary"]["role"] != "villager"
                    or any(type(i) is not int or abs(i) not in members - {me} for i in peers)
                    or len({abs(i) for i in peers}) != len(peers)):
                raise ValueError("Malformed owner stock sample")
            last = revision
            snapshots[revision, day][me] = (condition, set(peers))
    for (_, day), row in snapshots.items():
        for a, (kind, available) in row.items():
            if kind != "need":
                continue
            for b, (other, back) in row.items():
                if other == "supply":
                    link = day, b, a
                    pairs.add(link)
                    if (b in available or -b in available) and (a in back or -a in back):
                        talk.add(link)
                        if b in available and a in back:
                            close.add(link)
    return dict(stock_pairs=len(pairs), talk_pairs=len(talk), close_pairs=len(close))


def witnessed(p, event, pair):
    """Only connect messages in this participant's own copy of the dialogue."""
    donor, recipient = pair
    direct = ("aside", "whisper", "talk")
    rows = [r for r in p["events"] if r["day"] == event["day"] and r["number"] <= event["promise"]
            and {r["source"], r["target"]} == {donor, recipient}]
    if len(rows) < 2:
        return False
    ask, lay = rows[-2:]
    return (ask["intent"] == "spare" and lay["intent"] == "lay" and ask["source"] == recipient
            and lay["source"] == donor and ask["number"] < lay["number"] == event["promise"]
            and ask["voice"] in direct and lay["voice"] in direct
            and direct.index(lay["voice"]) <= direct.index(ask["voice"])
            and ask["revision"] <= lay["revision"] <= event["revision"] < event["final_revision"])


def counts(players):
    if not all("stock" in p for p in players):
        raise ValueError("Incomplete contact observations")
    out = Counter(dict.fromkeys(COUNT, 0))
    out.update(contacts(players))
    members = {p["ref"] for p in players}
    drops, receipts, helped = {}, {}, set()
    for p in players:
        me = p["ref"]
        waiting = p["summary"]["waits"].get("exchange", 0.)
        if not math.isfinite(waiting) or not 0 <= waiting <= p["summary"]["seconds"]:
            raise ValueError("Invalid handoff delay")
        out["exchange_wait_s"] += waiting
        for e in p["events"]:
            if e["source"] == me or e["intent"] not in ("spare", "lay"):
                continue
            # Count the listener's actual receipt, including a line whose
            # sender never received an acknowledgement before interruption.
            if (e["source"] not in members or e["target"] not in members - {e["source"]}
                    or e["voice"] not in ("aside", "talk", "whisper")):
                raise ValueError("Invalid addressed exchange")
            if e["target"] == me:
                out["exchange_addressed"] += 1
                out["exchange_private"] += e["voice"] == "aside"
            elif e["voice"] == "aside":
                raise ValueError("Third party received a private exchange")
            else:
                out["exchange_overheard"] += 1
                out["marked_overheard"] += p["summary"]["role"] != "villager"
        for utterance in p["speech"]:
            if utterance["status"] == "succeeded":
                out["spare_calls"] += utterance["choice"] == "spare"
                out["lay_replies"] += utterance["choice"] == "lay"
        for index, action in enumerate(p["actions"]):
            if action["goal"] not in ("share_give", "share_take"):
                continue
            give = action["goal"] == "share_give"
            stock, change, peer = action["stock_before"], action["stock_delta"], action["exchange_peer"]
            if (p["summary"]["role"] != "villager" or peer not in members - {me}
                    or type(stock) is not int or type(change) is not int
                    or (stock < 2 if give else stock != 0)):
                raise ValueError("Unexpected owner or stock for exchange")
            out["give_attempts" if give else "take_attempts"] += 1
            if not action["ok"]:
                continue
            pair = (me, peer) if give else (peer, me)
            key = action["day"], *pair
            completed = drops if give else receipts
            if change != (-1 if give else 1) or key in completed or not witnessed(p, action, pair):
                raise ValueError("Unconfirmed or duplicate handoff")
            completed[key] = action["revision"]
            if not give and any(x["goal"] == "rescue" and x["ok"] and x["day"] == action["day"]
                                for x in p["actions"][index+1:]):
                helped.add(key)
    joined = drops.keys() & receipts.keys()
    if any(drops[k] >= receipts[k] for k in joined):
        raise ValueError("Matched pickup cannot precede the drop")
    out.update(successful_drops=len(drops), successful_collections=len(receipts),
               matched_exchanges=len(joined), subsequent_help=len(joined & helped))
    return out
