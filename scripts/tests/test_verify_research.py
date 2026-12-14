from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).parents[1]))
import verify_research as lab
from actor_research import artifacts

ROOT = lab.DOCS / "results"


def test_public_evidence_closed_inventory_and_consistent_panels():
    result = lab.verify()
    assert result["games"] >= 108 and result["archives"] >= 46
    assert result["status"]["withdrawn"] >= 2
    assert result["diagnostics"] >= 7 and result["omitted"] > 0


def test_source_audit_includes_measurement_and_rescoring_revisions(monkeypatch):
    def revisions(entries, manifests, configs):
        for name in ("vigil-deliberation", "vigil-deliberation-repeat"):
            measurement = name + "/measurement"
            assert entries[measurement]["code"] == entries[name]["measured_at"] != entries[name]["code"]
            assert entries[measurement]["status"] == "profile"
            assert manifests[measurement] == artifacts.read_json(ROOT / name / "measurement.json")
            assert configs[measurement] == configs[name]
        return {"checked": True}

    monkeypatch.setattr(lab.research_sources, "check", revisions)
    assert lab.verify(history=True)["git"]["checked"]


def test_missing_or_undeclared_evidence_and_wrong_status(tmp_path):
    r = artifacts.Run(tmp_path / "experiment", {"study": "small"})
    r.finish({"config_sha256": r.config}, [lab])
    doc = {"format": "actor.evidence.v1", "diagnostics": {},
           "archives": {"experiment": {"status": "benchmark", "code": "d" * 40}}}
    assert lab.inventory(tmp_path, doc)[-1] == 0
    doc["archives"]["experiment"]["unresolved"] = ["lab"]
    with pytest.raises(ValueError, match="status"):
        lab.inventory(tmp_path, doc)
    doc["archives"]["experiment"]["status"] = "development"
    artifacts.save(r.path / "private-4.json", {"redacted": True})
    with pytest.raises(ValueError, match="Unexpected"):
        lab.inventory(tmp_path, doc)
    doc["archives"]["lost"] = {"status": "benchmark", "code": "0" * 40}
    with pytest.raises(ValueError, match="lost"):
        lab.inventory(tmp_path, doc)


def test_no_passing_audit_on_the_wrong_panel_or_when_one_slot_failed():
    src = ROOT / "vigil-channels"
    log = ROOT / "vigil-channel-logs"
    plan = artifacts.read_json(src / "config.json")["panel"]
    manifest = artifacts.verify(src)
    cfg = artifacts.read_json(log / "config.json")
    report = artifacts.read_json(log / "report.json")
    lab.check_logs(cfg, report, manifest, plan)
    with pytest.raises(ValueError, match="audit"):
        lab.check_logs(dict(cfg, cells_sha256="0" * 64), report, manifest, plan)
    report["groups"]["local"]["guest_errors"] += 1
    with pytest.raises(ValueError, match="audit"):
        lab.check_logs(cfg, report, manifest, plan)


@pytest.mark.parametrize("name", ["beliefs", "openings"])
def test_summary_requires_complete_verified_blocks(name):
    dest = ROOT / ("vigil-channel-" + name)
    cfg = artifacts.read_json(dest / "config.json")
    report = artifacts.read_json(dest / "report.json")
    blocks = artifacts.read_json(dest / "blocks.json")
    args = (lab.SIDECARS[name], cfg["plan"], cfg["scores"])
    lab.check_blocks(cfg, report, blocks, *args)
    with pytest.raises(ValueError, match="Unrelated"):
        lab.check_blocks(dict(cfg, scores="e" * 64), report, blocks, *args)
    samples = blocks["personal"]
    one = next(iter(samples))
    samples[one]["games"] = 7
    with pytest.raises(ValueError, match="Counts"):
        lab.check_blocks(cfg, report, blocks, *args)
    del samples[one]
    with pytest.raises(ValueError, match="starting block"):
        lab.check_blocks(cfg, report, blocks, *args)


