"""Post-watch grading of private decision records. Never imported by a player."""
from collections import Counter, defaultdict
from statistics import fmean
import math

from . import bells, recovery, rests
from .stats import rounded

SOCIAL_GOALS = frozenset(("pledged_kit", "observe", "answer", "accompany", "keep_promise", "avoid",
                          "ready_backup", "standby"))
ASSIGNMENTS = {"kit": "pledged_kit", "watch": "observe", "bell": "convene", "stay": "accompany"}
PAUSES = rests.CAUSES | {"recipe"}
PROFILES = ("covering_post_s", "bell_delegated_s", "backup_due_s", "contact_avoidance_s",
            "request_in_reach_s", "audience_forecasts", "audience_replays")


def pauses(p, counts):
    """Accept older files without telemetry. Never infer that missing time was zero."""
    stats = p["summary"]
    causes = stats["pause_causes"]
    held = stats["retired_goals"]
    if (not causes.keys() <= PAUSES or any(not 0 <= n <= stats["seconds"] + .01 for n in causes.values())
            or not math.isclose(sum(causes.values()), stats["waiting_s"], abs_tol=1e-5)
            or not 0 <= stats["longest_rest"] <= stats["waiting_s"] + 1e-5
            or any(not 0 <= n <= causes.get("retired", 0.) + 1e-5 for n in held.values())):
        raise ValueError("Inconsistent pause accounting")
    counts["profiled"] += 1
    if "rests" in stats:
        counts.update(rests.joint(stats))
    counts["longest_rest_sum"] += stats["longest_rest"]
    for key, value in causes.items():
        counts["pause_" + key] += value
    for name, value in held.items():
        counts["retired_" + name] += value
    for metric in PROFILES:
        counts[metric] += p["profile"].get(metric, 0)
    for purpose, value in stats["waits"].items():
        counts["wait_" + purpose] += value


def renewals(player, counts, civilian):
    """Audit goal links within a single owner, phase generation and incident."""
    summary, config = player["summary"], player["routes"]
    team = "civilian" if civilian else "marked"
    if (type(config["enabled"]) is not bool or len(player["actions"]) != summary["jobs"]
            or any(type(config[k]) is not int for k in ("eligible", "retried", "finished"))):
        raise ValueError("Incomplete route accounting")
    waiting = {}
    eligible = retried = finished = last = 0
    generation, segment = None, -1
    for event in player["actions"]:
        if (type(event["segment"]) is not int or event["segment"] < max(segment, 0)
                or event["segment"] == segment and event["generation"] != generation):
            raise ValueError("Invalid renewal segment")
        if event["segment"] != segment:
            waiting.clear()
            generation = event["generation"]
            segment = event["segment"]
        key = (event["goal"], event["incident"])
        link = event["renews"]
        if (type(event["job"]) is not int or event["job"] <= last or type(event["can_renew"]) is not bool
                or link is not None and type(link) is not int or link != waiting.pop(key, None)):
            raise ValueError("Broken renewal link")
        last = event["job"]
        if link is not None:
            retried += 1
            finished += int(event["ok"])
        if event["can_renew"]:
            if not config["enabled"] or event["reason"] != "cancelled" or event["ok"]:
                raise ValueError("Renewal requires an eligible cancelled action")
            waiting[key] = last
            eligible += 1
    if (eligible, retried, finished) != (config["eligible"], config["retried"], config["finished"]):
        raise ValueError("Route counts differ from the private trace")
    counts["routed"] += 1
    counts[team + "_eligible"] += eligible
    counts[team + "_retried"] += retried
    counts[team + "_finished"] += finished
    counts[team + "_retired_s"] += summary["pause_causes"].get("retired", 0.)
    counts[team + "_recovery_s"] += summary["waits"].get("recovery", 0.)
    counts[team + "_waiting_s"] += summary["waiting_s"]
    counts[team + "_confirmed"] += summary["confirmed"]
    counts[team + "_seconds"] += summary["seconds"]
    counts["successful_attacks"] += summary["effects"].get("lunge", 0)


