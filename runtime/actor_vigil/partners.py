"""Plan around witnessed commitments. No access to any other player's policy."""
from __future__ import annotations

from dataclasses import replace

from actor_autonomy import Check
from actor_autonomy.director import Agenda

from . import keeper
from .duties import approach, interact, objective, pocket
from .handbook import handbook
from .play import distance


BELL_WORK = frozenset(("convene", "assemble", "keep_promise"))


class Partners:
    def __init__(self, mode="partners"):
        self.mode = mode
        self.council = self.guard_day = 0
        self.guard_until = 0.

    def fields(self, v, book, x, y, now):
        """x is the ordinary field view and y the owner's latest social observations."""
        day = x["day"]
        if v.phase in ("ringing", "discussion", "voting", "verdict"):
            self.council = day
        if book is None or book.cursed or v.phase not in ("day", "night") or x["out"]:
            return {}
        # Assume only a short grace period for a *heard* promise. A secret
        # agreement in another part of the village has no effect here.
        volunteer = next((p for p in sorted(book.volunteers)
                          if p in book.others and book.volunteers[p] == "bell"
                          and book.trust(p) >= .52 and p not in book.direct), 0)
        deadline = handbook().bellStart + .02
        delegated = (volunteer if x["clock"] < deadline and book.assignment != "bell"
                     and self.council != day and v.phase == "day" else 0)
        # Use only the two halves of an exchange this owner actually heard.
        # Bystanders may prepare a kit, but do not all converge on the bell.
        sponsor = book.sponsors.get(delegated, 0)
        free = bool(delegated and .56 <= x["clock"] and x["works"] >= 2 and not x["need_field"]
                    and x["item.bandage"] and not x["patient"] and not x["danger"] and not x["wounded"]
                    and not x["bleeding"] and not y["heard_request"] and not y["heard_danger"])
        prepare = (self.mode in ("equipped", "standby") and free and not x["active"] and x["can.select"])
        cover = (self.mode == "standby" and free and sponsor == book.me
                 and x["active"] == "Bandage" and x["item.bandage"] >= 2 and v.work.HasField("belfry"))
        position = (cover and x["clock"] < handbook().bellStart
                    and distance(v.watch.position, v.work.belfry) > 64)
        # Do not start a second trip after reconvening at the square.
        done = self.council == day
        # Wait just long enough to see what happens when a volunteer reaches
        # a charged altar. A sight, a missing stone or an emergency ends it.
        at_post = (book.assignment == "watch" and v.phase == "day" and x["clock"] < .48
                   and 0 <= x["near.rune"] <= 50 and not book.direct and not x["patient"]
                   and not x["wounded"] and not x["danger"] and not y["heard_request"])
        if at_post and self.guard_day != day:
            self.guard_day, self.guard_until = day, now + 3.
        remaining = max(0., self.guard_until - now) if at_post else 0.

        # A street warning can change a route, but only personal evidence
        # or corroborated testimony identifies a person to avoid.
        suspect = book.suspect(.76)
        avoid = ""
        if (suspect and (suspect in book.direct or len(book.witnesses(suspect)) >= 2)
                and (v.phase == "night" or .42 <= x["clock"] < .54 or done)
                and not x["danger"] and not x["patient"] and not y["heard_request"]):
            contact = v.person(suspect)
            if contact is not None and not contact.wounded:
                avoid = keeper.refuge_from(v, contact.at)

        # The accepter follows the initiator. If both walk towards one
        # another they may oscillate without ever covering a new street.
        escort = y["escort"]
        if book.companion:
            escort = book.companion if book.assignment == "stay" and escort == book.companion else 0
        elif escort and book.me < escort:
            escort = 0

        return dict(partners=True, delegated=delegated, met_today=done, guard_s=remaining,
                    sponsor=sponsor, prepare_backup=prepare, position_backup=position, cover_bell=cover,
                    avoid_post=avoid, avoid_id=suspect if avoid else 0, escort=escort,
                    bell_backup=bool(volunteer and x["bell"] and not done and x["clock"] >= deadline))

    @staticmethod
    def plan(x, goals, agenda, convene):
        if x["met_today"] or x["delegated"]:
            goals = [g for g in goals if g.name not in BELL_WORK]
        if x["avoid_post"]:
            step = approach(x["avoid_post"], 36.)
            leave = objective("avoid", 1, step, priority=71, cooldown=9.)
            goals.append(keeper.scoped(leave, "person." + str(x["avoid_id"])))
        if x["guard_s"] and not any(g.priority > 32 for g in goals):
            return Agenda((), "guard", max(.2, x["guard_s"]))
        if x["delegated"] and convene and .56 <= x["clock"]:
            if x["prepare_backup"]:
                select = interact("select", item="Bandage", slot=pocket(x, "Bandage"))
                goals.append(objective("ready_backup", 1, select, priority=9, cooldown=18.))
            elif x["position_backup"]:
                walk = approach("belfry", 58., standby_after=x["receipt"])
                guard = objective("standby", 1, walk, priority=9, cooldown=180.,
                                  prerequisite=(Check(fact="cover_bell", value=True),
                                                Check(fact="receipt", value=x["receipt"])))
                goals.append(replace(guard, watch_prerequisite=True))
            # A volunteer can be mistaken, incapacitated or dishonest. Stay
            # interruptible until the backup window, even while working.
            return Agenda(tuple(goals), "delegate", 1.)
        return Agenda(tuple(goals), agenda.wait_reason, agenda.reconsider)
