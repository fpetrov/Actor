"""Offline token accounting with optional, explicitly supplied per-million rates."""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from decimal import Decimal, localcontext
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from . import artifacts, qwen, smol


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)


Count = Annotated[int, Field(ge=0, le=10**15)]
Money = Annotated[str, Field(pattern=r"^(?:0|[1-9][0-9]{0,8})(?:\.[0-9]{1,9})?$")]
Model = Annotated[str, Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9._/-]{0,126}$")]


class Tokens(Strict):
    input_tokens: Count
    cached_input_tokens: Count
    output_tokens: Count
    total_tokens: Count

    @model_validator(mode="after")
    def consistent(self):
        if (self.cached_input_tokens > self.input_tokens
                or self.total_tokens != self.input_tokens + self.output_tokens):
            raise ValueError("Cache is a subset of input and total must equal input plus output")
        return self


class Rates(Strict):
    input: Money
    cached: Money
    output: Money

    def amount(self, units: Tokens):
        with localcontext() as ctx:
            ctx.prec = 50
            return (Decimal(self.input) * (units.input_tokens - units.cached_input_tokens)
                    + Decimal(self.cached) * units.cached_input_tokens
                    + Decimal(self.output) * units.output_tokens) / Decimal(1_000_000)


class Prices(Strict):
    spec: Literal["actor.prices.v1"]
    currency: str = Field(pattern="^[A-Z]{3}$")
    per_million: dict[Model, Rates] = Field(min_length=1, max_length=128)


class Meter(Strict):
    model: Model
    local: bool
    calls: Count
    missing: Count = 0
    tokens: Tokens

    @model_validator(mode="after")
    def consistent(self):
        if self.missing > self.calls or self.calls - self.missing > self.tokens.total_tokens:
            raise ValueError("Every metered request requires a positive usage count")
        if self.calls == self.missing and self.tokens.total_tokens:
            raise ValueError("No tokens without metered requests")
        return self


EMPTY = Tokens(input_tokens=0, cached_input_tokens=0, output_tokens=0, total_tokens=0)
NOT_CALLED = {"disabled", "skipped", "unlisted", "effort_unavailable"}


def batch(model, local, status, usage):
    """Even a failed invocation may have consumed tokens."""
    if status not in NOT_CALLED | {"completed", "failed"}:
        raise ValueError("Unknown provider outcome")
    n = int(status not in NOT_CALLED)
    units = EMPTY if usage == {} else Tokens.model_validate(usage)
    return Meter(model=model, local=local, calls=n, missing=int(bool(n and not units.total_tokens)), tokens=units)


def summary(meters, *, matches=1, prices: Prices | None = None):
    """Estimated token expense. Unknown usage or rates never silently count as free."""
    if type(matches) is not int or not 1 <= matches <= 10**9:
        raise ValueError("Expected a positive number of matches")
    totals = Counter(EMPTY.model_dump())
    calls = missing = 0
    unrated = set()
    with localcontext() as ctx:
        ctx.prec = 50
        subtotal = Decimal(0)
        for meter in meters:
            calls += meter.calls
            missing += meter.missing
            totals.update(meter.tokens.model_dump())
            if not meter.tokens.total_tokens:
                continue
            if prices and meter.model in prices.per_million:
                subtotal += prices.per_million[meter.model].amount(meter.tokens)
            else:
                unrated.add(meter.model)
        known = not missing and not unrated and prices is not None
        return dict(calls=calls, unmetered_calls=missing, **totals, matches=matches,
                    measured_tokens_per_match=round(totals["total_tokens"] / matches, 6),
                    unpriced_models=sorted(unrated), currency=prices.currency if prices else None,
                    estimated_amount=format(subtotal, "f") if known else None,
                    estimated_per_match=format(subtotal / matches, ".15g") if known else None)


def groups(meters, *, matches=1, prices=None):
    rows = list(meters)
    return {key: summary((m for m in rows if local is None or m.local == local), matches=matches, prices=prices)
            for key, local in (("all", None), ("local", True), ("remote", False))}


@dataclass(frozen=True)
class Recorded:
    study: str
    config: str
    answers: str
    meters: dict[str, Meter]
    statuses: dict[str, str]


def recorded(path):
    """Extract aggregate counters from a verified offline language run."""
    meta = artifacts.verify(path)
    if "answers.json" not in meta["files_sha256"]:
        raise ValueError("No recorded answers")
    cfg = artifacts.read_json(path / "config.json")
    report = artifacts.read_json(path / "report.json")
    answers = artifacts.read_json(path / "answers.json")
    study = cfg["study"]
    if (study not in {"language.v1", "vigil.counsel.v1"} or report["study"] != study
            or meta["config_sha256"] != report["config_sha256"]):
        raise ValueError("Expected a verified strategic language or counsel study")
    probes = {p["name"]: p for p in cfg["probes"]}
    if (probes.keys() != answers.keys() or probes.keys() != report["probes"].keys()
            or len(probes) != len(cfg["probes"])):
        raise ValueError("Missing, extra or duplicated model record")
    meters, statuses = {}, {}
    for name, probe in probes.items():
        row, original = report["probes"][name], answers[name]["reply"]
        status = original["status"]
        if (row["status"] != status or status == "completed" and row["usage"] != original["usage"]):
            raise ValueError("Provider and report usage disagree")
        model = probe["model"]
        meters[name] = batch(model, model in (qwen.REPO, smol.REPO), status, original["usage"])
        statuses[name] = status
    return Recorded(study, meta["config_sha256"], meta["files_sha256"]["answers.json"], meters, statuses)


def audit(path, *, probes=None, matches=1, prices=None):
    study = recorded(path)
    names = list(study.meters if probes is None else probes)
    if not names or len(set(names)) != len(names) or not set(names) <= study.meters.keys():
        raise ValueError("Select distinct probes present in the recorded run")
    return dict(study=study.study, config_sha256=study.config, answers_sha256=study.answers,
                probes={k: dict(study.meters[k].model_dump(), status=study.statuses[k]) for k in names},
                usage=groups((study.meters[k] for k in names), matches=matches, prices=prices))
