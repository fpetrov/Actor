"""Exercise the local scorer without importing ML dependencies or any endpoint."""
import asyncio
from dataclasses import replace
from io import BytesIO

import pytest

from actor_autonomy.inference import Cue
from actor_research import qwen
from actor_research.providers import Reply
from actor_runtime.brains import BrainRegistry
from actor_runtime.errors import ActorError
from actor_vigil import local_advisor as local, local_worker as wire, social
from actor_vigil.counsel import SITUATIONS
from actor_vigil.dialogue import interpret
from test_vigil_social import scene, participant, speak, said


def cue(task="supplies"):
    return Cue(task, SITUATIONS[task].actions, dict.fromkeys(wire.FIELDS, True))


def test_transport_only_allows_named_situations_and_eight_flags(monkeypatch):
    for task in SITUATIONS:
        question = cue(task)
        assert wire.parse(wire.request(question)) == question
    for bad in (b"bad 11111111\n", b"supplies 1111101 \n", b"supplies 1110111\n", b"hidden",
                b"supplies 12345678\n", b"supplies 11111111\n\n", b"x"*1024+b"\n"):
        with pytest.raises(ValueError):
            wire.parse(bad)
    q = cue()
    for bad in (replace(q, options=q.options[::-1]), replace(q, facts={**q.facts, "work": "secret"}),
                replace(q, facts={**q.facts, "receipt": 123})):
        with pytest.raises(ValueError):
            wire.request(bad)
    monkeypatch.setenv("ACTOR_BRIDGE_TOKEN", "supersecret")
    monkeypatch.setenv("OPENAI_API_KEY", "supersecret")
    monkeypatch.setenv("PYTHONPATH", "supersecret")
    assert "supersecret" not in str(local.environment())
    assert local.environment()["HF_HUB_OFFLINE"] == "1"


def test_private_child_service_bounds_input_and_selection():
    class Model:
        device = "cpu"
        def answer(self, prompts, style):
            assert len(prompts) == 1 and style == "evidence"
            return Reply("completed", 0., {"q00": "A"}, {"input_tokens": 94, "total_tokens": 94}, 0)
    q = cue()
    output = BytesIO()
    wire.serve(Model(), BytesIO(wire.request(q) * 20), output)
    header, *results = output.getvalue().splitlines(keepends=True)
    assert header == b"v1 cpu\n" and len(results) == 6 and len(set(results)) == 1
    choice, tokens = wire.response(q, results[0])
    assert tokens == 94 and choice in q.options
    for bad in (b"", b"0 10", b"4 10\n", b"3 10 1\n", b"0 0\n", b"0 1025\n", b"1 secret\n", b"-1 24\n"):
        with pytest.raises(ValueError):
            wire.response(q, bad)


def test_directory_requires_exact_local_files_and_rejects_symlinks(tmp_path, monkeypatch):
    monkeypatch.setattr(qwen, "FILES", {"config.json": (3, "placeholder")})
    file = tmp_path / "config.json"
    for model in (None, "", tmp_path, file):
        with pytest.raises(ActorError, match="pinned"):
            local.folder(model)
    file.write_bytes(b"123")
    assert local.folder(tmp_path) == tmp_path
    root = tmp_path / "linked"
    root.mkdir()
    (root / "config.json").symlink_to(file)
    for model in (root, tmp_path):
        with pytest.raises(ActorError):
            local.folder(model)


class Child:
    def __init__(self):
        self.stdout = asyncio.StreamReader()
        self.stdin = self
        self.written = []
        self.returncode = None
        self.ready = asyncio.Event()
        self.closed = asyncio.Event()

    def write(self, line):
        self.written.append(line)
        self.ready.set()

    async def drain(self):
        return

    def close(self):
        self.closed.set()

    async def wait(self):
        await self.closed.wait()
        self.returncode = 0
        return 0


@pytest.fixture
async def child(monkeypatch):
    c = Child()
    async def launch(path):
        assert path == "only-on-this-machine"
        return c
    monkeypatch.setattr(local, "launch", launch)
    return c