def test_history_reads_blobs_without_importing_versioned_modules(monkeypatch):
    src = lab.research_sources
    entry = {"code": "e" * 40, "status": "profile", "entry": "scripts/example.py"}
    manifest = {"source_sha256": {"__main__": "1" * 64, "actor_research.stats": "2" * 64}}
    monkeypatch.setattr(src, "tree",
                        lambda code: {"scripts/example.py": "a", "runtime/actor_research/stats.py": "b"})
    monkeypatch.setattr(src, "digests", lambda ids: {"a": "1" * 64, "b": "2" * 64})
    assert src.check({"x": entry}, {"x": manifest}, {})["modules"] == 2
    manifest["source_sha256"]["__main__"] = "f" * 64
    with pytest.raises(ValueError, match="source differences"):
        src.check({"x": entry}, {"x": manifest}, {})
    with pytest.raises(ValueError, match="entry point"):
        src.module_path("__main__", {"entry": "../scripts/example.py"})


def test_a_pilot_can_pin_its_measuring_script_without_substituting_the_policy(monkeypatch):
    src = lab.research_sources
    policy, collector = "e" * 40, "f" * 40
    entry = dict(code=policy, entry_code=collector, status="pilot", entry="scripts/example.py")
    data = {"__main__": "1" * 64, "actor_vigil.neighbours": "2" * 64}
    snapshots = {policy: {"scripts/example.py": "old", "runtime/actor_vigil/neighbours.py": "policy"},
                 collector: {"scripts/example.py": "new", "runtime/actor_vigil/neighbours.py": "other"}}
    monkeypatch.setattr(src, "tree", snapshots.__getitem__)
    hashes = {"new": "1" * 64, "policy": "2" * 64, "old": "3" * 64, "other": "4" * 64}
    monkeypatch.setattr(src, "digests", lambda ids: {k: hashes[k] for k in ids})

    def check(**changes):
        return src.check({"x": dict(entry, **changes)}, {"x": {"source_sha256": data}}, {})

    assert check()["modules"] == 2
    for change in (dict(code=collector), dict(entry_code=policy), dict(status="panel"),
                   dict(entry="../bad.py"), dict(entry="scripts/absent.py")):
        with pytest.raises(ValueError):
            check(**change)


@pytest.mark.parametrize(("method", "panel"), [
    ("horizons", "channels"), ("intentions", "coordination"), ("overlap", "agents"), ("waiting", "inquiry"),
    ("findings", "inquiry"), ("findings", "professions"), ("waiting", "professions"), ("intentions", "professions"),
    ("later", "live"), ("availability", "sharing"), ("pauses", "verdict-minute"), ("whispers", "visits"),
])
def test_replay_uses_two_parents_and_named_method(method, panel, monkeypatch):
    registry = artifacts.read_json(lab.DOCS / "evidence.json")
    label = "vigil-findings" if method == "findings" and panel == "inquiry" else f"vigil-{method}-{panel}"
    scores = lab.vigil_results.archive_name(panel)
    configs = {k: artifacts.read_json(ROOT / k / "config.json") for k in (label, scores)}

    def origin(k):
        return artifacts.verify(ROOT / k)["source_manifest_sha256"]

    def check():
        lab.check_analysis(ROOT, registry, origin, configs, label)

    if method == "later":
        with pytest.raises(ValueError, match="cutoff blocks"):
            check()
        parent = "vigil-cutoff-" + panel
        configs[parent] = artifacts.read_json(ROOT / parent / "config.json")
        unchanged = artifacts.read_json

        def changed_cutoff(path, *args, **kwargs):
            value = unchanged(path, *args, **kwargs)
            if path == ROOT / parent / "blocks.json":
                value.pop(next(iter(value)))
            return value

        with monkeypatch.context() as patch:
            patch.setattr(artifacts, "read_json", changed_cutoff)
            with pytest.raises(ValueError, match="cutoff blocks"):
                check()
    check()
    for field, bad in [("study", "vigil.other.v1"), ("scores", "a" * 64), ("logs", "b" * 64),
                       ("panel", "missing"), ("prospective", not configs[label].get("prospective"))]:
        configs[label][field] = bad
        with pytest.raises(ValueError, match="design or parents"):
            check()
        configs[label] = artifacts.read_json(ROOT / label / "config.json")

    # Even a self-consistent manifest would not justify an extra conclusion.
    original = artifacts.read_json

    def alter_report(path, *args, **kwargs):
        result = original(path, *args, **kwargs)
        if path == ROOT / label / "report.json":
            result["fabricated"] = 1
        return result

    monkeypatch.setattr(artifacts, "read_json", alter_report)
    with pytest.raises(ValueError, match="did not reproduce"):
        check()


