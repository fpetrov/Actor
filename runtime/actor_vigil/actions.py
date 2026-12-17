"""Translate player intentions and verify observable effects, never arbitrary opcodes."""
from __future__ import annotations

from typing import Literal, Self

from actor_runtime.skills import SkillError, SkillModel
from pydantic import Field, model_validator

from . import VOICE, pb
from .handbook import LOCAL_LETTERS, MEETING_LETTERS, handbook
from .play import BEAST, Player, View
from .supplies import Bag
from . import travel

Operation = Literal["trade", "select", "swap", "drop", "pickup", "use", "rescue", "interact",
                    "transform", "torch", "fly", "salvage", "buy", "make", "job", "begin",
                    "tool", "close", "ring", "speak", "vote", "say", "ready_to_vote"]


def printable(text: str) -> bool:
    """Hearth's bitmap alphabet minus markup delimiters."""
    return bool(text.strip()) and all(
        " " <= c <= "~" and c not in "<>" or "А" <= c <= "я" or c in "ЁёІіЇїЄєҐґ·—–«»…°×‹›"
        for c in text
    )


class Action(SkillModel):
    operation: Operation
    slot: int | None = Field(None, ge=1, le=5)
    other_slot: int | None = Field(None, ge=1, le=5)
    item: str | None = Field(None, min_length=1, max_length=32)
    whole_stack: bool = False
    target: int | None = Field(None, ge=1)
    index: int | None = Field(None, ge=0, le=64)
    text: str | None = Field(None, min_length=1, max_length=MEETING_LETTERS)
    voice: Literal["talk", "whisper", "call", "aside"] | None = None
    tool: Literal["left", "right", "up", "down", "press", "turn", "undo"] | None = None

    @model_validator(mode="after")
    def relevant(self) -> Self:
        op = self.operation
        bag = op in ("select", "swap", "drop", "use")
        if bag != (self.slot is not None) or bag != (self.item is not None):
            raise ValueError("Only inventory actions require slot and expected item")
        if (op == "swap") != (self.other_slot is not None) or op == "swap" and self.slot == self.other_slot:
            raise ValueError("Swap requires a distinct destination slot")
        if self.whole_stack and op != "drop" or self.target is not None and op not in ("use", "say"):
            raise ValueError("Only drop takes whole_stack and only use or say takes target")
        if self.item is not None and self.item not in {i.id for i in handbook().items}:
            raise ValueError("Unknown item")
        sizes = {"fly": len(handbook().roosts), "buy": len(handbook().shop),
                 "make": len(handbook().recipes), "vote": 65}
        if (op in sizes) != (self.index is not None) or op in sizes and self.index >= sizes[op]:
            raise ValueError("Buy, make, fly and vote require a valid index")
        if (op in ("speak", "say")) != (self.text is not None) or (op == "tool") != (self.tool is not None):
            raise ValueError("Only speech takes text and only tool takes a workshop key")
        if (op == "say") != (self.voice is not None) or self.voice == "aside" and self.target is None:
            raise ValueError("Say requires a voice and aside requires a nearby target")
        if self.text is not None and (not printable(self.text) or op == "say" and len(self.text) > LOCAL_LETTERS):
            raise ValueError("Use a short, single line of plain speech")
        return self

    @property
    def kind(self):
        return pb.ActionKind.Value(f"ACTION_KIND_{self.operation.upper()}")

    def fields(self, view: View):
        args = self.model_dump(exclude={"operation"}, exclude_none=True, exclude_defaults=True)
        if self.operation == "say":
            if self.voice not in view.watch.earshot.available:
                raise SkillError("voice_unavailable", "Choose an available voice after the cooldown")
            if self.target is not None:
                person = view.person(self.target)
                if person is None or self.voice not in person.addressable:
                    raise SkillError("listener_missing", "No such listener in reach for this voice")
        if self.slot is not None:
            pocket = view.pocket(self.slot)
            if pocket is None or pocket.item != self.item:
                raise SkillError("pocket_changed", "The given pocket no longer contains the requested item")
            if self.operation == "use":
                if self.slot != view.watch.selected:
                    raise SkillError("not_selected", "Select this pocket before use")
                if self.target is not None:
                    person = view.person(self.target)
                    if person is None or not person.targetable:
                        raise SkillError("target_missing", "No such visible, targetable person")
                elif (next(i.focusRadius for i in handbook().items if i.id == self.item) > 0
                      and not (self.item == "Bandage" and view.watch.bleeding)):
                    raise SkillError("target_required", "This item needs a visible target")
        if self.operation == "job":
            order = view.work.order
            args.update(offer=order.offer, stage=order.stage, measuring=order.measuring)
        if self.operation == "fly" and self.index not in flight_indices(view):
            raise SkillError("flight_unavailable", "Choose a different open roost from an eligible location")
        if self.operation == "vote" and self.index not in ballot_indices(view):
            raise SkillError("seat_missing", "Choose another current seat or a white stone")
        if self.operation in ("buy", "make"):
            stock = handbook().shop if self.operation == "buy" else handbook().recipes
            offer = stock[self.index]
            if not affordable(view, offer):
                raise SkillError("missing_material", "Check coins, recipe ingredients and remaining pocket space")
        return args


