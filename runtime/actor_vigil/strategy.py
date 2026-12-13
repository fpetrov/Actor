"""Portable offline settings for one Vigil participant. No provider or game logs."""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
import re

from . import clarification, social_learning as learn, testimony
from .morning import FirstJob, Opening
from .social import CONDUCT, Perspective
from .social_memory import MEMORIES


SPEC = "vigil.strategy.v1"
OPENING_SPEC = "vigil.strategy.v2"
DIALOGUE_SPEC = "vigil.strategy.v3"
WITNESS_SPEC = "vigil.strategy.v4"
DISCUSSION_SPEC = "vigil.strategy.v5"
MODES = ("rules", "ensemble", *learn.Q_MODES)
MAX_BYTES = 65_536


def canonical(data):
    return json.dumps(data, sort_keys=True, ensure_ascii=False, allow_nan=False,
                      separators=(",", ":")).encode("utf8")


def fingerprint(data):
    return hashlib.sha256(canonical(data)).hexdigest()


def _unique(pairs):
    result = {}
    for k, v in pairs:
        if k in result:
            raise ValueError("Duplicate profile key")
        result[k] = v
    return result


def _model(data):
    model = learn.Returns.restore(data)
    rows = data["model"]["rows"]
    total = sum(n for _, _, n, _ in rows)
    covered = {(k, a) for (k, a), n in model.rooms.items() if n >= 2}
    if (not model.rooms or max(model.rooms.values()) > 48 or total > 48 * 8 * 64
            or model.model.skipped or model.model.updates != 10 * total
            or covered != {(k, a) for k, a, _, _ in rows}):
        raise ValueError("Incomplete fitted social policy")
    return model


def _validate(body):
    fields = {"spec", "mode", "memory", "conduct", "teachers", "values", "sources"}
    wanted = set()
    if type(body) is not dict or body.get("spec") not in (SPEC, OPENING_SPEC, DIALOGUE_SPEC, WITNESS_SPEC,
                                                          DISCUSSION_SPEC):
        raise ValueError("Unknown Vigil strategy settings")
    follow_up = body["spec"] == DISCUSSION_SPEC
    if follow_up:
        fields.add("follow_up")
        if body.get("follow_up") is not True:
            raise ValueError("Expected the council follow-up setting")
    supplement = body["spec"] == WITNESS_SPEC or follow_up and "witness" in body
    if supplement:
        if body.get("mode") != "rules" or body.get("memory") != "evidence":
            raise ValueError("Witness advice only supplements the evidence rule")
        fields.add("witness")
        wanted.add("witness")
        testimony.restore(body.get("witness"))
    if body["spec"] == DIALOGUE_SPEC or (supplement or follow_up) and "clarify" in body:
        fields.add("clarify")
        if body.get("clarify") not in clarification.MODES:
            raise ValueError("Unknown clarification mode")
    if (body["spec"] == OPENING_SPEC or
            body["spec"] in (DIALOGUE_SPEC, WITNESS_SPEC, DISCUSSION_SPEC) and "first_jobs" in body):
        fields.add("first_jobs")
        wanted.add("opening")
        if type(body.get("first_jobs")) is not list:
            raise ValueError("Expected a list of opening choices")
        Opening(tuple(body["first_jobs"]))
    if (set(body) != fields or body["mode"] not in MODES or body["memory"] not in MEMORIES
            or body["conduct"] not in CONDUCT):
        raise ValueError("Unknown Vigil strategy settings")
    mode, teachers, values = body["mode"], body["teachers"], body["values"]
    if type(teachers) is not dict or len(teachers) > 12 or type(body["sources"]) is not dict:
        raise ValueError("Invalid teacher or source list")
    if mode in ("ensemble", "hybrid"):
        wanted.add("language")
        if not teachers or any(type(labels) is not dict for labels in teachers.values()):
            raise ValueError("A complete discrete teacher is required")
        learn.teach(teachers)
    elif teachers:
        raise ValueError("Unexpected language inputs")
    if mode in learn.Q_MODES:
        wanted.add("experience")
        _model(values)
    elif values is not None:
        raise ValueError("Unexpected Q table")
    if (set(body["sources"]) != wanted or any(type(h) is not str or not re.fullmatch("[a-f0-9]{64}", h)
                                               for h in body["sources"].values())):
        raise ValueError("Missing or invalid source hashes")