def exposure(players):
    """Join only unique, successful sends after the game. No invented global message id.

    A moving listener can cross a boundary between observation and
    delivery. Never use this alignment as a visibility oracle for play.
    """
    counts = Counter()
    proposals, receipts = defaultdict(list), defaultdict(set)
    people = {p["ref"] for p in players}
    # A target or bystander may hear an unfamiliar wording and classify
    # it differently. Collapse such keys on both sides before comparison
    # and withhold ambiguous repeats from the audience estimate.
    changed = {(p["ref"], u["day"], u["voice"], u["target"])
               for p in players for u in p["speech"] if u.get("alternate") and u["status"] == "succeeded"}
    def key_for(k):
        return k[:4] + ("variant", 0) if k[:4] in changed else k
    for p in players:
        for u in p["speech"]:
            if u["status"] != "succeeded" or "audience" not in u:
                continue
            key = (p["ref"], u["day"], u["voice"], u["target"], u["choice"], u["subject"])
            proposals[key_for(key)].append(set(u["audience"]))
        for e in p["events"]:
            if e["echo"] or e["voice"].startswith("sight_") or e["source"] not in people:
                continue
            key = (e["source"], e.get("day"), e["voice"], e.get("target"), e["intent"],
                   0 if e["intent"] == "deny" else e["subject"])
            if e["voice"] == "aside" and key[3] != p["ref"]:
                raise ValueError("A private aside escaped its audience")
            receipts[key_for(key)].add(p["ref"])
    if any(p["evicted"] for p in players):
        return {"audience_incomplete": 1}
    for key, guesses in proposals.items():
        source, _, mode, target, _, _ = key
        if len(guesses) != 1:
            counts["audience_ambiguous"] += len(guesses)
            continue
        expected, heard = guesses[0], receipts[key]
        if not expected <= people - {source}:
            raise ValueError("Invalid audience forecast")
        counts["audience_lines"] += 1
        counts["audience_exact"] += expected == heard
        counts["audience_matched"] += len(expected & heard)
        counts["audience_guessed"] += len(expected)
        counts["audience_heard"] += len(heard)
        if mode not in {"aside", "council"}:
            counts["local_predictions"] += 1
            counts["local_exact"] += expected == heard
            counts["extra_bystanders"] += len(heard - expected)
        if target:
            counts["addressed"] += 1
            counts["reached"] += target in heard
    return counts


def supply_changes(action, before, after):
    """Record only the owner's changes for the product and its ingredients."""
    from actor_vigil.supplies import deal
    _, row = deal(action)
    keys = {row.item, *(r.item for r in row.ingredients)}
    return {k: after["item." + k.lower()] - before["item." + k.lower()] for k in sorted(keys)}


def settlements(player):
    """Detect effects observed despite cancellation, never upgrade a missing receipt."""
    from actor_vigil.supplies import deal
    result = Counter(mirror_attempts=0, mirror_unconfirmed=0, mirror_unconfirmed_coins=0,
                     mirror_unconfirmed_items=0, mirror_unchanged=0, mirror_unexplained=0)
    for action in player["actions"]:
        if action["goal"] != "procure":
            continue
        result["mirror_attempts"] += 1
        _, row = deal(action["deal"])
        want = {c.item: -c.count for c in row.ingredients}
        want[row.item] = row.quantity
        paid, mirrors, got = action["spent"], action["mirrors"], action.get("delta")
        if (type(got) is not dict or got.keys() != want.keys() or type(action["ok"]) is not bool
                or not all(type(v) is int for v in (paid, mirrors, *got.values()))):
            raise ValueError("Missing owner inventory changes")
        exact = paid == row.coins and got == want and mirrors == want.get("MirrorCharm", 0)
        if action["ok"]:
            if not exact:
                raise ValueError("Unverified ingredient changes for completed purchase")
        elif exact:
            result["mirror_unconfirmed"] += 1
            result["mirror_unconfirmed_coins"] += paid
            result["mirror_unconfirmed_items"] += mirrors
        elif not paid and not mirrors and not any(got.values()):
            result["mirror_unchanged"] += 1
        else:
            result["mirror_unexplained"] += 1
    return result


