"""One offline speech model shared by the local participants in a watch."""
from __future__ import annotations

import asyncio
import json
import os
from pathlib import Path

from .handbook import MEETING_LETTERS
from .local_advisor import environment

_model = None


def configured():
    global _model
    url = os.environ.get("VIGIL_CHAT_URL")
    legacy_url = os.environ.get("VIGIL_QWEN_URL")
    if _model is None and (url or legacy_url):
        _model = LlamaCouncilModel(url or legacy_url, "vigil-gemma" if url else "vigil-qwen")
    python = os.environ.get("VIGIL_CHAT_PYTHON")
    weights = os.environ.get("VIGIL_CHAT_WEIGHTS")
    if _model is None and python and weights:
        _model = CouncilModel(python, weights)
    return _model


class CouncilModel:
    budget = 5.0

    def __init__(self, python, weights):
        self.python, self.weights = python, weights
        self.start = None
        self.child = None
        self.failed = False
        self.lock = asyncio.Lock()
        self.turn = None
        self.next_turn = 0.

    @property
    def busy(self):
        return self.lock.locked() or (self.turn is not None and
                                      (not self.turn.done() or asyncio.get_running_loop().time() < self.next_turn))

    def start_turn(self, context, deadline):
        # Leave time for the last message to reach the other seats.
        loop = asyncio.get_running_loop()

        def allow_next(_):
            self.next_turn = loop.time() + .55

        self.turn = loop.create_task(self.ask(context, deadline))
        self.turn.add_done_callback(allow_next)
        return self.turn

    def prepare(self):
        if self.start is None:
            self.start = asyncio.get_running_loop().create_task(self._start())

    async def _start(self):
        worker = Path(__file__).with_name("council_worker.py")
        try:
            self.child = await asyncio.create_subprocess_exec(
                self.python, "-I", "-B", str(worker), self.weights, env=environment(),
                stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.DEVNULL, limit=8192)
            async with asyncio.timeout(20):
                if await self.child.stdout.readline() != b"ready\n":
                    self.failed = True
        except asyncio.CancelledError:
            self.stop()
            raise
        except (OSError, TimeoutError, ValueError):
            self.failed = True
        if self.failed:
            self.stop()

    def stop(self):
        if self.child and self.child.returncode is None:
            try:
                self.child.terminate()
            except ProcessLookupError:
                pass

    async def ask(self, context, deadline):
        self.prepare()
        await asyncio.shield(self.start)
        caller = asyncio.current_task()
        exchange = asyncio.create_task(self._exchange(context, deadline, caller))
        # Finish reading any request that has already started, even if the
        # author has left the council. The next seat must never get its answer.
        return await asyncio.shield(exchange)

    async def _exchange(self, context, deadline, caller):
        clock = asyncio.get_running_loop().time
        async with self.lock:
            if self.failed or caller.cancelling() or clock() >= deadline:
                return ""
            try:
                async with asyncio.timeout(8):
                    data = json.dumps(context, ensure_ascii=False).encode()
                    self.child.stdin.write(data + b"\n")
                    await self.child.stdin.drain()
                    response = json.loads(await self.child.stdout.readline())
                    if not isinstance(response, str):
                        raise ValueError("Invalid dialogue response")
                    if clock() < deadline and 0 < len(response) <= MEETING_LETTERS:
                        return response
            except asyncio.CancelledError:
                self.stop()
                raise
            except (OSError, TimeoutError, ValueError):
                self.failed = True
                self.stop()
        return ""


class LlamaCouncilModel:
    """Shared dialogue service over loopback. Each request has only one seat's context."""

    budget = 6.0
    failed = False

    def __init__(self, url, model="vigil-qwen"):
        from urllib.parse import urlsplit

        address = urlsplit(url)
        if (address.scheme != "http" or address.hostname != "127.0.0.1" or address.port is None
                or address.username or address.password or address.path not in ("", "/") or
                address.query or address.fragment):
            raise ValueError("Expected a loopback dialogue endpoint")
        self.port = address.port
        self.model = model

    def prepare(self):
        """The shared service loads its own weights before admitting seats."""

    def _request(self, method, route, body, timeout):
        from http.client import HTTPConnection, HTTPException

        connection = HTTPConnection("127.0.0.1", self.port, timeout=timeout)
        try:
            connection.request(method, route, body, {"Content-Type": "application/json"})
            reply = connection.getresponse()
            if reply.status != 200:
                return {}
            return json.loads(reply.read(32768))
        except (OSError, HTTPException, ValueError):
            return {}
        finally:
            connection.close()

    async def ready(self):
        answer = await asyncio.to_thread(self._request, "GET", "/health", None, 2.)
        return isinstance(answer, dict) and answer.get("status") == "ok"

    async def ask(self, context, deadline):
        from .council_worker import fit_reply, messages

        clock = asyncio.get_running_loop().time
        limit = deadline - clock()
        if limit <= 0:
            return ""
        dialogue = messages(context)
        payload = {
            "model": self.model, "messages": dialogue,
            "max_tokens": 40, "temperature": .28, "top_p": .9, "stream": False,
        }
        if self.model == "vigil-gemma":
            instructions, turn = dialogue
            payload["messages"] = [
                {"role": "user", "content": instructions["content"] + "\n\n" + turn["content"]},
            ]
        else:
            payload["chat_template_kwargs"] = {"enable_thinking": False}
        body = json.dumps(payload, ensure_ascii=False).encode()
        try:
            async with asyncio.timeout(limit):
                result = await asyncio.to_thread(self._request, "POST", "/v1/chat/completions", body, limit)
            text = result["choices"][0]["message"]["content"]
            return fit_reply(text, MEETING_LETTERS) if isinstance(text, str) and clock() < deadline else ""
        except (TimeoutError, KeyError, IndexError, TypeError):
            return ""
