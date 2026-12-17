# Ford village rooms

The Ford room broker allocates a separate Unity process and UDP port for each village. The production client uses `https://185.114.157.174/ford-api-v0144` for room discovery and one-use admission. During play it talks directly to its village over DTLS. The worker owns the clock and match state. The client receives movement through an unreliable sequenced channel. Gameplay commands and private state use reliable ordered messages.

## Server layout

Install the Linux Ford server build and `room_broker.py` under `/opt/actor/ford/current`. The service runs as the dedicated non-login user `ford-rooms`. systemd creates `/var/lib/ford-rooms` and `/var/log/ford-rooms` for that user. The broker needs Python 3.10 or later.

Configure `/etc/actor/ford-rooms.env` using the absolute path to the installed executable, the public address and two readable PEM files. The private key belongs on the server. Provision the HTTPS leaf fingerprint and the public DTLS trust anchor in the macOS client when rotating certificates.

| Setting | Production purpose |
| --- | --- |
| `FORD_SERVER` | Absolute path to the Unity Linux Ford executable |
| `FORD_PUBLIC_HOST` | UDP address advertised to clients, currently `185.114.157.174` |
| `FORD_DTLS_CERT`, `FORD_DTLS_KEY` | Server certificate and its private key |
| `FORD_DTLS_NAME` | Name on the UDP certificate, default `ford.actor` |
| `FORD_BIND`, `FORD_HTTP_PORT` | Private listener, defaults to `127.0.0.1:8790` |
| `FORD_FIRST_PORT`, `FORD_MAX_ROOMS` | Default pool of five UDP ports starting at 7790 |
| `FORD_LOG_DIR` | Per-room Unity logs, default `/var/log/ford-rooms` |

Use the supplied nginx HTTPS location and override the forwarded client IP with `$remote_addr`. The worker's `/internal` admission and heartbeat routes are local to the broker. Open the configured UDP range and HTTPS to players. Confirm service status with `systemctl status ford-rooms`. The public discovery routes are `GET /ford-api-v0144/health` and `GET /ford-api-v0144/rooms`. Each server logs its room code, selected UDP port and DTLS activation with `FORD_AUTHORITY`. Each client logs its seat and room code with `FORD_ADMITTED`.

Vigil with personal voice delivery uses room protocol 4. Upgrade the broker, worker and clients together. The broker rejects earlier clients before they obtain a room ticket. Controlled channel ablations work only with `FORD_LOOPBACK_ONLY=1`. Public rooms use all channels. See [spatial communication](../../docs/research/spatial.md).

## Room lifetime

A room holds 2–8 seats. The broker reserves a port before launching Unity and advertises readiness once its worker responds. A join returns a one-use, room-scoped admission ticket and a separate resume token. A broken connection gets a 45-second seat reservation. The client attempts to resume during that window, recovering its original identity. Explicit departure releases the reservation. During a started watch, the broker admits returning players and reserves vacated seat identities for the rest of that watch. The lowest connected human seat takes ownership after the previous owner disconnects.

A worker reports membership every two seconds. The broker retires a ready worker after 18 seconds without a heartbeat, or a still-starting one after 65 seconds. An empty room is cleaned up after its last reservation expires and four more seconds elapse. Restarting the service closes its in-memory rooms. Use a separate worker bundle, loopback HTTP port, UDP port pool and HTTPS path for a rolling release. Keep the old route and service active so rooms created by the previous release can finish. A room code belongs to its release.

## Agents in the native lobby

Vigil 0.14.4 opens the lobby when the client starts. On macOS and Windows, choose the number
of seats and agents, create a room and copy its six-character code. The first watch starts
when all seats are connected. Friends can join by code on macOS, Windows or Android.
Between rounds, the host can change the agent count and select **Новый дозор**. Other connected
players and agents keep their seats. Each watch starts with fresh roles and agent memory.

