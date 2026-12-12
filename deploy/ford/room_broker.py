#!/usr/bin/env python3
"""Allocate isolated Ford servers and exchange one-use admission tickets on loopback."""
import hashlib
import hmac
import json
import os
from pathlib import Path
import re
import secrets
import signal
import subprocess
import threading
import time
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit

VERSION = 4
ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
CODE = re.compile(r"^[A-Z2-9]{6}$")
GRACE = 45
TICKET_TTL = 35


class Failure(Exception):
    def __init__(self, code, message):
        self.code, self.message = code, message


def reject(code, message):
    raise Failure(code, message)


def digest(value):
    return hashlib.sha256(value.encode("utf-8")).digest()


def label(data, field, limit):
    value = data.get(field)
    if not isinstance(value, str) or not value.strip() or any(not c.isprintable() for c in value):
        reject(400, "Некорректное имя")
    value = value.strip()
    if len(value) > limit or len(value.encode("utf-8")) > limit * 4:
        reject(400, "Слишком длинное имя")
    return value


@dataclass
class Seat:
    number: int
    name: str
    resume_hash: bytes
    expires: float
    ticket_hash: bytes = b""
    ticket_until: float = 0
    online: bool = False
    generation: int = 0


@dataclass
class Room:
    code: str
    name: str
    capacity: int
    port: int
    secret: str
    made: float
    process: object
    alive: float
    ready: bool = False
    started: bool = False
    seats: dict = field(default_factory=dict)
    retired: set = field(default_factory=set)
    expired: dict = field(default_factory=dict)
    empty_since: float = 0

    def public(self):
        return dict(code=self.code, name=self.name, capacity=self.capacity, players=len(self.seats),
                    ready=self.ready, started=self.started)


