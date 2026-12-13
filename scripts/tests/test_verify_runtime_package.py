"""Offline retention checks; no dependency download or package execution."""
import hashlib
import importlib.util
from pathlib import Path
import tempfile
import unittest

SPEC=importlib.util.spec_from_file_location("verify_runtime_package",Path(__file__).resolve().parents[1]/"verify-runtime-package.py")
VERIFY=importlib.util.module_from_spec(SPEC);SPEC.loader.exec_module(VERIFY)


class RetainedWheelTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name);self.wheel=self.root/"actor_runtime-0.7.0-py3-none-any.whl"
        self.wheel.write_bytes(b"synthetic-wheel-bytes");self.digest=hashlib.sha256(self.wheel.read_bytes()).hexdigest()
        self.output=self.root/"retained"

    def test_exact_verified_bytes_survive_temporary_source_and_repeat_is_idempotent(self):
        retained=VERIFY.export_wheel(self.wheel,self.output,self.digest)
        self.assertEqual(retained.read_bytes(),self.wheel.read_bytes())
        self.assertEqual(VERIFY.export_wheel(self.wheel,self.output,self.digest),retained)
        self.wheel.unlink();self.assertEqual(hashlib.sha256(retained.read_bytes()).hexdigest(),self.digest)
        self.assertEqual([p.name for p in self.output.iterdir()],[retained.name])

    def test_source_change_or_existing_different_artifact_cannot_be_published_or_replaced(self):
        with self.assertRaises(VERIFY.VerificationError):VERIFY.export_wheel(self.wheel,self.output,"0"*64)
        self.assertFalse(self.output.exists())
        self.output.mkdir();target=self.output/self.wheel.name;target.write_bytes(b"prior-release-proof")
        with self.assertRaises(VERIFY.VerificationError):VERIFY.export_wheel(self.wheel,self.output,self.digest)
        self.assertEqual(target.read_bytes(),b"prior-release-proof")

    def test_symlink_artifact_is_never_accepted_even_when_its_bytes_match(self):
        self.output.mkdir();target=self.output/self.wheel.name;target.symlink_to(self.wheel)
        with self.assertRaises(VERIFY.VerificationError):VERIFY.export_wheel(self.wheel,self.output,self.digest)
        self.assertTrue(target.is_symlink());self.assertTrue(self.wheel.exists())


if __name__=="__main__":unittest.main()


def test_offline_fixtures_have_no_runtime_code_or_generated_imports(tmp_path):
    VERIFY.copy_fixtures(VERIFY.ROOT, tmp_path)
    assert not (tmp_path / "generated/python").exists()
    assert not any(path for path in (tmp_path / "runtime").rglob("*.py")
                   if not path.is_relative_to(tmp_path / "runtime/tests"))
    assert (tmp_path / "scripts/vigil_compare.py").is_file()
    assert (tmp_path / "runtime/actor_vigil/rules.json").is_file()
    assert (tmp_path / "experiments/vigil-language/test.tsv").is_file()
    assert (tmp_path / "docs/research/results/counsel-v1/manifest.json").is_file()
    assert not list(tmp_path.rglob("*.log"))


def test_crossing_needs_matching_game_path_authority_and_cleanup(tmp_path):
    import json
    import pytest

    game = dict(course="Bend-7b", docked=True, track=[[0, 0], [1, 0], [2, -1], [2, 0], [3, 0], [4, 0]])
    supervisor = dict(game="rill", brain="rill-pilot", state="completed", cleanup_complete=True)
    session = dict(game_id="rill", loaded_extensions=["actor.standard"], inboxes={}, errors=[],
                   session_id="one", commands_sent=5, observation_frames=6, command_result_rtt_ms=[1]*5)
    result = dict(status="completed", authoritative_terminal=True, reason="docked",
                  outcome=dict(docked=True), measured_tokens=0)

    def check():
        runtime = dict(runtime=dict(sessions=[session]), match=dict(passed=True, result=result))
        for file, payload in (("client", game), ("runtime", runtime), ("launch", supervisor)):
            (tmp_path / (file + ".json")).write_text(json.dumps(payload))
        return VERIFY.check_crossing(tmp_path, "Bend-7b")

    assert check() == "one"
    for source, key, value in ((game, "course", "Bend-7B"), (game, "track", []),
             (result, "authoritative_terminal", False), (supervisor, "cleanup_complete", False),
             (session, "command_result_rtt_ms", [1] * 4), (session, "inboxes", {"other": {}})):
        original = source[key]
        source[key] = value
        with pytest.raises(VERIFY.VerificationError):
            check()
        source[key] = original
    (tmp_path / "client.json").write_text("incomplete")
    with pytest.raises(VERIFY.VerificationError):
        VERIFY.check_crossing(tmp_path, "Bend-7b")