The public client connects to the hosted backend. The root [README](../../README.md#локальный-запуск-через-docker)
describes a separate Docker Compose stack for running the broker, game server and agent processes locally.

Install the repository's `runtime` package into a Python 3.12+ environment that the `ford-rooms`
user can execute. Set `FORD_AGENT_PYTHON` to its absolute `bin/python` path.
Set `FORD_AGENT_API=https://185.114.157.174/ford-api-v0144` in production, so the same TLS trust
and admission path are used as by ordinary clients. For a loopback-only room, the internal HTTP
base URL is the default. `FORD_MAX_AGENTS` caps concurrent agents across all rooms (default 4).
Each agent uses one headless Unity player and one local ACTOR runtime. The broker retains
the existing one-use admission and reconnect protocol. It stops agents after the last human
reservation is gone or when the room worker exits.

Hosted agents run GPT-6.1 Terra for field plans and votes. A field plan contains up to three goals chosen
from applicable Vigil skills. Runtime executes and validates the goals, then asks for a fresh plan when
the queue is exhausted, a step fails, the phase changes or an important private observation changes the
situation. A new direct sighting, nearby threat or patient can cancel an ongoing route. Urgent care
and immediate defence use built-in actions. Ordinary movement and routine speech leave the plan intact.
During a council, Gemma 3 writes brief replies from each seat's own context and Terra selects a valid ballot.

Install the runtime with its `codex` extra. Sign in to the chosen account as the service user
`ford-rooms` with the service HOME `/var/lib/ford-rooms`. Install the matching llama.cpp Linux CPU
binary and the [Gemma 3 4B IT Q4_K_M weights](https://huggingface.co/ggml-org/gemma-3-4b-it-GGUF). Start llama.cpp on loopback with the alias `vigil-gemma`. Set `FORD_AGENT_CHAT_URL` to its loopback URL.
A new agent checks the Codex account and model service health before joining.
Set `FORD_AGENT_TERRA_BALLOT=0` for provider-free transport tests. This disables both Terra stages.

The macOS and Windows clients host rooms and add agents. Android players can join an existing room by code. The phone client cannot start a room or manage its agents. Players need the same release and the room code.

## Verification

Run `python3 -m unittest discover -s deploy/ford -p 'test_*.py' -v` from the repository root. The suite covers concurrent room isolation and capacity, one-use tickets, reconnect identity, explicit leave and seat reuse, worker credentials, protocol checks, expiry, crashed worker cleanup and port reuse.

To check hidden roles, worktable contention and world-state recovery in Unity Play Mode, run this from the repository root with the project closed in other editors. The two Ford scenes exercise the real gameplay command dispatcher, per-player serializer and decoder with two local test seats. The runner writes one line per passed check to `checks.txt` and exits with a nonzero status on failure.

```sh
mkdir -p build/ford-online/projection
"/Applications/Unity/Hub/Editor/6000.6.4f1/Unity.app/Contents/MacOS/Unity" \
  -batchmode -projectPath "Agents Arena" -buildTarget StandaloneOSX -standaloneBuildSubtarget Player \
  -executeMethod Actor.Presentation.FordFlat.Editor.FordGuildVerification.Run \
  -fordOnlineProof "$PWD/build/ford-online/projection" \
  -logFile "$PWD/build/ford-online/projection/unity.log"
```

Build the player using `Actor.Presentation.FordFlat.Editor.FordFlatBuild.Build` and `-fordFlatPlayer <absolute path to app>`. Build the Linux worker with `-buildTarget StandaloneLinux64 -standaloneBuildSubtarget Player -executeMethod Actor.Presentation.FordFlat.Editor.FordOnlineBuild.LinuxServer -fordLinuxServer <absolute executable path>`. Both builds use the same Ford scene and protocol. Launch the worker through the broker, which supplies its room-specific arguments and executes it without a graphics device.

The native client verifier launches its own game instances and saves a receipt from each in a new directory. For an ordinary two-player public watch on macOS, run the following from the checkout. Set `--seats 8` to wait for eight participants. Use a separate output directory per run.

```sh
python3 scripts/verify-ford-room.py motion build/ford-online/sample \
  --player 'build/ford-flat/Vigil.app/Contents/MacOS/Vigil' \
  --api https://185.114.157.174/ford-api-v0144 --seconds 24 --draw
```

Use the `game` and `craft` scenarios on a separate QA broker with a separate UDP port pool. The game worker needs `--ford-scenario village --ford-game-server-proof <writable JSON path>`. The craft worker needs `--ford-craft-fixture`. Pass `--dtls-ca <public CA PEM>` when using a loopback admission proxy with a DTLS-enabled worker. The public worker launches with ordinary game rules. The verifier accepts either a native macOS executable or a Linux player. It reports local motion, confirmation times, authoritative corrections, snapshot spacing and application movement bytes. [Public VPS measurements and scenario coverage](../../docs/ford-multiplayer.md)

A 20-second-per-client transport run on an Apple M3 Pro used ten native Unity clients in simultaneous rooms of eight and two. Both workers used DTLS. The synthetic load included 512-byte world movement updates at a target 30 Hz and 1 KiB reliable updates at a target 5 Hz. The ten clients received 5,518 movement updates and 1,015 reliable updates, all belonging to the intended room. They observed 5,374 of 5,378 movement echoes by the end of their sampling windows. Per-client median application round trips were 16.3–17.3 ms and 95th percentiles were 32.8–33.7 ms over loopback. The worker processes peaked at 332 and 336 MiB resident memory. Average CPU was 6.0% and 7.2% of one core. These measurements cover the transport workload on the Mac. Measure Linux memory, frame timing and public-network RTT separately when setting deployment capacity.

A separate two-client native test disconnected a live DTLS connection and resumed the same seat. Both players continued exchanging movement and reliable messages after recovery.

With 25–45 ms of seeded delay in each direction, the loopback impairment test dropped 67 of 3,094 encrypted UDP datagrams. The two native clients stayed connected for the sampling period, received 103 and 96 reliable world updates, and kept world movement sequence order. Application round trips had medians of 86.7 and 87.2 ms and 95th percentiles of 100.9 and 103.6 ms. In a separate three-client run, the original owner left, the next connected seat started the watch, the third client saw it begin, and the broker closed the watch to new entrants.