async def ready(child, advisor):
    child.stdout.feed_data(b"v1 mps\n")
    advisor.prepare(4096)
    await asyncio.wait_for(advisor._boot, 1.)
    assert advisor.ready and advisor.device == "mps"


async def test_cold_start_uses_rules_without_reading_a_reply_and_no_work_under_budget(child):
    advisor = local.LocalAdvisor("only-on-this-machine")
    advisor.prepare(1023)
    assert advisor._boot is None
    advisor.prepare(1024)
    p = social.Perspective(select=advisor)
    initial = speak(p, scene(people=[participant(2)]))
    assert interpret(initial["text"], p.book.lexicon).intent == "invite_kit"
    assert not child.written and not advisor.ready
    await ready(child, advisor)
    advisor.prepare(1023)
    assert await advisor.ask(cue()) is None and not child.written
    await advisor.close()
    assert child.closed.is_set()


async def test_cancellation_drains_hidden_answer_and_does_not_substitute_another_listener(child):
    advisor = local.LocalAdvisor("only-on-this-machine")
    await ready(child, advisor)
    p = social.Perspective(select=advisor, clock=lambda: 20.)
    assert speak(p, scene(people=[participant(2)])) is None
    await asyncio.wait_for(child.ready.wait(), 1.)
    request = wire.parse(child.written[0])
    assert request.task == "supplies" and request.facts["field"]
    advisor.discard()
    await asyncio.sleep(0)
    assert await advisor.ask(cue()) is None and len(child.written) == 1
    child.stdout.feed_data(b"2 142\n")
    await advisor._pending
    # The same turn cannot open a second model call after suspension.
    args = speak(p, scene(said(3, "ask"), seq=2, people=[participant(2)]))
    assert interpret(args["text"], p.book.lexicon).intent == "invite_kit"
    await advisor.close()
    assert advisor.usage().abandoned == 1 and advisor.usage().computed == 1
    assert not advisor.usage().accepted and advisor.usage().total_tokens == 142
    assert child.closed.is_set()


async def test_accepted_advice_is_a_label_and_never_a_name_or_target(child):
    advisor = local.LocalAdvisor("only-on-this-machine")
    await ready(child, advisor)
    p = social.Perspective(select=advisor, clock=lambda: 20.)
    assert speak(p, scene(people=[participant(2)])) is None
    await asyncio.wait_for(child.ready.wait(), 1.)
    child.stdout.feed_data(b"2 142\n")
    await advisor._pending
    await asyncio.sleep(0)
    await asyncio.sleep(0)
    args = speak(p, scene(seq=2, people=[participant(2)]))
    assert args["target"] == 2 and interpret(args["text"], p.book.lexicon).intent == "invite_bell"
    assert advisor.usage().accepted == 1
    await advisor.close()


async def test_worker_calls_have_a_hard_cap_and_close_is_idempotent(child):
    advisor = local.LocalAdvisor("only-on-this-machine")
    await ready(child, advisor)
    child.stdout.feed_data(b"1 123\n"*7)
    for _ in range(6):
        assert await advisor.ask(cue()) == "invite_watch"
    assert await advisor.ask(cue()) is None
    assert advisor.usage().total_tokens == 738 and advisor.usage().requested == 6
    await advisor.close()
    await advisor.close()
    assert not advisor.ready


@pytest.mark.parametrize("reply", [b"wrong handshake\n", b"v1 cpu\n5 23\n", b"v1 cpu\n0 99999\n"])
async def test_invalid_replies_release_resources_and_do_not_restart(child, reply):
    advisor = local.LocalAdvisor("only-on-this-machine")
    child.stdout.feed_data(reply)
    advisor.prepare(1024)
    launch = advisor._boot
    await launch
    assert await advisor.ask(cue()) is None
    assert advisor.usage().failures == 1 and not advisor.usage().accepted and not advisor.ready
    advisor.prepare(1024)
    await advisor.close()
    assert child.closed.is_set() and advisor._boot is launch


