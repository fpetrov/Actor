#!/usr/bin/env python3
"""Verify native room creation, guest admission and a server-managed agent."""
import argparse
import asyncio
import hashlib
import http.client
import json
import os
from pathlib import Path
import secrets
import ssl
from urllib.parse import urlsplit

from actor_runtime.extensions import ExtensionRegistry
from actor_runtime.server import RuntimeServer

from vigil_room import join_guest, stop, wait_watch


def request(api, endpoint, fingerprint, body=None):
    address = urlsplit(api)
    if address.scheme == "https":
        tls = ssl._create_unverified_context()
        connection = http.client.HTTPSConnection(address.hostname, address.port, context=tls, timeout=8)
        connection.connect()
        actual = hashlib.sha256(connection.sock.getpeercert(binary_form=True)).hexdigest()
        if actual != fingerprint.lower():
            connection.close()
            raise RuntimeError("Room server TLS fingerprint differs")
    else:
        if address.scheme != "http" or address.hostname != "127.0.0.1":
            raise ValueError("Use HTTPS or loopback HTTP for the broker")
        connection = http.client.HTTPConnection(address.hostname, address.port, timeout=8)
    try:
        connection.request("POST" if body is not None else "GET", address.path.rstrip("/") + endpoint,
                           json.dumps(body).encode() if body is not None else None,
                           {"Content-Type": "application/json"})
        response = connection.getresponse()
        return response.status, json.loads(response.read())
    finally:
        connection.close()


async def main(args):
    processes = []
    bridges = []
    path = None
    owner = None

    async def call(endpoint, body=None):
        return await asyncio.to_thread(request, args.api, endpoint, args.tls_sha256, body)

    async def launch(label, options, admission=None):
        token = secrets.token_urlsafe(36)
        runtime = RuntimeServer(ExtensionRegistry.discover(), token, port=0)
        bridges.append(runtime)
        await runtime.start()
        env = dict(os.environ, ACTOR_BRIDGE_TOKEN=token)
        if admission is not None:
            env["FORD_AGENT_ADMISSION"] = json.dumps(admission)
        child = await asyncio.create_subprocess_exec(
            str(args.player), "-batchmode", "-nographics", "-disableaudio", "-job-worker-count", "1",
            "-logFile", str(args.output / (label + ".log")), "--ford-api", args.api,
            "--control-mode", "actor", "--actor-endpoint", f"http://127.0.0.1:{runtime.port}",
            *options, env=env, stdin=asyncio.subprocess.DEVNULL,
            stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.DEVNULL,
        )
        processes.append(child)
        return await join_guest(runtime, child, len(processes))

    try:
        status, owner = await call("/rooms", {
            "protocol": 4, "capacity": 3, "name": "Vigil release check", "playerName": "Ян",
            "inviteOnly": True, "waitForFull": True,
        })
        if status != 200 or "code" not in owner:
            raise RuntimeError(f"Room creation failed with HTTP {status}")
        path = "/rooms/" + owner["code"]
        host = await launch("host", [], owner)
        await wait_watch(host, lambda view: view.host and view.players == 1)
        print("Host entered the lobby and waited for other players.", flush=True)
        guest = await launch("guest", ["--ford-join", owner["code"], "--ford-name", "Марта"])
        await wait_watch(host, lambda view: view.players == 2 and view.stamp.phase == "lobby")
        print("Guest entered by code. The lobby still waited for its last seat.", flush=True)
        change = {"protocol": 4, "resumeToken": owner["resumeToken"]}
        for _ in range(30):
            status, result = await call(path + "/add-agent", change)
            if status == 200:
                break
            if status != 403:
                raise RuntimeError(f"Adding an agent failed with HTTP {status}")
            await asyncio.sleep(.25)
        else:
            raise TimeoutError("Broker did not confirm lobby ownership")
        if result["agents"] != 1:
            raise RuntimeError("Broker did not reserve the agent seat")
        await asyncio.gather(*(wait_watch(seat, lambda view: view.stamp.phase == "day" and view.players == 3,
                                         timeout=55) for seat in (host, guest)))
        status, room = await call(path)
        if status != 200 or not room["started"] or room["agents"] != 1 or room["pendingAgents"] != 0:
            raise RuntimeError("The watch started without the expected agent")
        print("The server-managed agent joined through Runtime and the full room started.", flush=True)
    finally:
        if path is not None and owner is not None:
            try:
                await call(path + "/leave", {"protocol": 4, "resumeToken": owner["resumeToken"]})
            except (OSError, RuntimeError, ValueError):
                pass
        await asyncio.gather(*(stop(child) for child in processes), return_exceptions=True)
        await asyncio.gather(*(runtime.stop() for runtime in bridges))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--player", required=True, type=Path)
    parser.add_argument("--api", default="http://127.0.0.1:8790")
    parser.add_argument("--tls-sha256", default="")
    args = parser.parse_args()
    if args.api.startswith("https://") and len(args.tls_sha256) != 64:
        parser.error("HTTPS requires the known SHA-256 fingerprint of the broker certificate")
    args.output = args.output.resolve()
    args.output.mkdir(parents=True)
    args.player = args.player.resolve(strict=True)
    asyncio.run(main(args))
