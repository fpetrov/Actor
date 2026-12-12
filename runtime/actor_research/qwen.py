"""Immutable public snapshot used by local choice experiments."""

from .artifacts import checksum

REVISION = "c1899de289a04d12100db370d81485cdf75e47ca"
REPO = "Qwen/Qwen3-0.6B"
FILES = {
    "LICENSE": (11343, "832dd9e00a68dd83b3c3fb9f5588dad7dcf337a0db50f7d9483f310cd292e92e"),
    "config.json": (726, "660db3b73d788119c04535e48cf9be5f55bc3100841a718637ae695b442f27dd"),
    "generation_config.json": (239, "2325da0f15bb848e018c5ae071b7943332e9f871d6b60e2ed22ca97d4cb993d2"),
    "merges.txt": (1671853, "8831e4f1a044471340f7c0a83d7bd71306a5b867e95fd870f74d0c5308a904d5"),
    "tokenizer_config.json": (9732, "d5d09f07b48c3086c508b30d1c9114bd1189145b74e982a265350c923acd8101"),
    "vocab.json": (2776833, "ca10d7e9fb3ed18575dd1e277a2579c16d108e32f27439684afa0e10b1440910"),
    "tokenizer.json": (11422654, "aeb13307a71acd8fe81861d94ad54ab689df773318809eed3cbe794b4492dae4"),
    "model.safetensors": (1503300328, "f47f71177f32bcd101b7573ec9171e6a57f4f4d31148d38e382306f42996874b"),
}


def verify(folder):
    if {p.name for p in folder.iterdir() if p.name != ".DS_Store"} != set(FILES):
        raise ValueError("Use a dedicated, complete local model directory")
    for name, (size, digest) in FILES.items():
        p = folder / name
        if p.is_symlink() or not p.is_file() or p.stat().st_size != size or checksum(p) != digest:
            raise ValueError(f"Inconsistent local {name}")