class Utterance(SkillModel):
    """The speech-only lease cannot carry an inventory or movement operation."""
    voice: Literal["talk", "whisper", "call", "aside", "council"]
    text: str = Field(min_length=1, max_length=MEETING_LETTERS)
    target: int | None = Field(None, ge=1)

    @model_validator(mode="after")
    def valid(self) -> Self:
        self.action()
        return self

    def action(self):
        council = self.voice == "council"
        return Action(operation="speak" if council else "say", voice=None if council else self.voice,
                      text=self.text, target=self.target)

    async def deliver(self, player: Player):
        action, before = self.action(), player.view()
        if not before.available(action.kind):
            raise SkillError("action_unavailable", "No permission for this voice in the current phase")
        action.fields(before)
        await player.send(VOICE, pb.VoiceCommand(expected=before.watch.stamp, **self.model_dump(exclude_none=True)))
        return await player.until(lambda v: changed(action, before, v))


def affordable(view: View, offer, *, bag=None) -> bool:
    return view.watch.coins >= offer.coins and (bag or Bag.read(view.watch)).trade(offer) is not None


def flight_indices(view: View) -> tuple[int, ...]:
    if not view.available(pb.ACTION_KIND_FLY) or not travel.eligible(view) or view.watch.flight_cooldown > 0:
        return ()
    places = travel.pads(view)
    source = travel.launch_site(view, places)
    return () if source is None else tuple(sorted(i for i in places if i != source))


def ballot_indices(view: View) -> tuple[int, ...]:
    c = view.council
    if (not view.available(pb.ACTION_KIND_VOTE) or view.phase != "voting" or view.watch.out
            or c.voted or not c.self):
        return ()
    return (0, *sorted(s.number for s in c.seats if 1 <= s.number <= 64 and s.number != c.self))


def counter_open(view: View, operation: Literal["buy", "make"]) -> bool:
    kind = {"buy": pb.ACTION_KIND_BUY, "make": pb.ACTION_KIND_MAKE}[operation]
    return not view.watch.out and view.phase in ("day", "lobby") and view.available(kind)


def indexed_choices(view: View) -> dict[str, tuple[int, ...]]:
    """On-demand mask for the four operations taking an index, before personal spending limits.

    The shop or engineer can be visible with no valid choice. Each draft starts
    from this same bag. Crafting can free the last pocket before filling it.
    """
    choices = {"buy": (), "make": (), "fly": flight_indices(view), "vote": ballot_indices(view)}
    for name, stock in (("buy", handbook().shop), ("make", handbook().recipes)):
        if counter_open(view, name):
            bag = Bag.read(view.watch)
            choices[name] = tuple(i for i, offer in enumerate(stock) if affordable(view, offer, bag=bag))
    return choices


def _torch_states(view: View):
    return {(s.at.x, s.at.y): s.kind for s in view.nearby.sites if s.kind in ("torch", "fire")}