async def test_early_stop_while_waiting_for_weights_does_not_leak_a_worker(child):
    advisor = local.LocalAdvisor("only-on-this-machine")
    advisor.prepare(1024)
    await asyncio.sleep(0)
    await asyncio.wait_for(advisor.close(), 1.)
    assert advisor._boot.done() and child.closed.is_set() and not advisor.ready


async def test_only_match_controller_may_keep_a_local_scorer_across_episodes(tmp_path, monkeypatch):
    from actor_vigil.match import VigilMatchPolicy
    monkeypatch.setattr(qwen, "FILES", {"config.json": (3, "placeholder")})
    (tmp_path / "config.json").write_bytes(b"abc")
    registry = BrainRegistry.discover()
    brain = registry.create("vigil-local", model=str(tmp_path))
    with pytest.raises(ActorError, match="match policy"):
        await brain.start(None, None)
    policy = VigilMatchPolicy()
    policy._scope = "first"
    lane = policy.reaction(brain)
    await brain.start(None, None)
    assert lane.advisor is brain.seat.select
    assert str(tmp_path) not in str(brain.report())
    await brain.close()
    other = registry.create("vigil-local", model=str(tmp_path))
    assert policy.reaction(other) is lane and other.seat.select is lane.advisor
    with pytest.raises(ActorError, match="one voice policy"):
        policy.reaction(registry.create("vigil-company"))
    await lane.advisor.close()


@pytest.mark.parametrize("interrupt", ["no_target", "out_of_range", "silenced", "changing"])
async def test_losing_a_conversation_for_one_observation_invalidates_even_a_ready_answer(child, interrupt):
    advisor = local.LocalAdvisor("only-on-this-machine")
    await ready(child, advisor)
    p = social.Perspective(select=advisor, clock=lambda: 20.)
    first = participant(2)
    assert speak(p, scene(people=[first])) is None
    await asyncio.wait_for(child.ready.wait(), 1.)
    child.stdout.feed_data(b"2 142\n")
    await advisor._pending
    await asyncio.sleep(0)
    await asyncio.sleep(0)
    assert advisor.speaker.gate.active
    unavailable = dict(no_target={}, out_of_range=dict(people=[participant(2, x=300, addressable=[])]),
                       silenced=dict(people=[first], voices=[]), changing=dict(people=[first], changing=True))
    assert speak(p, scene(seq=2, **unavailable[interrupt])) is None
    assert not advisor.speaker.gate.active
    proposal = speak(p, scene(seq=3, people=[first]))
    assert proposal["target"] == 2 and interpret(proposal["text"], p.book.lexicon).intent == "invite_kit"
    assert p.initiative.log[-1]["source"] == "rules"
    assert advisor.usage().accepted == 0 and advisor.usage().total_tokens == 142
    await advisor.close()


async def test_reserved_last_request_can_finish_but_rules_need_no_extra_observation(child):
    advisor = local.LocalAdvisor("only-on-this-machine")
    await ready(child, advisor)
    advisor.prepare(1024)
    p = social.Perspective(select=advisor, clock=lambda: 20.)
    assert speak(p, scene(people=[participant(2)])) is None
    await asyncio.wait_for(child.ready.wait(), 1.)
    child.stdout.feed_data(b"2 142\n")
    await advisor._pending
    await asyncio.sleep(0)
    await asyncio.sleep(0)
    assert advisor.remaining == 882
    result = speak(p, scene(seq=2, people=[participant(2)]))
    assert interpret(result["text"], p.book.lexicon).intent == "invite_bell"
    # A new invitation presents a different choice token. No model capacity
    # remains, so the first observation already yields the rule proposal.
    heard = said(3, "invite_watch", target=1)
    proposed = speak(p, scene(heard, seq=3, people=[participant(3)]), now=24.)
    assert proposed and proposed["target"] == 3
    assert p.initiative.log[-1]["source"] == "rules"
    assert advisor.speaker.gate.metrics["requested"] == advisor.usage().accepted == 1
    await advisor.close()


