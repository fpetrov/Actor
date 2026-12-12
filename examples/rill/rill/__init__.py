"""An external game plugin. Nothing in actor_runtime imports this package."""
from actor_runtime.errors import ActorError
from actor_runtime.launching import GameLaunchProfile


GAME = "rill"
VERSION = "1.0.0"
BERTH = (4, 0)


def course(label):
    if label not in ("Bend-7b", "Bend-7B"):
        raise ActorError("room_invalid", "Choose Bend-7b or Bend-7B")
    return label


def arguments(*, room, endpoint, report, api_url, **_):
    if api_url:
        raise ActorError("lobby_not_used", "This simulator runs entirely on the local machine")
    return ["--course", course(room), "--endpoint", endpoint, "--report", str(report)]


def profile():
    return GameLaunchProfile(game_id=GAME, game_version=VERSION, match_policy="rill",
                             default_brain="rill-pilot", client_candidates=(),
                             client_arguments=arguments, normalize_room=course)