def changed(action: Action, before: View, after: View) -> bool:
    """The weakest claim warranted by each readback. Never infer a hidden player's role."""
    if after.sequence <= before.sequence or after.watch.stamp.revision <= before.watch.stamp.revision:
        return False
    old, now = before.watch, after.watch
    match action.operation:
        case "trade":
            return now.trade == (old.trade + 1) % len(handbook().trades)
        case "select":
            return now.selected == (0 if old.selected == action.slot else action.slot)
        case "swap":
            return (after.pocket(action.other_slot) != before.pocket(action.other_slot)
                    and after.pocket(action.slot) != before.pocket(action.slot))
        case "drop":
            count = before.pocket(action.slot).count if action.whole_stack else 1
            return after.total(action.item) == before.total(action.item) - count
        case "salvage" | "pickup":
            return sum(p.count for p in now.inventory) > sum(p.count for p in old.inventory)
        case "use" if action.item == "MirrorCharm":
            # Match the resolved target, not a banner (transient, localised)
            # or a previous reflection still present in the sliding window.
            previous = old.earshot.recent
            cursor = previous[-1].number if previous else 0
            hidden = action.target == BEAST
            return (old.stamp.round == now.stamp.round and old.earshot.self == now.earshot.self
                    and after.total(action.item) == before.total(action.item) - 1
                    and any(row.number > cursor and row.person == (0 if hidden else action.target)
                            and (row.kind == "sight_veiled" if hidden else
                                 row.kind in ("sight_marked", "sight_clear"))
                            for row in now.earshot.recent))
        case "use":
            # Spending an item is evidence of use, not a claim of a successful hit.
            consumed = "Bolt" if action.item == "Crossbow" else action.item
            return after.total(consumed) < before.total(consumed)
        case "rescue":
            if (old.out or now.out or old.stamp.round != now.stamp.round or old.stamp.day != now.stamp.day
                    or before.phase != after.phase or before.phase not in ("day", "night")
                    or after.total("Bandage") != before.total("Bandage") - 1):
                return False
            # HurtVillagerNear always chooses a bleeding owner first.
            # A neighbour recovering at the same moment is not evidence.
            if old.bleeding:
                return old.wounded and not now.bleeding and not now.wounded
            return any(p.wounded and (target := after.person(p.ref)) is not None and not target.wounded
                       for p in before.nearby.people)
        case "interact":
            return now.runes > old.runes or now.lunge_cooldown > old.lunge_cooldown
        case "transform":
            return now.transformed and not now.changing
        case "torch":
            states = _torch_states(after)
            return any(point in states and states[point] != kind for point, kind in _torch_states(before).items())
        case "fly":
            return travel.confirm_landing(before, after, action.index)
        case "buy" | "make":
            stock = handbook().shop if action.operation == "buy" else handbook().recipes
            offer = stock[action.index]
            return (old.coins - now.coins == offer.coins
                    and after.total(offer.item) == before.total(offer.item) + offer.quantity
                    and all(before.total(i.item) - after.total(i.item) == i.count for i in offer.ingredients))
        case "job":
            a, b = before.work.order, after.work.order
            return (b.completed_today > a.completed_today or a.offer == b.offer and (
                b.stage > a.stage or b.stage == a.stage and b.measuring and not a.measuring))
        case "begin":
            return after.work.HasField("puzzle")
        case "close":
            return not after.work.HasField("puzzle")
        case "tool":
            a, b = before.work.puzzle, after.work.puzzle
            return (not after.work.HasField("puzzle") or a.choice != b.choice or a.stage != b.stage
                    or a.placed != b.placed or a.alternate != b.alternate or a.listening != b.listening)
        case "ring":
            return (before.phase == "day" and after.called_by_self and old.stamp.round == now.stamp.round
                    and old.stamp.day == now.stamp.day)
        case "say" | "speak" if now.HasField("earshot"):
            previous = old.earshot.recent
            cursor = previous[-1].number if previous else 0
            return (old.stamp.round == now.stamp.round and old.earshot.self == now.earshot.self
                    and any(row.number > cursor and row.kind == (action.voice or "council")
                            and row.person == now.earshot.self and row.target == (action.target or 0)
                            and row.words == action.text.strip() for row in now.earshot.recent))
        case "speak":
            return any(s.number == after.council.self and s.words == action.text.strip() for s in after.council.seats)
        case "ready_to_vote":
            # The last confirmation can move the authority directly to voting.
            return (old.stamp.round == now.stamp.round and old.stamp.day == now.stamp.day
                    and (after.council.ready_to_vote or after.phase == "voting"))
        case "vote":
            return after.council.voted and after.council.own_choice == action.index
    return False


async def perform(player: Player, action: Action) -> View:
    before = await player.act(action.kind, **action.fields(player.view()))
    if action.operation == "begin":
        # An explicit begin intentionally hands the open bench to the next Skill.
        player.opened = False
    def received(view):
        if (action.operation == "ring" and view.sequence > before.sequence
                and view.watch.stamp.revision > before.watch.stamp.revision and view.phase != before.phase
                and not view.called_by_self):
            raise SkillError("unconfirmed_call", "Council started without a personal bell receipt")
        return changed(action, before, view)

    return await player.until(received,
        seconds=4 if action.operation in ("transform", "fly") else 2,
        allow_phase=(action.operation in ("ring", "vote", "ready_to_vote")
                     or action.operation == "use" and action.item == "AshSeal"))
