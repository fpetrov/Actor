"""Vigil adapter. Public knowledge is available without a client or inference provider."""

from importlib import resources

from actor_runtime.extensions import ExtensionPackage
from extensions.vigil.v1 import vigil_pb2 as pb

WATCH, NEARBY, WORK, COUNCIL = "vigil.watch", "vigil.nearby", "vigil.work", "vigil.council"
ACT, NAVIGATE, CHANGE = "vigil.act", "vigil.navigate", "vigil.change"
VOICE = "vigil.voice"


def extension_package() -> ExtensionPackage:
    data = resources.files("extensions.vigil.metadata")
    return ExtensionPackage.from_resources(
        data.joinpath("vigil.v1.json").read_bytes(), data.joinpath("vigil.v1.pb").read_bytes(),
        tuple(getattr(pb, name) for name in pb.DESCRIPTOR.message_types_by_name),
    )