def investigations(player, culprit):
    """Separate confirmed costs, findings seen in time and spoken testimony."""
    from actor_vigil.supplies import deal
    bought = spent = trades = 0
    for action in player["actions"]:
        if action["goal"] != "procure" or not action["ok"]:
            continue
        _, row = deal(action["deal"])
        gained = int(row.item == "MirrorCharm")
        if (action["spent"], action["mirrors"]) != (row.coins, gained):
            raise ValueError("Unverified investigation purchase")
        bought += gained
        spent += row.coins
        trades += 1
    findings = Counter()
    timely = 0
    ballots = [a for a in player["actions"] if a["goal"] == "vote" and a["ok"]]
    for e in player["events"]:
        if e["voice"] not in ("sight_marked", "sight_clear", "sight_veiled"):
            continue
        if ((e["subject"] == culprit) != (e["voice"] == "sight_marked")
                or (e["subject"] == 0) != (e["voice"] == "sight_veiled")
                or e["source"] != e["subject"] or e["source"] == player["ref"]):
            raise ValueError("Inconsistent mirror receipt")
        findings[e["voice"]] += 1
        timely += e["subject"] != 0 and any(a["day"] == e["day"] and a["revision"] >= e["revision"]
                                            for a in ballots)
    claims = Counter(u["choice"] for u in player["speech"] if u["status"] == "succeeded")
    return dict(economy=1, mirrors=bought, mirror_coins=spent, mirror_trades=trades,
                mirror_checks=sum(findings.values()), mirror_marks=findings["sight_marked"],
                mirror_clear=findings["sight_clear"], mirror_before_vote=timely,
                mirror_witness=claims["mirror"], mirror_alibi=claims["alibi"])