@dataclass(frozen=True, slots=True)
class Profile:
    """Immutable wire image. Every owner gets a new selector and a new memory."""
    sha256: str
    _settings: bytes

    def __post_init__(self):
        if type(self._settings) is not bytes or not 0 < len(self._settings) <= MAX_BYTES:
            raise ValueError("Invalid strategy size")
        body = json.loads(self._settings.decode("utf8"), object_pairs_hook=_unique)
        if self.sha256 != fingerprint(body):
            raise ValueError("Vigil strategy checksum mismatch")
        _validate(body)

    def witness_selector(self, *, apply=True):
        data = json.loads(self._settings)
        if "witness" not in data:
            raise ValueError("No testimony table in this profile")
        return testimony.Selector(testimony.restore(data["witness"]), apply=apply)

    def open(self, sightings=()):
        data = json.loads(self._settings)
        model = _model(data["values"]) if data["values"] is not None else None
        choice, sources = (None, {}) if data["mode"] == "rules" else learn.policy(
            data["mode"], teachers=data["teachers"], model=model)
        if "witness" in data:
            choice = self.witness_selector()
            sources = choice.sources
        view = Perspective(memory=data["memory"], select=choice, conduct=data["conduct"], sightings=sightings,
                           clarify=data.get("clarify", "passing"), follow_up=data.get("follow_up", False))
        if "first_jobs" in data:
            view.first_job = FirstJob(Opening(tuple(data["first_jobs"])))
        view.strategy_sources = sources
        return view

    def encode(self):
        return canonical({"sha256": self.sha256, "settings": json.loads(self._settings)}) + b"\n"


def build(*, mode, memory="evidence", conduct="standard", teachers=None, values=None, sources=None,
          first_jobs=None, clarify=None, witness=None, follow_up=False):
    if type(follow_up) is not bool:
        raise ValueError("Expected a boolean council follow-up setting")
    body = dict(spec=SPEC, mode=mode, memory=memory, conduct=conduct,
                teachers={} if teachers is None else teachers, values=values,
                sources={} if sources is None else sources)
    if first_jobs is not None:
        body.update(spec=OPENING_SPEC, first_jobs=first_jobs)
    if clarify is not None:
        body.update(spec=DIALOGUE_SPEC, clarify=clarify)
    if witness is not None:
        body.update(spec=WITNESS_SPEC, witness=witness)
    if follow_up:
        body.update(spec=DISCUSSION_SPEC, follow_up=True)
    data = Profile(fingerprint(body), canonical(body))
    if len(data.encode()) > MAX_BYTES:
        raise ValueError("Oversized Vigil strategy")
    return data


def decode(raw):
    """Load the same bounded profile from an archived, in-memory byte string."""
    try:
        if type(raw) is not bytes or len(raw) > MAX_BYTES:
            raise ValueError
        wire = json.loads(raw.decode("utf8"), object_pairs_hook=_unique)
        if type(wire) is not dict or set(wire) != {"sha256", "settings"}:
            raise ValueError
        return Profile(wire["sha256"], canonical(wire["settings"]))
    except (RecursionError, ValueError, TypeError, KeyError, AttributeError, OverflowError):
        raise ValueError("Expected a valid local Vigil strategy file") from None


def load(path):
    """Load a bounded, human-selected local file. No imports, URI support or dynamic code."""
    try:
        file = Path(path)
        if not file.is_file():
            raise ValueError
        with file.open("rb") as source:
            return decode(source.read(MAX_BYTES + 1))
    except (OSError, ValueError, TypeError, OverflowError):
        raise ValueError("Expected a valid local Vigil strategy file") from None


def varied(agents: int, *, follow_up=True) -> tuple[Profile, ...]:
    """A local demonstration. Assign before a watch, independently of hidden roles."""
    if type(agents) is not int or not 1 <= agents <= 8:
        raise ValueError("Choose one to eight controlled seats")
    # The first pair can exchange supplies. They weigh testimony differently.
    seats = (("sharing", "evidence"), ("sharing", "recent"), ("frugal", "evidence"),
             ("combined", "evidence"), ("pledges", "direct"), ("audience", "mixture"),
             ("standby", "recent"), ("attentive", "evidence"))
    return tuple(build(mode="rules", conduct=c, memory=m, follow_up=follow_up) for c, m in seats[:agents])
