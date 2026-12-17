"""Regression checks for the hosted design, without a remote model account."""
import asyncio
from types import SimpleNamespace

import pytest

from actor_vigil import pb
from actor_vigil.council_model import LlamaCouncilModel
from actor_vigil.match import VigilMatchPolicy
from actor_vigil.play import View
from actor_vigil.terra_planning import TerraPlanner
from vigil_cases import connection, observe


class Model:
    def __init__(self, answers):
        self.answers = iter(answers)
        self.payloads = []
        self.closed = False

    async def choose(self, payload):
        self.payloads.append(payload)
        return next(self.answers)

    async def close(self):
        self.closed = True


def view(sequence, phase="day", *, kind=None):
    stamp = pb.Stamp(round=1, day=1, phase=phase, revision=sequence)
    watch = pb.WatchObservation(stamp=stamp, role="villager", position=pb.Point(x=100, y=100))
    if kind:
        watch.earshot.recent.add(number=1, day=1, person=2, kind=kind)
    return View(sequence, watch, pb.WorkObservation(stamp=stamp), pb.NearbyObservation(stamp=stamp),
                pb.CouncilObservation(stamp=stamp))


def goal(name, priority=10):
    return SimpleNamespace(name=name, priority=priority, utility=1,
                           recipe=SimpleNamespace(steps=()))


async def test_model_plan_is_consumed_until_direct_sighting_changes_it():
    model = Model([["work", "craft", "ring"], ["ring"]])
    planner = TerraPlanner(model)
    options = [goal(name) for name in ("work", "craft", "ring")]
    context = SimpleNamespace(working_knowledge=[])

    def choose(frame):
        return planner.choose(frame, options, options[0], context)

    assert choose(view(1)) is None
    await asyncio.sleep(0)
    assert choose(view(2)).name == "work"
    planner.completed("work", {"status": "succeeded"}, True)
    assert choose(view(3, kind="talk")).name == "craft"
    assert len(model.payloads) == 1
    assert choose(view(4, kind="sight_rune")) is None
    await asyncio.sleep(0)
    assert choose(view(5, kind="sight_rune")).name == "ring"
    assert model.payloads[-1]["reason"] == "witness"
    assert [item["type"] for item in model.payloads[-1]["personal_sightings"]] == ["sight_rune"]
    assert model.payloads[-1]["last_result"]["goal"] == "work"
    assert len(model.payloads) == 2
    await planner.close()
    assert model.closed


async def test_model_plan_waits_for_current_phase_and_never_delays_rescue():
    planner = TerraPlanner(Model([["work"], ["craft"]]))
    work, craft, rescue = goal("work"), goal("craft"), goal("rescue", priority=97)
    context = SimpleNamespace(working_knowledge=[])
    assert planner.choose(view(1), [work, craft], work, context) is None
    await asyncio.sleep(0)
    planner.observe(view(2, "discussion"))
    assert planner.choose(view(3, "night"), [work, rescue], rescue, context) is rescue
    assert planner.choose(view(3, "night"), [work, craft], work, context) is None
    await asyncio.sleep(0)
    assert planner.choose(view(4, "night"), [work, craft], work, context) is craft
    await planner.close()


async def test_numeric_provider_failure_falls_back_to_local_plan():
    class Rejected(Exception):
        code = -32603

    class Broken(Model):
        async def choose(self, payload):
            raise Rejected()

    planner = TerraPlanner(Broken([]))
    work = goal("work")
    context = SimpleNamespace(working_knowledge=[])
    assert planner.choose(view(1), [work], work, context) is None
    await asyncio.sleep(0)
    assert planner.choose(view(2), [work], work, context) is work
    assert planner.counts["provider_-32603"] == 1
    await planner.close()