def grade(players, *, meter=None):
    """Score an observed room once. Never treat a missing outcome as a loss."""
    population = {p["ref"] for p in players}
    roles = {p["ref"]: p["summary"]["role"] for p in players}
    cursed = [i for i, role in roles.items() if role in ("vampire", "werewolf")]
    winners = {p["summary"]["result"] for p in players}
    if (len(cursed) != 1 or not set(roles.values()) <= {"villager", "vampire", "werewolf"}
            or len(population) != len(players) or not 2 <= len(players) <= 8
            or len(winners) != 1 or not winners <= {"village", "monster"}):
        raise ValueError("Scoring needs one completed watch with unique participants and a single marked player")
    monster, winner = cursed[0], next(iter(winners))
    if len({p.get("economy", False) for p in players}) > 1:
        raise ValueError("Partial economy telemetry")
    if any("stock_deltas" in p for p in players) and not all(
            p.get("economy") is True and p.get("stock_deltas") is True for p in players):
        raise ValueError("Partial inventory tracking")
    counts = Counter(games=1, people=len(players), villagers=len(players)-1, village_wins=int(winner == "village"))
    ringing, credits = bells.reconcile(players)
    counts.update(ringing)
    counts.update(recovery.reconcile(players))
    if any("bell_window" in p for p in players):
        from . import standby
        counts.update(standby.counts(players, monster))
        counts["standby_games"] += 1
    counts.update(exposure(players))
    if any("verdict" in p for p in players):
        from . import verdict
        if not all("verdict" in p for p in players):
            raise ValueError("Partial verdict capture")
        counts.update(verdict.counts(players, monster))
        counts["verdict_games"] += 1
    if any("council_clock" in p for p in players):
        from . import council_time
        counts.update(council_time.counts(players))
        counts["clock_games"] += 1
    if any("witness" in p for p in players):
        from . import supplements
        counts.update(supplements.counts(players, monster))
        counts["witness_games"] += 1
    if any("morning" in p or "first_jobs" in p for p in players):
        from . import morning
        profile = players[0].get("first_jobs")
        if (type(profile) is not list or any(p.get("first_jobs") != profile or "morning" not in p
                                           for p in players)):
            raise ValueError("Missing or inconsistent opening policy")
        counts.update(morning.counts(players, morning.Opening(tuple(profile))))
    if any("market_sample" in p for p in players):
        from . import markets
        if not all("market_sample" in p for p in players):
            raise ValueError("Incomplete profession sample")
        counts.update(markets.counts(players))
        counts["profession_games"] += 1
    if any("field_choices" in p for p in players):
        from . import field_choices
        for p in players:
            if "field_choices" not in p:
                raise ValueError("Incomplete field choice sample")
            counts.update(field_choices.measure(p))
    if any("visits" in p for p in players):
        from . import visits
        counts.update(visits.counts(players, monster))
        counts["visit_games"] += 1
    if any("stock" in p for p in players):
        from . import stock
        counts.update(stock.counts(players))
        counts["stock_games"] += 1
    if any("care" in p for p in players):
        from . import care
        if not all(p.get("care") for p in players):
            raise ValueError("Partial aid tracking")
        counts.update(care.counts(players))
        counts["care_games"] += 1
    if any("warning" in p for p in players):
        from . import alerts
        counts.update(alerts.counts(players))
        counts["warning_games"] += 1
    if any("aid_window" in p for p in players):
        from .care import delay_counts
        counts.update(delay_counts(players))
        counts["timed_aid_games"] += 1
    if any("dialogue" in p for p in players):
        from .repair import measure
        counts.update(measure(players))
    modes, moves, goals, topics = Counter(), Counter(), Counter(), Counter()
    agreements = set()
    for p in players:
        me = p["ref"]
        civilian = me != monster
        stats = p["summary"]
        if p.get("economy"):
            counts.update(investigations(p, monster))
        if p.get("stock_deltas"):
            counts.update(settlements(p))
        if "pause_causes" in stats:
            pauses(p, counts)
        elif "rests" in stats:
            raise ValueError("Missing pause accounting for rest groups")
        if "routes" in p:
            renewals(p, counts, civilian)
        for key, value in p.get("inference", {}).items():
            counts["model_" + key] += value
        if "advice" in p:
            if sum(p["sources"].values()) != len(p["advice"]):
                raise ValueError("Missing attributed choice")
            for source, n in p["sources"].items():
                counts["selected_" + source] += n
            for d in p["advice"]:
                counts["advised"] += 1
                counts["altered"] += d["action"] is not None and d["action"] != d["default"]
                counts["ballot_changes"] += bool(d["key"].startswith("vote_") and d["action"] is not None
                                                 and d["action"] != d["default"])
        counts["civilian_survivors"] += civilian and stats["survived"]
        counts["marked_survivors"] += not civilian and stats["survived"]
        counts["person_s"] += p["profile"].get("survival_s", 0.)
        counts["ops"] += stats["operations"]
        counts["confirmed"] += stats["confirmed"]
        counts["interruptions"] += stats["interrupted"]
        counts["active_s"] += stats["active_s"]
        counts["seconds"] += stats["seconds"]
        counts["rescues"] += stats["effects"].get("rescue", 0)
        counts["village_orders"] += civilian * stats["effects"].get("order", 0)
        counts["speech_s"] += sum(u.get("elapsed", 0.) for u in p["speech"])
        counts["projection_ns"] += p["profile"]["projection_ns"]
        counts["snapshots"] += p["profile"]["projection_count"]
        counts["evicted"] += p["evicted"]
        vote = next((a for a in reversed(p["actions"]) if a["goal"] == "vote" and a["ok"]), None)
        if vote and civilian:
            counts["civilian_ballots"] += 1
            counts["correct_ballots"] += vote["target"] == monster
            counts["abstain"] += not vote["target"]
        if civilian:
            risk = {int(k): v for k, v in p["estimates"].items()}
            if (set(risk) != population - {me} or not all(0. <= r <= 1. for r in risk.values())
                    or not math.isclose(sum(risk.values()), 1., abs_tol=1e-5)):
                raise ValueError("The hypothesis set changed during the watch")
            counts["role_brier_sum"] += sum((value - (ref == monster))**2 for ref, value in risk.items())
            counts["identified"] += p["suspect"] == monster
        for pair in p["allies"]:
            if pair in population and me in next(q for q in players if q["ref"] == pair)["allies"]:
                agreements.add(tuple(sorted((me, pair))))
        story = set()
        for u in p["speech"]:
            topics[u["topic"]] += 1
            if "inference" in p:
                counts["model_used"] += u["source"] == "policy"
                counts["model_changes"] += u["source"] == "policy" and u["choice"] != u["options"][0]
            counts["opportunities"] += 1
            if u["status"] == "withheld":
                counts["silence"] += 1
                continue
            if u["status"] != "succeeded":
                counts["failed_lines"] += 1
                continue
            counts["lines"] += 1
            counts["aid_requests"] += u["choice"] in ("alarm", "request", "summon")
            counts["protection"] += u["choice"] == "defend"
            counts["self_defence"] += u["choice"] == "deny"
            counts["replies"] += bool(u["reply"])
            counts["initiated"] += not u["reply"] and u["topic"] in (
                "introduction", "inquire", "encounter", "regroup", "warning", "wounded", "no_kit",
                "testimony", "covert", "spare")
            if u["topic"] == "covert":
                counts["covert_claims"] += 1
            modes[u["voice"]] += 1
            moves[u["choice"]] += 1
            if not civilian and u["choice"] in ("report", "change", "recognize", "mirror", "accuse"):
                story.add(u["subject"])
        counts["stories"] += bool(story)
        counts["changed_story"] += len(story) > 1
        counts["detailed_stories"] += not civilian and sum(u["status"] == "succeeded" and
            u["choice"] in ("report", "change", "recognize", "mirror", "accuse") for u in p["speech"]) >= 2
        answered = {u["reply"] for u in p["speech"] if u["reply"] and u["status"] == "succeeded"}
        for a in p["actions"]:
            if a["ok"]:
                goals[a["goal"]] += 1
                if a.get("backup"):
                    counts["backup_" + a["goal"]] += 1
                if a.get("avoided"):
                    counts["identified_avoidance"] += a["avoided"] == monster
                counts["social_goals"] += a["goal"] in SOCIAL_GOALS
                if a["goal"] == "answer" and a["heard_id"]:
                    answered.add(a["heard_id"])
        if p["assignment"] in ASSIGNMENTS:
            counts["accepted"] += 1
            if p["assignment"] == "bell" and credits:
                counts["fulfilled"] += any(p["actions"][i]["assigned"]
                                           and p["actions"][i]["day"] == p["assignment_day"] for i in credits[me])
            else:
                counts["fulfilled"] += bool(stats["effects"].get(ASSIGNMENTS[p["assignment"]]))
        for e in p["events"]:
            if e["echo"] or e["voice"].startswith("sight_"):
                continue
            controlled = e["source"] in population
            counts["received"] += controlled
            counts["npc"] += not controlled
            counts["overheard"] += e["overheard"]
            reacted = e["number"] in answered
            counts["overheard_used"] += e["overheard"] and reacted
            counts["responded"] += controlled and reacted
            if not civilian:
                continue
            flipped = e["suspect_after"] and e["suspect_before"] != e["suspect_after"]
            if flipped:
                counts["switched"] += 1
                counts["correct_switch"] += e["suspect_after"] == monster
                counts["voted_switch"] += bool(vote and vote["target"] == e["suspect_after"]
                                               and vote.get("revision", 0) >= e.get("revision", 0))
                counts["persuaded_by_player"] += controlled
                counts["deceived_into_switch"] += e["source"] == monster and e["suspect_after"] != monster
            if (e["intent"] not in ("report", "change", "recognize", "mirror", "alibi", "deny")
                    or e["subject"] not in population):
                continue
            truth = (e["subject"] == monster) != (e["intent"] in ("deny", "alibi"))
            counts["claims"] += 1
            counts["player_claims"] += controlled
            counts["false"] += not truth
            counts["false_flag"] += not truth and e["disputed"]
            counts["true_flag"] += truth and e["disputed"]
            counts["source_brier_sum"] += (e["trust_before"] - truth)**2
            if controlled:
                counts["player_brier_sum"] += (e["trust_before"] - truth)**2
            counts["influential"] += abs(e["risk_after"] - e["risk_before"]) >= .05
    counts["agreements"] = len(agreements)
    counts["civilian_pairs"] = sum(monster not in pair for pair in agreements)
    if counts["profiled"] not in (0, len(players)):
        raise ValueError("Incomplete pause accounting")
    if counts["rest_profiles"] not in (0, len(players)):
        raise ValueError("Incomplete joint rest accounting")
    if counts["routed"] not in (0, len(players)):
        raise ValueError("Incomplete renewal accounting")
    if counts["model_used"] != counts["model_accepted"]:
        raise ValueError("Unaccounted local decisions")
    if meter is not None:
        if "startup" in meter:
            setup = meter["startup"]
            if (set(setup) != {"tokens", "seconds"} or type(setup["tokens"]) is not int
                    or not 1 <= setup["tokens"] <= 1024 or type(setup["seconds"]) not in (float, int)
                    or not 0 < setup["seconds"] < 3600):
                raise ValueError("Invalid model load or warmup")
            counts["startup_calls"] += 1
            counts["startup_tokens"] += setup["tokens"]
            counts["startup_s"] += setup["seconds"]
        usage = Counter(meter["usage"])
        observed = meter["latency"]
        if (any(type(v) is not int or v < 0 for v in usage.values())
                or usage["computed"] + usage["failed"] + usage["skipped"] != usage["scheduled"]
                or usage["scheduled"] > counts["model_requested"] or counts["model_requested"] > 6 * len(players)
                or counts["model_accepted"] > usage["computed"] or len(observed) != usage["computed"]
                or usage["total_tokens"] != usage["input_tokens"] + usage["output_tokens"]
                or usage["cached_input_tokens"] > usage["input_tokens"]
                or usage["total_tokens"] < usage["computed"]
                or any(type(t) not in (int, float) or t < 0 or not math.isfinite(t) for t in observed)):
            raise ValueError("Unaccounted local inference work")
        for key, value in usage.items():
            if key != "peak":
                counts["worker_" + key] += value
        counts["response_s"] += sum(observed)
    return rounded({"counts": counts, "voices": modes, "intents": moves, "topics": topics, "goals": goals})