class Broker:
    def __init__(self, executable, public_host, callback, first_port, max_rooms, log_dir,
                 launch=subprocess.Popen, clock=time.monotonic):
        if not 1 <= max_rooms <= 64 or not 0 < first_port <= 65536 - max_rooms:
            raise ValueError("Invalid Ford UDP port range")
        self.exe, self.host, self.callback = executable, public_host, callback
        self.ports = range(first_port, first_port + max_rooms)
        self.logs = Path(log_dir)
        self.launch, self.now = launch, clock
        self.rooms, self.rate = {}, {}
        self.lock = threading.RLock()
        self.stopping = []

    def limit(self, remote, creation):
        now = self.now()
        key = (remote, creation)
        start, count = self.rate.get(key, (now, 0))
        if now - start >= 60:
            start, count = now, 0
        if count >= (6 if creation else 120):
            reject(429, "Слишком много запросов, попробуйте позже")
        self.rate[key] = start, count + 1

    def issue(self, room, seat, resume=""):
        token = secrets.token_urlsafe(32)
        seat.ticket_hash = digest(token)
        seat.ticket_until = self.now() + TICKET_TTL
        return dict(code=room.code, host=self.host, port=room.port, peer=seat.number,
                    ticket=token, resumeToken=resume, ready=room.ready, protocol=VERSION,
                    secure=bool(os.getenv("FORD_DTLS_CERT")), serverName=os.getenv("FORD_DTLS_NAME", "ford.actor"))

    def join(self, room, name):
        if room.started:
            reject(409, "Дозор уже начался")
        peer = next((n for n in range(1, room.capacity + 1) if n not in room.seats and n not in room.retired and n not in room.expired), None)
        if peer is None:
            reject(409, "В комнате нет мест")
        resume = secrets.token_urlsafe(32)
        seat = Seat(peer, name, digest(resume), self.now() + GRACE)
        room.seats[peer] = seat
        room.empty_since = 0
        return self.issue(room, seat, resume)

    def create(self, data):
        player = label(data, "playerName", 18)
        name = label(data, "name", 32)
        capacity = data.get("capacity")
        if type(capacity) is not int or not 2 <= capacity <= 8:
            reject(400, "В комнате могут играть от 2 до 8 путников")
        taken = {r.port for r in self.rooms.values()} | {r.port for r, _ in self.stopping}
        port = next((p for p in self.ports if p not in taken), None)
        if port is None:
            reject(503, "Все комнаты сейчас заняты")
        code = "".join(secrets.choice(ALPHABET) for _ in range(6))
        while code in self.rooms:
            code = "".join(secrets.choice(ALPHABET) for _ in range(6))
        secret = secrets.token_hex(32)
        self.logs.mkdir(parents=True, exist_ok=True)
        logpath = self.logs / (code + "-" + str(int(time.time())) + ".log")
        args = [self.exe, "-batchmode", "-nographics", "-logFile", str(logpath),
                "--ford-server", "--ford-code", code, "--ford-port", str(port),
                "--ford-capacity", str(capacity)]
        if self.host == "127.0.0.1" and os.getenv("FORD_LOOPBACK_ONLY") == "1" and os.getenv("FORD_QUIET") == "1":
            args.append("-disableaudio")
        env = dict(os.environ, FORD_WORKER_KEY=secret, FORD_CALLBACK=self.callback + "/internal/" + code)
        try:
            proc = self.launch(args, env=env, cwd=str(Path(self.exe).resolve().parent),
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL)
        except OSError:
            reject(503, "Не удалось открыть деревню")
        now = self.now()
        room = self.rooms[code] = Room(code, name, capacity, port, secret, now, proc, now)
        return self.join(room, player)

    def find_seat(self, room, data):
        token = data.get("resumeToken")
        if not isinstance(token, str) or not 32 <= len(token) <= 128:
            reject(403, "Время возвращения истекло")
        identity = digest(token)
        for seat in room.seats.values():
            if hmac.compare_digest(identity, seat.resume_hash) and (seat.online or self.now() < seat.expires):
                return seat
        reject(403, "Время возвращения истекло")

    def expire(self, room, seat):
        room.expired[seat.number] = seat.generation
        if room.started:
            room.retired.add(seat.number)
        del room.seats[seat.number]

    def worker(self, room, method, data):
        now = self.now()
        if method == "redeem":
            ticket = data.get("ticket")
            if not isinstance(ticket, str) or not 32 <= len(ticket) <= 128:
                reject(403, "Недействительный билет")
            hashed = digest(ticket)
            for seat in room.seats.values():
                if seat.ticket_until >= now and hmac.compare_digest(seat.ticket_hash, hashed):
                    seat.ticket_hash = b""
                    seat.online = True
                    seat.expires = now + GRACE
                    seat.generation += 1
                    return dict(peer=seat.number, name=seat.name, generation=seat.generation)
            reject(403, "Билет истёк или уже использован")
        if method != "beat":
            reject(404, "Нет такого действия")
        room.alive = now
        room.ready = True
        room.started = bool(data.get("started"))
        if not room.started:
            room.retired.clear()
        present = {v.get("peer"): v.get("generation") for v in data.get("seats", []) if isinstance(v, dict)}
        for seat in room.seats.values():
            if present.get(seat.number) == seat.generation and seat.generation:
                seat.online = True
                seat.expires = now + GRACE
            elif seat.online:
                seat.online = False
                seat.expires = now + GRACE
        for entry in data.get("ack", []):
            if isinstance(entry, dict) and room.expired.get(entry.get("peer")) == entry.get("generation"):
                room.expired.pop(entry.get("peer"), None)
        return dict(expired=[dict(peer=n, generation=g) for n, g in room.expired.items()])

    def route(self, verb, path, data, remote, auth):
        parts = [p for p in path.split("/") if p]
        with self.lock:
            if verb == "GET" and parts == ["health"]:
                return dict(status="ok", rooms=len(self.rooms), limit=len(self.ports), protocol=VERSION)
            if verb == "GET" and parts == ["rooms"]:
                return dict(rooms=[r.public() for r in self.rooms.values()], protocol=VERSION)
            if len(parts) >= 2 and not CODE.fullmatch(parts[1]):
                reject(404, "Комната не найдена")
            if parts[:1] == ["internal"] and len(parts) == 3 and verb == "POST":
                r = self.rooms.get(parts[1])
                if remote not in ("127.0.0.1", "::1") or r is None or not hmac.compare_digest(auth, "Bearer " + r.secret):
                    reject(403, "Нет доступа")
                return self.worker(r, parts[2], data)
            if not parts or parts[0] != "rooms":
                reject(404, "Комната не найдена")
            if verb == "POST":
                if data.get("protocol") != VERSION:
                    reject(409, "Обновите версию игры")
                self.limit(remote, len(parts) == 1)
            if parts == ["rooms"] and verb == "POST":
                return self.create(data)
            r = self.rooms.get(parts[1]) if len(parts) >= 2 else None
            if r is None:
                reject(404, "Комната закрылась")
            if len(parts) == 2 and verb == "GET":
                return r.public()
            if verb == "POST" and len(parts) == 3:
                if parts[2] == "join":
                    return self.join(r, label(data, "playerName", 18))
                if parts[2] in ("resume", "leave"):
                    seat = self.find_seat(r, data)
                    if parts[2] == "resume":
                        return self.issue(r, seat)
                    self.expire(r, seat)
                    return {}
            reject(404, "Нет такого действия")

    def sweep(self):
        with self.lock:
            now = self.now()
            self.rate = {k: v for k, v in self.rate.items() if now-v[0] < 60}
            for r in list(self.rooms.values()):
                for seat in list(r.seats.values()):
                    if not seat.online and now >= seat.expires:
                        self.expire(r, seat)
                if not r.seats and not r.empty_since:
                    r.empty_since = now
                if (r.process.poll() is not None or now-r.alive > (18 if r.ready else 65)
                        or r.empty_since and now-r.empty_since > 4):
                    del self.rooms[r.code]
                    if r.process.poll() is None:
                        r.process.terminate()
                        self.stopping.append((r, now))
            keep = []
            for r, since in self.stopping:
                if r.process.poll() is None:
                    if now-since > 5:
                        r.process.kill()
                    keep.append((r, since))
            self.stopping = keep

    def close(self):
        with self.lock:
            processes = [r.process for r in self.rooms.values()] + [r.process for r, _ in self.stopping]
            for proc in processes:
                if proc.poll() is None:
                    proc.terminate()
            for proc in processes:
                try:
                    proc.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait(timeout=3)