@pytest.mark.parametrize("late", [False, True])
async def test_installed_match_delivers_only_current_advice_but_meters_both_across_episodes(
        registry, child, monkeypatch, late):
    from actor_runtime.episodes import EpisodeLimits, MatchEpisodeController
    from actor_runtime.skills import SkillRegistry
    from actor_vigil import pb
    from actor_vigil.match import VigilMatchPolicy
    from vigil_cases import acknowledge, connection, observe
    from test_vigil_social_brain import book

    guest = await connection(registry)
    brains = BrainRegistry.discover()
    monkeypatch.setattr(local, "folder", lambda path: "only-on-this-machine")
    controller = MatchEpisodeController(guest, SkillRegistry.discover(),
        lambda: brains.create("vigil-local", model="only-on-this-machine"), VigilMatchPolicy(),
        limits=EpisodeLimits(duration_seconds=7, max_tokens=1024, restart_cooldown_seconds=.01))
    public = dict(clock=.57, works=2, coins=0, work={"belfry": {"x": 400, "y": 100}},
                  available=[pb.ACTION_KIND_SAY], earshot=book(available=("talk",)))
    child.stdout.feed_data(b"v1 cpu\n")
    await observe(guest, **public)
    pending = asyncio.create_task(controller.run())
    try:
        async with asyncio.timeout(5):
            step = await acknowledge(guest)
            assert isinstance(step, pb.NavigateCommand) and not step.stop
            advisor = controller._reactions.advisor
            await advisor._boot
            public["nearby"] = {"people": [dict(ref=2, addressable=["talk"], at=dict(x=105, y=100))]}
            await observe(guest, **public)
            await child.ready.wait()
            request, = child.written
            assert wire.parse(request).task == "ask" and b"only-on-this-machine" not in request
            if not late:
                child.stdout.feed_data(b"0 142\n")
                await advisor._pending
                await asyncio.sleep(0)
                await asyncio.sleep(0)
                await observe(guest, **public)
                voice = await acknowledge(guest)
                assert isinstance(voice, pb.VoiceCommand) and voice.target == 2
                assert controller.scheduler.working_skill_metadata()["skill_id"] == "vigil.navigate"
                echo = dict(kind=voice.voice, person=1, target=voice.target, number=1, day=1, words=voice.text)
                await observe(guest, **{**public, "earshot": book(echo, cooldown=2.3), "available": []})
                while not controller._reactions.completed:
                    assert not pending.done()
                    await asyncio.sleep(.01)
            await observe(guest, "voting", earshot=book(), council={"self": 1})
            while len(controller._providers) < 2:
                assert not pending.done()
                await asyncio.sleep(.01)
            assert controller._reactions.advisor is advisor
            assert "reactions" not in controller.report()
            if late:
                assert advisor.abandoned == 1
                child.stdout.feed_data(b"0 142\n")
            await observe(guest, "ended", result="village", works=2)
            result = await pending
            assert result.status == "completed" and result.episodes >= 2
            assert result.measured_tokens == 142
            report = controller.report()
            reaction = report["reactions"]
            assert reaction["during_work"] == reaction["completed"] == reaction["commands"] == int(not late)
            assert reaction["advice"]["accepted"] == int(not late)
            assert reaction["advice"]["computed"] == reaction["advice"]["requested"] == 1
            assert reaction["advice"]["input_tokens"] == result.measured_tokens
            assert reaction["advice"]["abandoned"] == int(late)
            assert child.closed.is_set() and len(child.written) == 1
            assert "only-on-this-machine" not in str(report) and request.decode().strip() not in str(report)
            if not late:
                assert voice.text not in str(report)
    finally:
        await controller.cancel()
        await pending
        guest.close()


async def test_worker_exiting_between_last_timeout_and_kill_is_still_reaped(monkeypatch):
    child = Child()
    signals = []
    child.terminate = lambda: signals.append("terminate")

    def exit_before_kill():
        signals.append("kill")
        raise ProcessLookupError()

    child.kill = exit_before_kill
    async def timeout(wait, seconds):
        wait.close()
        raise TimeoutError()

    monkeypatch.setattr(local.asyncio, "wait_for", timeout)
    await local.stop(child)
    assert signals == ["terminate", "kill"]
    assert child.returncode == 0
