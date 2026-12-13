"""Guest-only launch profile. Creating or starting a watch is a separate operator action."""
import re
import sys

from actor_runtime.errors import ActorError
from actor_runtime.launching import GameLaunchProfile


def normalize_room(room: str) -> str:
    if not re.fullmatch(r"[a-zA-Z2-9]{6}", room):
        raise ActorError("room_invalid", "Use a six-character Vigil room code")
    return room.upper()


def arguments(*, room, player_name, endpoint, report, log, headless, api_url):
    room = normalize_room(room)
    if (not 1 <= len(player_name) <= 18 or player_name.strip() != player_name
            or not player_name.isprintable() or player_name.startswith("-")):
        raise ActorError("player_name_invalid", "Use 1–18 printable characters for a Vigil name")
    args = ["--ford-join", room, "--ford-name", player_name,
            "--control-mode", "actor", "--actor-endpoint", endpoint, "-logFile", str(log)]
    if headless:
        args += ["-batchmode", "-nographics", "-disableaudio"]
    if api_url:
        args += ["--ford-api", api_url]
    return args


def game_profile():
    # The first path on each platform is the Unity menu's output. Keep
    # older local layouts as fallbacks without requiring a second install.
    mac = ("build/ford-flat/Vigil.app/Contents/MacOS/Vigil", "build/vigil/Vigil.app/Contents/MacOS/Vigil",
           "/Applications/Vigil.app/Contents/MacOS/Vigil")
    windows = ("build/ford-windows/Vigil.exe", "build/vigil/Vigil.exe")
    local = {"win32": windows, "darwin": mac}.get(sys.platform, mac + windows)
    return GameLaunchProfile(game_id="vigil", game_version="0.14.0", match_policy="vigil",
        default_brain="vigil-pilot", client_arguments=arguments, normalize_room=normalize_room,
        client_candidates=local)
