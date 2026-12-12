"""Distribution and replay are separate claims about the same source run."""
import json

import pytest

from actor_research import artifacts
from actor_research.cli import main


def produce(path, *, observation="Лес", tally=1):
    run = artifacts.Run(path, {"seed": 42})
    with run.records("stream.jsonl") as sink:
        sink.write(artifacts.canonical({"seen": observation}) + "\n")
    artifacts.save(path / "progress.json", {"ticks": 90})
    run.finish({"count": tally}, [artifacts], timing={"seconds": 2})
    return path


def rewrite(path, doc, *, crlf=False):
    raw = json.dumps(doc, indent=2, sort_keys=True, ensure_ascii=False) + "\n"
    (path / "manifest.json").write_bytes((raw.replace("\n", "\r\n") if crlf else raw).encode())


def test_offline_release_chain_and_recovered_rows(tmp_path, capsys):
    src = produce(tmp_path / "input")
    assert (src / "stream.jsonl").read_bytes() == '{"seen":"Лес"}\n'.encode()
    mid, public = tmp_path / "with_timing", tmp_path / "public"
    main(["archive", str(src), "--output", str(mid), "--include", "profile.json",
          "--include", "progress.json"])
    main(["archive", str(mid), "--output", str(public), "--include", "progress.json"])
    main(["verify", str(public)])
    result = artifacts.verify(public)
    assert result["source_manifest_sha256"] == artifacts.checksum(src / "manifest.json")
    assert set(result["omitted_sha256"]) == {"profile.json", "stream.jsonl"}
    assert {p.name for p in public.iterdir()} == {"manifest.json", *result["files_sha256"]}
    main(["match", str(public), str(src), "--include", "progress.json", "--include", "stream.jsonl"])
    output = capsys.readouterr().out
    assert "Verified 3 files. Omitted 2." in output and "Matched 4 files" in output
    with pytest.raises(FileExistsError):
        artifacts.archive(src, public)
    with pytest.raises(ValueError, match="replay"):
        artifacts.match(public, mid, include=["stream.jsonl"])
    with pytest.raises(ValueError, match="replay"):
        artifacts.match(public, src, include=["missing"])
    same = produce(tmp_path / "different", observation="Река")
    assert artifacts.match(public, same) == 2
    with pytest.raises(ValueError, match="replay"):
        artifacts.match(public, same, include=["stream.jsonl"])
    with pytest.raises(ValueError, match="replay"):
        artifacts.match(public, produce(tmp_path / "unequal", tally=2))


@pytest.mark.parametrize("name", [
    ".", "..", "manifest.json", "dir/row", "d:\\dir", "x:stream", "a\0b", "a\nb", "a" * 256,
])
def test_invalid_paths_in_either_partition(tmp_path, name):
    src = produce(tmp_path / "input")
    doc = artifacts.archive(src, tmp_path / "out")
    for key in ("files_sha256", "omitted_sha256"):
        doc[key][name] = "1" * 64
        rewrite(tmp_path / "out", doc)
        with pytest.raises(ValueError, match="checksum record"):
            artifacts.verify(tmp_path / "out")
        doc[key].pop(name)


def test_omission_integrity_even_with_plausible_hashes(tmp_path):
    dst = tmp_path / "out"
    doc = artifacts.archive(produce(tmp_path / "src"), dst)
    doc["omitted_sha256"]["report.json"] = "a" * 64
    rewrite(dst, doc)
    with pytest.raises(ValueError, match="also be omitted"):
        artifacts.verify(dst)
    del doc["omitted_sha256"]["report.json"]
    doc["omitted_sha256"]["stream.jsonl"] = "e" * 64
    rewrite(dst, doc)
    with pytest.raises(ValueError, match="reconstruct"):
        artifacts.verify(dst)
    del doc["source_manifest_sha256"]
    rewrite(dst, doc)
    with pytest.raises(ValueError, match="reconstruct"):
        artifacts.verify(dst)


def test_old_windows_manifest_keeps_digest(tmp_path):
    src = produce(tmp_path / "src")
    doc = artifacts.verify(src)
    rewrite(src, dict(doc, system="Windows"), crlf=True)
    published = artifacts.archive(src, tmp_path / "out")
    assert published["source_manifest_sha256"] == artifacts.checksum(src / "manifest.json")


@pytest.mark.parametrize("name", ["manifest.json", "config.json", "stream.jsonl"])
def test_symlink_never_counts_as_a_checked_file(tmp_path, name):
    src = produce(tmp_path / "input")
    real = tmp_path / name
    (src / name).rename(real)
    try:
        (src / name).symlink_to(real)
    except OSError:
        pytest.skip("Cannot create links on this filesystem")
    with pytest.raises(ValueError):
        artifacts.verify(src)
