"""Terra choices use the ordinary negotiated, sealed Vigil ballot."""
import asyncio

import pytest

from actor_runtime.episodes import EpisodeLimits, MatchEpisodeController
from actor_runtime.skills import SkillRegistry
from actor_vigil import pb
from actor_vigil.match import VigilMatchPolicy
from actor_vigil.play import View
from actor_vigil.social_brain import CompanyBrain
from actor_vigil.terra_ballot import Ballot, CouncilBallot
from vigil_cases import acknowledge, connection, observe


@pytest.fixture
async def guest(registry):
    session = await connection(registry)
    try:
        yield session
    finally:
        session.close()


@pytest.mark.parametrize(("selection", "expected", "source"), [
    (3, 3, "terra"), (0, 0, "terra"), (1, 0, "invalid"), (True, 0, "invalid"),
])
async def test_terra_vote_and_white_stone_run_through_the_match_controller(guest, selection, expected, source):
    requests = []

    async def request(payload):
        requests.append(payload)
        return Ballot(selection, "terra")

    policy = VigilMatchPolicy()
    voter = policy._ballot = CouncilBallot(request)
    controller = MatchEpisodeController(guest, SkillRegistry.discover(), CompanyBrain, policy,
                                        limits=EpisodeLimits(duration_seconds=8, restart_cooldown_seconds=.05))
    roster = [{"ref": i, "name": f"P{i}"} for i in (1, 2, 3)]
    seats = [dict(number=i, person_ref=i, name=f"P{i}") for i in (1, 2, 3)]
    counsel = dict(self=1, seats=seats)

    def earshot(*rows):
        return dict(self=1, channels=["council"], participants=roster, recent=rows)

    early = dict(number=2, day=1, kind="council", person=2, words="Я был у мельницы.")
    await observe(guest, "discussion", council=counsel, earshot=earshot(
        dict(number=1, day=1, kind="sight_rune", person=3), early), phase_seconds_left=70)
    pending = asyncio.create_task(controller.run())
    try:
        async with asyncio.timeout(5):
            while not voter.transcript:
                await asyncio.sleep(.01)
            late = dict(number=30, day=1, kind="council", person=3, words="Я никого не встретил.")
            await observe(guest, "voting", council=counsel, earshot=earshot(late), phase_seconds_left=18,
                          available=[pb.ACTION_KIND_VOTE])
            ballot = await acknowledge(guest)
            assert ballot.kind == pb.ACTION_KIND_VOTE and ballot.index == expected
            data, = requests
            assert data["allowed_seats"] == [0, 2, 3]
            assert data["own_seat"] == 1 and data["own_person"] == 1 and data["role"] == "villager"
            assert [line["words"] for line in data["public_discussion"]] == [early["words"], late["words"]]
            assert any(row["content"].get("kind") == "sight_rune" for row in data["personal_memory"])
            assert voter.result.source == source
            await observe(guest, "voting", council=dict(counsel, voted=True, own_choice=ballot.index),
                          earshot=earshot(late), phase_seconds_left=14)
            await observe(guest, "ended", result="village")
            assert (await pending).status == "completed"
            assert len(requests) == 1
            assert early["words"] not in str(controller.report())
    finally:
        await controller.cancel()
        await pending


def frame(*, phase="voting", day=1, candidate=3, remaining=18.):
    stamp = pb.Stamp(round=1, day=day, phase=phase, revision=1)
    return View(1, pb.WatchObservation(stamp=stamp, role="villager", phase_seconds_left=remaining,
                                      available=[pb.ACTION_KIND_VOTE]), pb.WorkObservation(), pb.NearbyObservation(),
                pb.CouncilObservation(stamp=stamp, self=1, seats=[
                    pb.Seat(number=1, person_ref=1), pb.Seat(number=2, person_ref=candidate)]))


@pytest.mark.parametrize(("next_phase", "next_day", "next_candidate", "expected"), [
    ("voting", 1, 4, Ballot(0, "stale_candidate")), ("verdict", 1, 3, None), ("voting", 2, 3, None),
])
async def test_ballot_is_rechecked_after_the_model_reply(next_phase, next_day, next_candidate, expected):
    requested, release = asyncio.Event(), asyncio.Event()

    async def request(_):
        requested.set()
        await release.wait()
        return Ballot(2, "terra")

    initial = frame()
    voter = CouncilBallot(request, clock=lambda: 10.)
    voter.observe("match", initial, 10.)
    future = asyncio.create_task(voter.choose("match", initial, ()))
    await requested.wait()
    voter.observe("match", frame(phase=next_phase, day=next_day, candidate=next_candidate), 10.)
    release.set()
    assert await future == expected


async def test_uses_white_stone_before_the_deadline_even_without_a_model_request():
    async def request(_):
        pytest.fail("Too little time for a model request")

    voter = CouncilBallot(request, clock=lambda: 10.)
    view = frame(remaining=.8)
    voter.observe("match", view, 10.)
    assert await voter.choose("match", view, ()) == Ballot(0, "timeout")