def summary(rows):
    if not rows:
        raise ValueError("Missing completed games")
    sums = {key: Counter() for key in ("counts", "voices", "intents", "topics", "goals")}
    for row in rows:
        for key in sums:
            sums[key].update(row[key])
    totals = sums["counts"]
    def ratio(key, n):
        return totals[key] / totals[n] if totals[n] else None
    measured = {}
    if totals["profiled"]:
        if totals["profiled"] != totals["people"]:
            raise ValueError("Cannot pool incompatible activity measurements")
        measured = {"mean_longest_rest": ratio("longest_rest_sum", "profiled"),
                    **{k + "_share": ratio("pause_" + k, "seconds") for k in PAUSES}}
        if totals["rest_profiles"]:
            if totals["rest_profiles"] != totals["profiled"]:
                raise ValueError("Cannot pool incomplete joint rest measurements")
            measured.update(field_no_goal_share=ratio("field_no_goal_s", "seconds"),
                            wake_timer_share=ratio("wake_timer", "rest_periods"),
                            wake_signal_share=ratio("wake_signal", "rest_periods"))
            if totals["field_profiles"]:
                if totals["field_profiles"] != totals["people"]:
                    raise ValueError("Cannot pool incomplete field choice samples")
                measured["field_choice_share"] = ratio("field_any_with_choice", "field_any_seconds")
    return rounded({**sums, "rates": {
        **measured,
        "village_win": ratio("village_wins", "games"), "civilian_survival": ratio("civilian_survivors", "villagers"),
        "receipts_per_line": ratio("received", "lines"), "use_overheard": ratio("overheard_used", "overheard"),
        "belief_brier": ratio("role_brier_sum", "villagers"), "source_brier": ratio("source_brier_sum", "claims"),
        "correct_ballots": ratio("correct_ballots", "civilian_ballots"), "detected": ratio("false_flag", "false"),
        "agreement_quality": ratio("civilian_pairs", "agreements"), "confirmed_per_op": ratio("confirmed", "ops"),
        "work_share": ratio("active_s", "seconds"), "mean_projection_ns": ratio("projection_ns", "snapshots"),
        "line_success": ratio("lines", "opportunities"), "commitments_kept": ratio("fulfilled", "accepted"),
        "delivery_precision": ratio("audience_matched", "audience_guessed"),
        "delivery_recall": ratio("audience_matched", "audience_heard"),
        "nearby_forecast": ratio("local_exact", "local_predictions"),
        "recipient_reach": ratio("reached", "addressed"),
        "player_reliability_brier": ratio("player_brier_sum", "player_claims"),
        "false_positive": (totals["true_flag"] / (totals["claims"] - totals["false"])
                           if totals["claims"] > totals["false"] else None),
        "consistency": (1 - ratio("changed_story", "detailed_stories") if totals["detailed_stories"] else None),
        "influence": ratio("influential", "claims"), "voted_after_shift": ratio("voted_switch", "switched"),
        "voluntary_silence": ratio("silence", "opportunities"),
        "survival_seconds": ratio("person_s", "people"),
        "live_coverage": ratio("model_accepted", "model_requested"),
        "mean_latency": ratio("response_s", "worker_computed"),
        "tokens_per_used": ratio("worker_total_tokens", "model_used") if totals["worker_computed"] else None,
        "mean_lines_per_match": fmean(row["counts"].get("lines", 0) for row in rows),
    }})
