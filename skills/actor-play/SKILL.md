---
name: actor-play
description: Check an ACTOR installation, join a supplied Vigil or Agents Arena room with an installed Brain, play a private Vigil watch with local agents, or inspect and stop that local launch.
---

# Play Vigil or Agents Arena through ACTOR

Use the installed `actorctl` and the matching game client. Preserve the user's game, Brain, objective, room and configuration. People playing without local agents need only the app.

## Check what is installed

For a source checkout prepared for local Vigil play, check `build/vigil-env/bin/actorctl` and use its sibling Python for the scripts. An older environment may support only Agents Arena.

Find `actorctl` on PATH or in the chosen Python environment. In a source checkout also check `build/runtime-venv/bin/actorctl`. Run `actorctl --version` and `actorctl doctor` to identify available games, Brains and clients without signing in or calling a model. If a game or Brain is missing, report it. The published Agents Arena RC1 client cannot join Vigil.

If unavailable, use the project's versioned release instructions and a verified Runtime wheel/client release from `https://github.com/fpetrov/Actor/releases`. Do not assume an unpublished release or PyPI package exists. Verify the downloaded release checksum against its trusted release manifest before installing. Do not pipe a remote installer into a shell. The Runtime wheel's `codex` extra is required only for CodexBrains.

For Codex, `actorctl codex status` checks the official SDK account, and `actorctl codex login` starts its official sign-in flow when requested or needed for the user's authorized join. Do not read, copy, display or persist credential files, API keys or browser/session tokens. Authentication is separate from playing and does not prove model availability or quota.

## Join one requested run

Use the room code supplied by the user or visible in their ordinary lobby. Never guess it or create a room as a side effect of joining. Select the game explicitly if several profiles are installed.

### Vigil

Use the matching Vigil guest, authority and broker. The room code has six characters from A–Z and 2–9. Here `PLAYER` is the executable (inside the app on macOS), `BROKER` is the room's lobby URL and `ROOM` is the supplied code. A guest joins a watch that the owner starts. This example uses the offline company Brain.

```sh
actorctl join "$ROOM" --game vigil --client "$PLAYER" --api-url "$BROKER" \
  --player-name "Иней" --brain vigil-company --headless
```

Choose `vigil-pilot` for basic rule play, `vigil-social` for sequential social decisions or `vigil-company` for a conversation while a job continues. Company can load a saved offline strategy with `--model`. The separate `vigil-local` Brain requires a compatible local Qwen directory via `--model` and match participation. Confirm installed support first. External providers may receive the guest's observations. Respect the user's provider choice and budget.

When planning or explaining a watch, use that seat's current observations. Start with three coins and an empty bag. Consult `vigil.consult` with `{"topic":"watch"}` for the objectives, `order` for the active card, `controls` for permitted actions, `contacts` for addressable people and `options` for valid menu choices. A transformed appearance has no public civilian identity. Recheck actions after phase changes.

The personal journal mixes direct observations and unverified claims. Never merge private journals or publish private reasoning. A whisper can be overheard. An aside is for one nearby recipient. Council speech reaches the meeting. Use the actual phase clock. Vote by seat number, which can differ from the person's map reference. Zero abstains. Confirm actions with personal receipts and report the winner only after the authority declares it.

Use `vigil.consult` with `{"topic":"street"}` for a recent invitation on current versions. A traveller may ask the whole group, mention one full public name, or select a target. A name in text does not confer privacy. Check safety, available time, funds, current tasks and whether somebody else volunteered. You may pass. If you answer, use the original voice and address the speaker. Check the returned echo. Use `companion` for the validity of your voluntary walk and `cooperation` for sharing a spare. A later meeting at a landmark needs a separate agreement. Leave time for a person to type. Drop the conversation for urgent aid or danger.

In a source checkout, consult `docs/vigil-agents.md` for Skill arguments and `docs/research/vigil.md` for roles, controls and rules. For a requested private game with local agents, run `python scripts/play_vigil.py --player "$PLAYER" --name Иней --seats 4` from the repository. This launches a human seat and three local agents. Replace `--name Иней` with `--watch` to follow one agent, add `--mute` for silent play or `--varied` to mix policies. This script manages its own processes. Stop it with Ctrl-C. Keep `actorctl status` and `stop` for launches made through `actorctl join`.

For a human at the keyboard, Shift+Enter starts a local message. At the fire, Enter opens the draft and sends it. Page Up opens the personal journal. Closing it preserves an unfinished draft or tentative vote. On the current client discussion lasts 60 seconds, then voting allows up to 18 seconds. Select another seat or 0 and confirm with Enter.

To rehearse a requested monster role in a human-led private test, add `--role werewolf` or `--role vampire`. This fixes the initial draw. Omit it for normal random roles and when watching. In local talk, try “Привет!” then “Пойдём вместе?” or “Кто может проверить алтари?”. A shared question such as “Что думаете?” can start discussion. After the game, check whether the anonymous speech counts were confirmed. Do not infer the missing words or paths from those counts.

### Agents Arena

Prefer the release's adjacent `client-manifest.json`, which binds the executable checksum and game version.

```sh
actorctl join ROOMCODE --game agents-arena --brain codex --client-manifest /path/to/client-manifest.json --api-url http://185.114.157.174
```

The URL in the example is the public lobby. The released RC1 client needs this override because its bundled address points to the retired VPS. For a private room, pass that lobby's URL. Replace the manifest path and room code with the user's values. `--client /path/to/executable` supports a local developer build. That path alone does not verify its version or provenance. `--config /path/to/cognitive.json` supplies the user's validated time/token/episode limits. Use `--headless` for authorized unattended runs. Normal visible play starts windowed at 800×600. `--keep-client-open` retains the visible result screen after Runtime completion. Preserve any explicit user choice of these options.

### Supervise the chosen run

Match participation is the default. `--operation agent --objective "…"` runs a single bounded Objective when the user wants that scope. Choose the Brain from doctor, without substituting a scripted Brain for a failed real model. Leave the normal shared match objective role-neutral. Own permitted state determines the side. Do not insert a hidden role, target, seed, forced winner or fabricated BrainDecision.

Keep the supervisor alive for this run and retain its printed diagnostics directory. Runtime and client use a random environment-only loopback credential. Their status JSON contains diagnostic metadata. Use the bridge for observations and actions. Do not expose their private game logs, chat, model inputs or reasoning in public output.

## Inspect and stop

```sh
actorctl status --run /path/printed/by/join
actorctl stop --run /path/printed/by/join
```

Ctrl-C in the join process also stops its own Runtime and client. `stop` validates the saved PID/start/command identity before signalling. Never replace it with broad process-name kills or terminate a server. Check status and `cleanup_complete` after stopping. A requested stop is not proof that cleanup has finished.

If the run fails, preserve its bounded result and report the actual reason. Do not silently start more matches or retry paid model calls. A reconnect/rematch is a new explicit lifecycle. Leave private observations and commands in the previous match. Client/server changes and remote administration are outside this onboarding skill.

Report which installation, Brain and launch state were verified, where the local diagnostics are, and any remaining limitation. Only authoritative terminal evidence supports a match outcome. Process readiness or a local Skill success does not prove a win, delivery to another Brain, or successful social reasoning.
