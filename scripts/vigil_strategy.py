"""Freeze verified finite answers and fitted returns for actorctl, without journals."""
from __future__ import annotations

import argparse
from pathlib import Path

from actor_research import artifacts, strategy
from actor_vigil.social_learning import Q_MODES
from actor_vigil import clarification, strategy as settings, testimony
from actor_vigil.social import CONDUCT
from actor_vigil.social_memory import MEMORIES
from vigil_guides import TEACHERS


def witness_packet(path):
    import vigil_claims
    from actor_autonomy.conditional import Observation
    from actor_research.witnesses import decode
    from actor_vigil.claims import subset
    model = vigil_claims.load(path)["attributed"]
    rows = decode(artifacts.read_json(path / "patterns.json"))
    return testimony.packet(model, (Observation(subset(r.rows, model.columns), r.label, r.count) for r in rows))


def compile_profile(mode, *, memory="evidence", conduct="standard", decisions=None, fitted=None, teachers=None,
                    opening=None, team_opening=None, clarify=None, witness=None):
    language = mode in ("ensemble", "hybrid")
    learned = mode in Q_MODES
    if (language != (decisions is not None) or learned != (fitted is not None)
            or not language and teachers is not None or opening is not None and team_opening is not None):
        raise ValueError("Provide only the inputs for the requested policy")
    labels, values, sources = {}, None, {}
    if language:
        names = tuple(TEACHERS if teachers is None else teachers)
        if not 1 <= len(names) <= 12 or len(set(names)) != len(names):
            raise ValueError("Supply one to twelve distinct names from the verified study")
        labels = {name: strategy.load(decisions, name) for name in names}
        sources["language"] = artifacts.checksum(decisions / "manifest.json")
    if learned:
        manifest = artifacts.verify(fitted)
        config = artifacts.read_json(fitted / "config.json")
        report = artifacts.read_json(fitted / "report.json")
        if (config["study"] != "vigil.fit.social.v1" or "values.json" not in manifest["files_sha256"]
                or report["config_sha256"] != manifest["config_sha256"]):
            raise ValueError("Require a completed social training artifact")
        values = artifacts.read_json(fitted / "values.json")
        sources["experience"] = artifacts.checksum(fitted / "manifest.json")
    first_jobs = None
    if opening is not None:
        import vigil_morning
        report = vigil_morning.verify(opening)
        if "choices" not in report:
            raise ValueError("A pilot cannot set first-job choices")
        first_jobs = report["choices"]
        sources["opening"] = artifacts.checksum(opening / "report.json")
    if team_opening is not None:
        import vigil_steward
        report = vigil_steward.fit(team_opening)
        first_jobs = report["choices"]
        sources["opening"] = artifacts.digest(report)
    supplement = None
    if witness is not None:
        supplement = witness_packet(witness)
        sources["witness"] = artifacts.checksum(witness / "manifest.json")
    return settings.build(mode=mode, memory=memory, conduct=conduct, teachers=labels, witness=supplement,
                          values=values, sources=sources, first_jobs=first_jobs, clarify=clarify)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=settings.MODES, required=True)
    parser.add_argument("--memory", choices=MEMORIES, default="evidence")
    parser.add_argument("--conduct", choices=CONDUCT, default="standard")
    parser.add_argument("--clarify", choices=clarification.MODES,
                        help="clarify unfamiliar directed questions while passing (default), pause or opt out")
    parser.add_argument("--decisions", type=Path, help="verified counsel study with finite labels")
    parser.add_argument("--teachers", nargs="+", help="optional subset of the recorded advisors")
    parser.add_argument("--fitted", type=Path, help="verified output of vigil_guides.py")
    opening = parser.add_mutually_exclusive_group()
    opening.add_argument("--opening", type=Path, help="verified training output of vigil_morning.py")
    opening.add_argument("--team-opening", type=Path, help="refit the same opening triplets on all three civilians")
    parser.add_argument("--witness", type=Path, help="verified anonymous vigil_claims training archive")
    parser.add_argument("--output", type=Path, required=True, help="new JSON strategy file")
    args = parser.parse_args(argv)
    profile = compile_profile(args.mode, memory=args.memory, conduct=args.conduct,
                              decisions=args.decisions, fitted=args.fitted, teachers=args.teachers,
                              opening=args.opening, team_opening=args.team_opening,
                              clarify=args.clarify, witness=args.witness)
    with args.output.open("xb") as sink:
        sink.write(profile.encode())
    if settings.load(args.output) != profile:
        raise ValueError("Strategy did not round trip")
    print("Strategy", profile.sha256)


if __name__ == "__main__":
    main()
