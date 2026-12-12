"""One optional pinned scorer, bounded by one match. No transport or roster access."""
from __future__ import annotations

import asyncio
import os
from pathlib import Path
import sys
import time

from actor_runtime.errors import ActorError
from actor_runtime.reactions import AdviceUsage
from .live import LiveSpeaker
from . import local_worker as wire


def folder(model):
    """Only inspect small metadata here. Hash all model bytes in the child."""
    from actor_research.qwen import FILES
    try:
        if not model:
            raise ValueError()
        path = Path(model).resolve(strict=True)
        if (not path.is_dir() or {p.name for p in path.iterdir() if p.name != ".DS_Store"} != set(FILES)
                or any((path / f).is_symlink() or not (path / f).is_file() or (path / f).stat().st_size != info[0]
                       for f, info in FILES.items())):
            raise ValueError()
    except (TypeError, ValueError, OSError, RuntimeError):
        raise ActorError("vigil_model_invalid", "Use the pinned local Qwen3-0.6B directory with --model") from None
    return path


def environment():
    system = ("PATH", "HOME", "LANG", "SYSTEMROOT", "SystemRoot", "TMPDIR", "TEMP", "TMP",
              "USER", "LOGNAME", "USERPROFILE", "LOCALAPPDATA", "APPDATA")
    return {**{k: os.environ[k] for k in system if k in os.environ},
            "OMP_NUM_THREADS": "2", "HF_HUB_OFFLINE": "1", "TRANSFORMERS_OFFLINE": "1",
            "HF_HUB_DISABLE_TELEMETRY": "1", "TOKENIZERS_PARALLELISM": "false"}


async def launch(path, *, seats=None):
    return await asyncio.create_subprocess_exec(
        sys.executable, "-I", "-m", "actor_vigil.local_worker", str(path),
        *([str(seats)] if seats is not None else []),
        env=environment(), stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.DEVNULL, limit=wire.MAX_LINE)


async def stop(process):
    """Give the worker EOF first. The controller bounds the entire close."""
    if process is None or process.returncode is not None:
        return
    try:
        process.stdin.close()
        await asyncio.wait_for(process.wait(), .65)
    except TimeoutError:
        try:
            process.terminate()
            await asyncio.wait_for(process.wait(), .65)
        except TimeoutError:
            # The child can exit between the timeout and the final signal.
            # The common finally block handles this race and reaps it.
            pass
        except ProcessLookupError:
            await process.wait()
    finally:
        if process.returncode is None:
            try:
                process.kill()
            except ProcessLookupError:
                pass
            await process.wait()


class SharedScorer:
    """One isolated read-only model process per local watch.

    Each advisor owns its conversation, deadline, usage and reply. Only the
    pipe and immutable model weights are shared. A framing error retires
    the whole pipe before another request can read it.
    """

    def __init__(self, path, seats):
        if type(seats) is not int or not 1 <= seats <= 8:
            raise ValueError("Supply the number of controlled players")
        self.path = folder(path)
        self.seats = seats
        self._issued = self.sent = self.completed = self.tokens = self.starts = 0
        self._child = self._boot = None
        self._lock = asyncio.Lock()
        self.failed = self.closed = False

    def advisor(self):
        if self._issued == self.seats or self.closed:
            raise ValueError("No more participants in this local watch")
        self._issued += 1
        return LocalAdvisor(self.path, shared=self)

    async def _start(self):
        try:
            async with asyncio.timeout(30):
                self.starts += 1
                self._child = await launch(self.path, seats=self.seats)
                reply = await self._child.stdout.readline()
                if reply not in (b"v2 mps\n", b"v2 cpu\n"):
                    raise ValueError("Unrecognised shared model")
                return reply[3:-1].decode("ascii")
        except Exception:
            self.failed = True
            await stop(self._child)
            return None

    async def connect(self):
        if self.closed or self.failed:
            raise RuntimeError("Local model unavailable")
        if self._boot is None:
            self._boot = asyncio.create_task(self._start())
        device = await asyncio.shield(self._boot)
        if not device or self.closed or self.failed:
            raise RuntimeError("Local model unavailable")
        return device

    async def exchange(self, cue, abandoned):
        line = wire.request(cue)
        async with self._lock:
            if abandoned():
                return None
            if self.failed or self.closed or self._child is None or self.sent >= self.seats * wire.CALLS:
                raise RuntimeError("Local model unavailable")
            try:
                async with asyncio.timeout(6):
                    self.sent += 1
                    tag = f"{self.sent} ".encode("ascii")
                    self._child.stdin.write(tag + line)
                    await self._child.stdin.drain()
                    reply = await self._child.stdout.readline()
                    if not reply.startswith(tag) or len(reply) > wire.MAX_LINE:
                        raise ValueError("Wrong local reply number")
                    answer = wire.response(cue, reply[len(tag):])
                    self.completed += 1
                    self.tokens += answer[1]
                    return answer
            except BaseException:
                self.failed = True
                await stop(self._child)
                raise

    async def close(self):
        if self.closed:
            return
        self.closed = True
        if self._boot is not None:
            self._boot.cancel()
            await asyncio.gather(self._boot, return_exceptions=True)
        await stop(self._child)


