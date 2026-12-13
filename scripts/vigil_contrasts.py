"""Explicit, paired comparisons of predeclared interventions on discrete game outcomes."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from actor_research import matched, stats
import vigil_results as scores


DIRECT = (
    ("terra_high", "terra_low"), ("astra_high", "astra_low"), ("sol_high", "sol_low"),
    ("terra_brief", "terra_low"), ("qwen_brief", "qwen"), ("qwen_rotate", "qwen"), ("qwen_cycle", "qwen"),
    ("hybrid", "q"), ("hybrid", "ensemble"),
)


def integers(panel, metric, unit, name):
    values = panel["metrics"][metric][name]["points"]
    if (len(values) != len(panel["seeds"])
            or any(abs(round(x * unit) - x * unit) > .00001 or x < 0 for x in values)
            or metric == "village_win" and any(x not in (0, 1) for x in values)):
        raise ValueError("Expected discrete public scores on complete paired starts")
    return [round(x * unit) for x in values]


def robustness(panel, arms, outcomes, *, mixed=None):
    """Supplementary checks. One sign flip per whole start, including tied starts."""
    if (panel["reference"] != arms[0] or set(panel["arms"]) != {*arms, "repeat"}
            or len(set(panel["seeds"])) != len(panel["seeds"]) or panel["seats"] != 4
            or mixed is not None and mixed not in panel["seeds"]):
        raise ValueError("Unrelated factorial comparison")
    series, noise, restricted = {}, {}, {}
    for metric in outcomes:
        unit = 1 if metric == "village_win" else panel["seats"] - 1
        values = {k: integers(panel, metric, unit, k) for k in panel["arms"]}
        if any(x > unit for v in values.values() for x in v):
            raise ValueError("Impossible bounded score")
        rows = list(zip(*(values[k] for k in arms), strict=True))
        noise[metric] = matched.contrast(
            [x - y for x, y in zip(values["repeat"], values[arms[0]], strict=True)], unit=unit)
        series.update({
            metric + "/" + arms[1]: ([b + d - a - c for a, b, c, d in rows], 2 * unit),
            metric + "/" + arms[2]: ([c + d - a - b for a, b, c, d in rows], 2 * unit),
            metric + "/interaction": ([d - b - c + a for a, b, c, d in rows], unit),
            metric + "/joint": ([d - a for a, b, c, d in rows], unit),
        })
    if mixed is not None:
        for key, (deltas, denominator) in series.items():
            other = [x for x, seed in zip(deltas, panel["seeds"], strict=True) if seed != mixed]
            restricted[key] = sum(other) / (denominator * len(other))
    return stats.rounded(dict(config=panel["config"], comparisons=len(series), starts=panel["seeds"],
                              paired=matched.family(series), repeat=noise,
                              **(dict(mixed=mixed, excluding_mixed=restricted) if mixed is not None else {})),
                         digits=10)


def coordination(panel):
    return robustness(panel, ("standard", "audience", "partners", "combined"),
                      ("village_win", "correct_ballots_per_civilian"), mixed=931)


def routes(panel):
    return robustness(panel, ("fixed", "village", "monster", "both"),
                      ("village_win", "civilian_survival"))


def transfer(panel):
    """Paired speech, ballot, direct difference and interaction on correct civilian votes."""
    names = ("rules", "speech", "ballot", "both")
    if (panel["reference"] != "rules" or set(panel["arms"]) != set(names) or panel["seats"] != 4
            or len(set(panel["seeds"])) != len(panel["seeds"])):
        raise ValueError("Unrelated transfer experiment")
    unit = panel["seats"] - 1
    columns = [integers(panel, "correct_ballots_per_civilian", unit, k) for k in names]
    rows = list(zip(*columns, strict=True))
    series = {
        "speech": ([s + d - a - b for a, s, b, d in rows], 2 * unit),
        "ballot": ([b + d - a - s for a, s, b, d in rows], 2 * unit),
        "ballot_minus_speech": ([b - s for a, s, b, d in rows], unit),
        "interaction": ([d - b - s + a for a, s, b, d in rows], unit),
    }
    return stats.rounded(dict(config=panel["config"], comparisons=len(series),
                              starts=panel["seeds"], paired=matched.family(series)), digits=10)


def verdict(panel):
    names = ("formal", "plain_village", "plain_monster", "plain_both")
    if (panel["reference"] != "formal" or set(panel["arms"]) != {*names, "repeat"} or panel["seats"] != 4
            or len(set(panel["seeds"])) != len(panel["seeds"])):
        raise ValueError("Unrelated endorsement study")
    groups = {k: integers(panel, "resident_correct", 1, k) for k in panel["arms"]}
    rows = list(zip(*(groups[k] for k in names), strict=True))
    series = {
        "plain_village": ([v + b - f - m for f, v, m, b in rows], 2),
        "plain_monster": ([m + b - f - v for f, v, m, b in rows], 2),
        "interaction": ([b - m - v + f for f, v, m, b in rows], 1),
    }
    return stats.rounded(dict(config=panel["config"], comparisons=len(series),
                              starts=panel["seeds"], paired=matched.family(series)), digits=10)


def visits(panel):
    names = ("stay", "visit", "linger", "both")
    check_design(panel, (*names, "repeat"), "stay")
    groups = {k: integers(panel, "quiet_delivered", 1, k) for k in panel["arms"]}
    if any(n not in (0, 1) for rows in groups.values() for n in rows):
        raise ValueError("Expected at most one delivered quiet claim per watch")
    rows = list(zip(*(groups[k] for k in names), strict=True))
    series = {
        "visit": ([v + b - s - l for s, v, l, b in rows], 2),
        "linger": ([l + b - s - v for s, v, l, b in rows], 2),
        "interaction": ([b - l - v + s for s, v, l, b in rows], 1),
    }
    return stats.rounded(dict(config=panel["config"], comparisons=len(series),
                              starts=panel["seeds"], paired=matched.family(series)), digits=10)


def check_design(panel, names, reference):
    if (panel["reference"] != reference or set(panel["arms"]) != set(names) or panel["seats"] != 4
            or len(set(panel["seeds"])) != len(panel["seeds"])):
        raise ValueError("Unrelated experiment or duplicated starts")


def planned(panel, names, reference, families):
    check_design(panel, names, reference)
    results = {}
    for family, contrasts in families.items():
        series = {}
        for metric, unit, a, b in contrasts:
            columns = {k: integers(panel, metric, unit, k) for k in names}
            key = f"{metric}/{a}_minus_{b}"
            if key in series:
                raise ValueError("Repeated contrast")
            series[key] = ([x-y for x, y in zip(columns[a], columns[b], strict=True)], unit)
        results[family] = matched.family(series)
    return stats.rounded(dict(config=panel["config"], comparisons=sum(map(len, results.values())),
                              starts=panel["seeds"], families=results), digits=10)


def witness(panel):
    names = ("shadow", "guarded")
    for key, limit in (("controlled_correct", 3), ("controlled_mistakes", 3), ("correct_exile", 1)):
        for name in names:
            if any(x > limit for x in integers(panel, key, 1, name)):
                raise ValueError("Impossible first-council score")
    return planned(panel, names, names[0], {"ballots": [
        (key, 1, "guarded", "shadow")
        for key in ("controlled_correct", "controlled_mistakes", "correct_exile", "village_win")]})


def reword(panel):
    names = ("original", "literal", "expanded", "passing", "pause")
    pairs = (("expanded", "literal"), ("passing", "expanded"), ("pause", "passing"), ("pause", "original"))
    return planned(panel, names, names[0], {"promises": [("pledges", 1, a, b) for a, b in pairs]})


def professions(panel):
    names = ("purchase", "frugal", "express")
    pairs = (("frugal", "purchase"), ("express", "purchase"), ("frugal", "express"))
    return planned(panel, names, names[0], {"findings": [("mirror_before_vote", 1, a, b) for a, b in pairs]})


def care(panel):
    names = ("standard", "repeat", "signal", "greedy", "total", "pledges")
    pairs = [(a, "standard") for a in names[2:]] + [
        ("greedy", "signal"), ("total", "signal"), ("total", "greedy"), ("pledges", "total")]
    result = planned(panel, names, names[0], {"rescues": [("successful_rescues", 1, a, b) for a, b in pairs]})
    repeat, baseline = [integers(panel, "successful_rescues", 1, k) for k in ("repeat", "standard")]
    result["repeat"] = matched.contrast([r - b for r, b in zip(repeat, baseline, strict=True)])
    return result


def timing(panel):
    names = ("evidence", "recent", "early", "rush")
    check_design(panel, names, names[0])
    series = {}
    for metric, unit in (("village_win", 1), ("correct_ballots_per_civilian", 3)):
        columns = [integers(panel, metric, unit, k) for k in names]
        if any(n > unit for column in columns for n in column):
            raise ValueError("Score exceeds the eligible voter count")
        rows = list(zip(*columns, strict=True))
        series[metric + "/replication"] = ([r - e for e, r, a, b in rows], unit)
        series[metric + "/interaction"] = ([(b - a) - (r - e) for e, r, a, b in rows], unit)
    return stats.rounded(dict(config=panel["config"], comparisons=len(series),
                              starts=panel["seeds"], paired=matched.family(series)), digits=10)


def sharing(panel):
    names = ("open", "open_share", "personal", "personal_share")
    check_design(panel, names, names[0])
    columns = [integers(panel, "successful_rescues", 1, k) for k in names]
    rows = list(zip(*columns, strict=True))
    series = {
        "sharing": ([(b - a) + (d - c) for a, b, c, d in rows], 2),
        "interaction": ([(d - c) - (b - a) for a, b, c, d in rows], 1),
    }
    return stats.rounded(dict(config=panel["config"], comparisons=len(series),
                              starts=panel["seeds"], paired=matched.family(series)), digits=10)


def families(panel):
    models = ("qwen", "qwen_brief", "smol", "smol_brief")
    names = ("rules", "first", "repeat", *models)
    pairs = (("qwen_brief", "qwen"), ("smol_brief", "smol"), ("smol", "qwen"), ("smol_brief", "qwen_brief"))
    result = planned(panel, names, "first", {
        "position": [("nonfirst", 1, a, b) for a, b in pairs],
        "local": [("local_lines", 1, a, "first") for a in models],
        "ballot": [("correct_ballots_per_civilian", 3, a, "first") for a in models],
    })
    for arm in names:
        counts = integers(panel, "nonfirst", 1, arm)
        uses = integers(panel, "model_accepted", 1, arm)
        if any(n > u or u > 24 or arm not in models and n or arm == "rules" and u
               for n, u in zip(counts, uses, strict=True)):
            raise ValueError("Unexpected positions in accepted advice")
    return result


def warnings(panel):
    names = ("notice", "repeat", "heed", "delayed")
    result = planned(panel, names, names[0], {"retreats": [
        ("night_turns", 1, "heed", key) for key in ("notice", "delayed")]})
    repeat, baseline = [integers(panel, "night_turns", 1, k) for k in ("repeat", "notice")]
    result["repeat"] = matched.contrast([r - b for r, b in zip(repeat, baseline, strict=True)])
    return result


def standby(panel):
    return planned(panel, ("partners", "repeat", "equipped", "standby"), "partners", {
        "cover": [("night_ready", 1, "equipped", "partners"), ("near_at_ring", 1, "standby", "equipped"),
                  ("early_aid", 1, "standby", "equipped")]})


def readiness(panel, arms):
    check_design(panel, arms, "order")
    ready = {}
    for arm in arms:
        # The score is the mean of three 450-tick observation windows. An
        # archived value is rounded to six decimals, so recover the total.
        def ticks(measure):
            values = panel["metrics"][f"morning_{measure}_s"][arm]["points"]
            result = [round(x * 30) for x in values]
            if len(values) != len(panel["seeds"]) or any(
                    not 0 <= x <= 45 or round(n / 30, 6) != round(x, 6)
                    for x, n in zip(values, result, strict=True)):
                raise ValueError("Invalid morning observation window")
            return result

        ready[arm] = ticks("ready")
        for both, kit, work in zip(ready[arm], ticks("kit"), ticks("work"), strict=True):
            if not max(0, kit + work - 1350) <= both <= min(kit, work):
                raise ValueError("Impossible joint readiness time")
        if any(x > 3 for x in integers(panel, "opening_choices", 1, arm)):
            raise ValueError("Impossible number of first actions")
    return ready


def morning(panel):
    """Compare the direction of readiness changes across starts, separate from their size."""
    arms = ["order", "repeat", "provision", "search"]
    if "adaptive" in panel["arms"]:
        arms.append("adaptive")
    ready = readiness(panel, arms)
    differences = {a: [x - y for x, y in zip(ready[a], ready["order"], strict=True)] for a in arms[1:]}
    signs = {a: [(d > 0) - (d < 0) for d in ds] for a, ds in differences.items()}
    family = matched.family({a: (signs[a], 1) for a in arms[2:]})
    return stats.rounded(dict(config=panel["config"], comparisons=len(family), starts=panel["seeds"],
        seconds={a: sum(ds) / (30 * len(ds)) for a, ds in differences.items()},
        families={"direction": family}, repeat=matched.contrast(signs["repeat"])), digits=10)


def steward(panel):
    arms = ("order", "provision", "selective")
    ready = readiness(panel, arms)
    for arm in arms:
        buyers = integers(panel, "opening_purchases", 1, arm)
        choices = integers(panel, "opening_choices", 1, arm)
        for b, n in zip(buyers, choices, strict=True):
            if b > n or (arm == "order" and b) or (arm == "provision" and b != n) or (arm == "selective" and b > 1):
                raise ValueError("Purchases disagree with assigned first jobs")
    changes, signs = {}, {}
    for other in arms[:2]:
        key = "selective_minus_" + other
        ds = [x - y for x, y in zip(ready["selective"], ready[other], strict=True)]
        signs[key] = ([(d > 0) - (d < 0) for d in ds], 1)
        changes[key] = stats.paired({s: x/30 for s, x in zip(panel["seeds"], ready["selective"], strict=True)},
                                    {s: y/30 for s, y in zip(panel["seeds"], ready[other], strict=True)})
    return stats.rounded(dict(config=panel["config"], comparisons=2, starts=panel["seeds"],
                              seconds=changes, families={"direction": matched.family(signs)}), digits=10)


def summarize(panel):
    pairs = [(a, panel["reference"]) for a in panel["arms"] if a != panel["reference"]] + list(DIRECT)
    if len(pairs) != len(set(pairs)):
        raise ValueError("Repeated comparison")
    series = {}
    for metric, unit in [("village_win", 1), ("correct_ballots_per_civilian", panel["seats"] - 1)]:
        groups = {name: integers(panel, metric, unit, name) for name in panel["arms"]}
        for a, b in pairs:
            differences = [x - y for x, y in zip(groups[a], groups[b], strict=True)]
            series[f"{metric}/{a}_minus_{b}"] = (differences, unit)
    return stats.rounded(dict(config=panel["config"], comparisons=len(series),
                              starts=panel["seeds"], paired=matched.family(series)), digits=10)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    reports = {"agents": summarize, "transfer": transfer, "verdict": verdict, "verdict-minute": verdict,
               "witness": witness,
               "reword": reword, "care": care, "professions": professions, "timing": timing, "sharing": sharing,
               "coordination": coordination, "routes": routes, "families-live": families, "standby": standby,
               "warnings": warnings, "visits": visits, "morning": morning, "steward": steward}
    p.add_argument("--panel", choices=reports, default="agents")
    p.add_argument("--results", type=Path, default=scores.DOCS / "results")
    args = p.parse_args()
    function = reports[args.panel]
    print(json.dumps(function(scores.read_panel(args.results, args.panel)), indent=2))