class Handler(BaseHTTPRequestHandler):
    server_version = "FordRooms/1"

    def log_message(self, *args):
        pass  # Never log credentials, ticket bodies or player names.

    def dispatch(self):
        try:
            self.connection.settimeout(4)
            n = int(self.headers.get("Content-Length", 0))
            if n < 0 or n > 8192:
                reject(413, "Слишком длинный запрос")
            data = json.loads(self.rfile.read(n)) if n else {}
            if not isinstance(data, dict):
                reject(400, "Некорректный запрос")
            path = urlsplit(self.path).path
            remote = self.client_address[0]
            if remote in ("127.0.0.1", "::1") and not path.startswith("/internal/"):
                # The trusted local nginx overwrites X-Real-IP.
                remote = self.headers.get("X-Real-IP", remote)
            body = self.server.broker.route(self.command, path, data, remote, self.headers.get("Authorization", ""))
            status = 200
        except Failure as error:
            status, body = error.code, {"error": error.message}
        except (ValueError, TypeError, OSError):
            status, body = 400, {"error": "Некорректный запрос"}
        raw = json.dumps(body, ensure_ascii=False, separators=(",", ":")).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        try:
            self.wfile.write(raw)
        except (BrokenPipeError, ConnectionResetError):
            pass

    do_GET = dispatch
    do_POST = dispatch


def main():
    port = int(os.getenv("FORD_HTTP_PORT", "8790"))
    public_host = os.environ["FORD_PUBLIC_HOST"]
    if public_host not in ("localhost", "127.0.0.1", "::1"):
        for key in ("FORD_DTLS_CERT", "FORD_DTLS_KEY"):
            path = os.getenv(key)
            if not path or not os.access(path, os.R_OK):
                raise ValueError("Public Ford rooms require readable "+key)
    broker = Broker(os.environ["FORD_SERVER"], os.environ["FORD_PUBLIC_HOST"], f"http://127.0.0.1:{port}",
                    int(os.getenv("FORD_FIRST_PORT", "7790")), int(os.getenv("FORD_MAX_ROOMS", "5")),
                    os.getenv("FORD_LOG_DIR", "/var/log/ford-rooms"))
    server = ThreadingHTTPServer((os.getenv("FORD_BIND", "127.0.0.1"), port), Handler)
    server.broker = broker
    server.timeout = .4
    stopping = threading.Event()
    for sig in (signal.SIGINT, signal.SIGTERM):
        signal.signal(sig, lambda *_: stopping.set())
    try:
        while not stopping.is_set():
            server.handle_request()
            broker.sweep()
    finally:
        server.server_close()
        broker.close()


if __name__ == "__main__":
    main()
