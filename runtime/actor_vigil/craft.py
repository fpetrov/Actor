"""Six feedback controllers over the same cues displayed to a person at the workbench."""
from __future__ import annotations

from typing import Literal

from actor_runtime.skills import SkillError, SkillModel, SkillTimeout

from . import pb
from .actions import Action, perform
from .play import Destination, Player, View


class Craft(SkillModel):
    carpentry: Literal["standard", "alternate", "either"] = "either"


def key_for(trade: int, puzzle, notes: dict[int, int], mode: str) -> str | None:
    """A single key edge. All intermediate arrays are public, except an unheard bell pattern."""
    if trade == 1:
        n = len(puzzle.placed)
        if n and n < len(puzzle.shown):
            delta = puzzle.shown[n] - puzzle.placed[-1]
            if delta in (-3, -1, 1, 3):
                return {-3: "up", -1: "left", 1: "right", 3: "down"}[delta]
    if trade == 2 and len(puzzle.shown) == len(puzzle.placed) == 3 and 0 <= puzzle.choice < 3:
        gap = puzzle.shown[puzzle.choice] - puzzle.placed[puzzle.choice]
        return "press" if gap > 0 else "undo" if gap < 0 else "right"
    if trade == 4:
        if puzzle.listening:
            if 1 <= puzzle.playing_note <= 3 and 0 <= puzzle.note_index < 4:
                notes[puzzle.note_index] = puzzle.playing_note
            return None
        if puzzle.stage not in notes:
            # Replay only after an incomplete listen, never query a future note.
            notes.clear()
            return "press"
        return ("left", "down", "right")[notes[puzzle.stage] - 1]
    if trade == 5 and len(puzzle.shown) == len(puzzle.placed) == 4:
        if mode != "either" and puzzle.alternate != (mode == "alternate"):
            return "turn"
        if puzzle.shown == puzzle.placed:
            return "press"
        return "left" if puzzle.shown[0] == puzzle.placed[-1] else "right"
    raise SkillError("puzzle_incomplete", "Bench display is incomplete or inconsistent")


async def craft(player: Player, args: Craft) -> View:
    current = player.view()
    if not current.work.HasField("puzzle"):
        if current.work.workshop_cooldown > 0:
            raise SkillError("workshop_cooling", "Wait for a workshop to reopen")
        await player.walk(Destination(place="workshop", within=12))
        await player.until(lambda v: v.available(pb.ACTION_KIND_BEGIN), 1)
        await player.act(pb.ACTION_KIND_BEGIN)
        current = await player.until(lambda v: v.work.HasField("puzzle"), reason="bench_unconfirmed")
    player.opened = True
    balance = current.watch.coins
    notes = {}
    trade = current.watch.trade
    held = ""
    renewed = previous_target = previous_time = best = 0.0
    started = progress = player.ctx.now()
    edges = 0
    while current.work.HasField("puzzle"):
        now = player.ctx.now()
        if now - started > 32 or edges >= 48:
            raise SkillTimeout("workshop_deadline", "Bench exceeded its time or key budget")
        puzzle = current.work.puzzle
        if puzzle.help or trade != current.watch.trade:
            raise SkillError("puzzle_changed", "Workshop input is no longer active")
        if trade in (0, 3):
            if trade == 0:
                # Allow part of one network frame for releasing the key.
                want = "pour" if puzzle.gauge < puzzle.target - .047 else ""
                score = puzzle.stage + puzzle.gauge
            else:
                # Extrapolate only from successive visible target positions.
                slope = 0
                if previous_time and now > previous_time + .03:
                    slope = max(-.38, min(.38, (puzzle.target - previous_target) / (now - previous_time)))
                error = puzzle.target + .13 * slope - puzzle.gauge
                want = "right" if error > .042 else "left" if error < -.042 else ""
                previous_target, previous_time = puzzle.target, now
                score = puzzle.progress
            if score >= best + .025:
                progress, best = now, score
            if now - progress >= 7:
                raise SkillError("workshop_stalled", "No new progress on either gauge")
            if want != held or want and now - renewed > .24:
                fields = {"hold": want} if want else {"tool": "release"}
                try:
                    await player.act(pb.ACTION_KIND_TOOL, **fields)
                except SkillError as error:
                    # The mill advances continuously. Work may finish while
                    # the last key change is in transit. Never replay it.
                    if (trade != 3 or error.code != "dispatch_rejected"
                            or error.details.get("code") != "Unavailable" or balance >= 999):
                        raise
                    previous = current
                    try:
                        current = await player.until(lambda v: v.sequence > previous.sequence
                            and v.watch.stamp.revision > previous.watch.stamp.revision
                            and not v.work.HasField("puzzle"), seconds=.5)
                    except SkillTimeout:
                        raise error from None
                    # Require the same owner wage check as a normal completion.
                    break
                held, renewed = want, now
            cursor = current.sequence
            current = await player.until(lambda v: v.sequence > cursor, 1.2)
        else:
            key = key_for(trade, puzzle, notes, args.carpentry)
            if key is None:
                cursor = current.sequence
                current = await player.until(lambda v: v.sequence > cursor, 1.2)
                continue
            edges += 1
            current = await perform(player, Action(operation="tool", tool=key))
    player.opened = player.holding = False
    # A different idle door can become the nearest after the completion.
    # Read back the personal wage, independent of that door and other players.
    if current.watch.coins != min(999, balance + 2) or balance == 999:
        raise SkillError("craft_unconfirmed", "The puzzle closed without the expected wage")
    return current