class LocalAdvisor:
    """Run rules until ready, on errors, in emergencies and after the last choice."""

    def __init__(self, path, *, shared=None):
        self.path = path
        self._shared = shared
        self.speaker = LiveSpeaker(self.ask, budget=wire.CALLS, timeout=.9)
        self._boot = self._pending = self._child = None
        self.closed = self.ready = False
        self.device = None
        self.remaining = self.ready_ms = self.requested = self.computed = 0
        self.tokens = self.abandoned = self.failures = 0
        self.seconds = 0.

    def prepare(self, remaining_tokens):
        self.remaining = remaining_tokens
        if not self.closed and self._boot is None and self.remaining >= wire.MAX_INPUT:
            self._boot = asyncio.create_task(self._start())

    async def _start(self):
        start = time.monotonic()
        try:
            if self._shared is not None:
                self.device = await self._shared.connect()
            else:
                async with asyncio.timeout(30):
                    self._child = await launch(self.path)
                    reply = await self._child.stdout.readline()
                    if reply not in (b"v1 mps\n", b"v1 cpu\n"):
                        raise ValueError("Unrecognised local model")
                    self.device = reply[3:-1].decode("ascii")
            self.ready_ms = max(1, round((time.monotonic() - start) * 1000))
            self.ready = not self.closed
        except Exception:
            self.failures += 1
            await stop(self._child)

    def _can_request(self):
        return (self.ready and not self.closed and self.requested < wire.CALLS
                and (self._shared is None or not (self._shared.failed or self._shared.closed))
                and self.remaining >= wire.MAX_INPUT and (self._pending is None or self._pending.done()))

    def __call__(self, frame, choice):
        # A completed last answer still belongs to its original listener.
        # When a cancelled read is draining or funds are insufficient, let
        # rules speak immediately without spending an opportunity on None.
        if not self.speaker.gate.active and not self._can_request():
            return None
        return self.speaker(frame, choice)

    async def ask(self, cue):
        if not self._can_request():
            return None
        line = wire.request(cue)
        self.requested += 1
        owner = asyncio.current_task()
        previous_abandoned = self.abandoned
        expires = time.monotonic() + self.speaker.gate.seconds

        def abandoned():
            return (self.closed or owner.cancelling() or self.abandoned != previous_abandoned
                    or time.monotonic() >= expires)

        self._pending = asyncio.create_task(self._exchange(cue, line, abandoned))
        failures = self.failures
        try:
            # The read belongs to the child, not to the decision deadline.
            # Late answers still consume input and must drain in order.
            reply = await asyncio.shield(self._pending)
            if reply is None and self.failures == failures:
                # The pipe became free after this deadline but before
                # the caller's cancellation callback ran.
                self.abandoned += 1
            return reply
        except asyncio.CancelledError:
            self.abandoned += 1
            raise

    async def _exchange(self, cue, line, abandoned):
        start = time.monotonic()
        try:
            if self._shared is not None:
                # Drop a queued turn on cancellation. If a request is
                # already on the pipe, drain and charge its reply instead.
                answer = await self._shared.exchange(cue, abandoned)
                if answer is None:
                    return None
                choice, tokens = answer
            else:
                async with asyncio.timeout(6):
                    self._child.stdin.write(line)
                    await self._child.stdin.drain()
                    choice, tokens = wire.response(cue, await self._child.stdout.readline())
            self.computed += 1
            self.tokens += tokens
            self.remaining = max(0, self.remaining - tokens)
            return choice
        except Exception:
            self.ready = False
            self.failures += 1
            await stop(self._child)
            return None
        finally:
            self.seconds += time.monotonic() - start

    def discard(self):
        self.speaker.discard()

    def usage(self):
        return AdviceUsage(requested=self.requested, computed=self.computed,
                           accepted=self.speaker.gate.metrics["accepted"], abandoned=self.abandoned,
                           failures=self.failures, input_tokens=self.tokens,
                           ready_ms=self.ready_ms, inference_ms=round(1000 * self.seconds))

    async def close(self):
        if self.closed:
            return
        self.closed, self.ready = True, False
        try:
            await self.speaker.close()
            if self._boot is not None:
                self._boot.cancel()
                await asyncio.gather(self._boot, return_exceptions=True)
            if self._pending is not None:
                done, _ = await asyncio.wait((self._pending,), timeout=1.6)
                if not done:
                    self.failures += 1
                    self._pending.cancel()
                await asyncio.gather(self._pending, return_exceptions=True)
        finally:
            await stop(self._child)