async def test_ready_plan_interrupts_only_the_provisional_walk():
    done = asyncio.Event()
    now = 0.

    class Delayed(Model):
        async def choose(self, payload):
            await done.wait()
            return ["craft"]

    planner = TerraPlanner(Delayed([]), clock=lambda: now)
    route, craft = goal("work"), goal("craft")
    route.recipe.steps = (SimpleNamespace(action=SimpleNamespace(
        name="vigil.navigate", arguments={"place": "workshop"})),)
    context = SimpleNamespace(working_knowledge=[])
    options = [route, craft]
    assert planner.choose(view(1), options, route, context) is None
    now = 4.
    provisional = planner.choose(view(2), options, route, context)
    assert provisional.skill_id == "vigil.navigate"
    key = planner.execution_key()
    done.set()
    await asyncio.sleep(0)
    assert planner.execution_key() != key
    key = planner.execution_key()
    assert planner.choose(view(3), options, route, context) is craft
    assert planner.execution_key() == key
    await planner.close()


async def test_runtime_revokes_current_episode_on_direct_rune_sighting(registry):
    session = await connection(registry)
    policy = VigilMatchPolicy(planner=TerraPlanner(Model([])))
    try:
        await observe(session, "day")
        start = policy.evaluate(session)
        await observe(session, "day", earshot={"self": 1, "participants": [
            {"ref": 1, "name": "Ян"}, {"ref": 2, "name": "Марта"}],
            "channels": ["council"], "recent": [
                {"number": 1, "day": 1, "person": 2, "kind": "sight_rune"}]})
        new = policy.evaluate(session)
        assert new.state == start.state == "active"
        assert new.scope_id == start.scope_id
        assert new.episode_key != start.episode_key
        assert policy.evaluate(session).episode_key == new.episode_key
    finally:
        await policy.close()
        session.close()


async def test_qwen_requires_loopback_and_uses_bounded_non_thinking_request(monkeypatch):
    with pytest.raises(ValueError):
        LlamaCouncilModel("http://example.com:8791")
    model = LlamaCouncilModel("http://127.0.0.1:8791")

    def request(method, path, body, timeout):
        assert method == "POST" and path == "/v1/chat/completions" and 0 < timeout <= 5
        import json
        payload = json.loads(body)
        assert payload["chat_template_kwargs"] == {"enable_thinking": False}
        assert payload["stream"] is False and payload["max_tokens"] == 40
        assert "мельницы" in payload["messages"][1]["content"]
        return {"choices": [{"message": {"content": "Был у мельницы."}}]}

    monkeypatch.setattr(model, "_request", request)
    context = {"имя": "Ян", "роль": "мирный житель", "личная память": ["Был у мельницы."],
               "публичный разговор": [], "задача": "Ответь на вопрос."}
    assert await model.ask(context, asyncio.get_running_loop().time() + 5.) == "Был у мельницы."


async def test_gemma_uses_a_short_prompt_with_the_question_and_confirmed_facts(monkeypatch):
    import json

    model = LlamaCouncilModel("http://127.0.0.1:8793", "vigil-gemma")

    def request(method, path, body, timeout):
        payload = json.loads(body)
        assert payload["model"] == "vigil-gemma" and payload["max_tokens"] == 30
        prompt, = payload["messages"]
        assert prompt["role"] == "user"
        assert "Марта: Ты меня лечил?" in prompt["content"]
        assert "Лечил Марту у мельницы." in prompt["content"]
        assert "Устаревшая реплика" not in prompt["content"]
        return {"choices": [{"message": {"content": "Да, перевязал тебя у мельницы."}}]}

    monkeypatch.setattr(model, "_request", request)
    context = {
        "имя": "Ян", "роль": "мирный житель", "задача": "Подтверди наблюдение.",
        "личная память": ["Лечил Марту у мельницы."],
        "публичный разговор": [["Марта", "Устаревшая реплика"]],
        "вопрос": ["Марта", "Ты меня лечил?"],
    }
    assert await model.ask(context, asyncio.get_running_loop().time() + 5.) == "Да, перевязал тебя у мельницы."