@pytest.mark.parametrize("label", ["misc", "vigil-horizons-unknown", "vigil-waiting-channels",
                                    "vigil-unknown-inquiry", "vigil-horizons-agents", "vigil-findings-inquiry",
                                    "vigil-findings-agents"])
def test_reject_unsupported_diagnostic_or_unknown_parent(label):
    registry = artifacts.read_json(lab.DOCS / "evidence.json")
    with pytest.raises(ValueError, match="archive name|missing parent|protocol"):
        lab.check_analysis(ROOT, registry, None, {}, label)


def test_contact_replication_requires_same_setup_and_distinct_room_logs(monkeypatch):
    first, second = "vigil-contact", "vigil-contact-repeat"
    configs = {name: artifacts.read_json(ROOT / name / "config.json") for name in (first, second)}
    lab.check_contacts(ROOT, configs)
    for other in (dict(seed=705), dict(cases=["standard"]), dict(profiles=configs[first]["profiles"] | {
            "companion": configs[first]["profiles"]["standard"]})):
        with pytest.raises(ValueError, match="Incomplete contact"):
            lab.check_contacts(ROOT, {first: configs[first], second: dict(configs[second], **other)})
    report = artifacts.read_json(ROOT / first / "report.json")
    monkeypatch.setattr(artifacts, "read_json", lambda path: report)
    with pytest.raises(ValueError, match="Reused native logs"):
        lab.check_contacts(ROOT, configs)


@pytest.mark.parametrize("case", ["wrong_rooms", "guest_count", "guest_errors", "missing", "extra", "helper",
                                  "seed", "log", "source", "clock", "profiles", "private", "authority",
                                  "control", "short", "same", "inside", "wrong_effect", "wrong_draw",
                                  "missing_arrival", "text", "coerced", "runtime", "setting"])
def test_separate_home_game_rollup_binds_source_counters_and_case_ids(case):
    from vigil_practice import SOURCES

    helpers = {m.__name__: "b"*64 for m in SOURCES}
    config = dict(study="vigil.practice.v1", runtime="0.8.0+vigil.11",
                  helpers=helpers, seats=4, channels="personal", runner="c"*64, timeout_seconds=420,
                  build=dict(assembly="d"*64, executable="e"*64), profiles=["3"*64, "4"*64, "5"*64],
                  source="1"*64, cases=dict(mill=["street", "mill", 2632]), controls=["6"*64, "7"*64, "8"*64])
    mill = dict(accepted=1, answers=0, first_replied=False, local_effects=["at_place"], delay_s=.8, contact_px=7,
                start_px=320, caller_px=32, volunteer_px=31)
    report = dict(config_sha256=artifacts.digest(config), logs_sha256="2"*64, checks=dict(mill=mill),
                  totals=dict(rooms=1, guests=4, guest_errors=0, affected_rooms=0, authority_errors=0))
    manifest = dict(source_sha256={"__main__": config["runner"], **helpers})
    lab.check_practice(config, report, manifest)
    change = {
        "wrong_rooms": (report["totals"], "rooms", True), "guest_count": (report["totals"], "guests", 3),
        "guest_errors": (report["totals"], "guest_errors", 1), "missing": (report, "checks", {}),
        "extra": (report["checks"], "secret", {}), "helper": (helpers, "vigil_play_stats", "d"*64),
        "seed": (config["cases"], "mill", ["street", "mill", 2602]), "log": (report, "logs_sha256", "hidden"),
        "source": (config, "source", "path"), "clock": (config, "timeout_seconds", 421),
        "profiles": (config, "profiles", []), "private": (report, "private", "secret"),
        "authority": (report["totals"], "authority_errors", False),
        "control": (config, "controls", ["6"*64, "7"*64, "mistake"]),
        "short": (config, "controls", []), "same": (config, "controls", config["profiles"]),
        "inside": (mill, "name", "secret"), "wrong_effect": (mill, "local_effects", ["walked"]),
        "wrong_draw": (config["cases"], "mill", ["street", "mill", 2602]),
        "missing_arrival": (mill, "volunteer_px", 41), "text": (mill, "delay_s", "secret"),
        "coerced": (mill, "accepted", True), "runtime": (config, "runtime", "private"),
        "setting": (config, "private", "unwanted"),
    }
    doc, key, value = change[case]
    doc[key] = value
    if case != "seed":
        report["config_sha256"] = artifacts.digest(config)
    with pytest.raises(ValueError):
        lab.check_practice(config, report, manifest)
