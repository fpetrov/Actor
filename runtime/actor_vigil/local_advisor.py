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


async def launch(path):
    return await asyncio.create_subprocess_exec(
        sys.executable, "-I", "-m", "actor_vigil.local_worker", str(path),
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


class LocalAdvisor:
    """Run rules until ready, on errors, in emergencies and after the last choice."""

    def __init__(self, path):
        self.path = path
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
        self._pending = asyncio.create_task(self._exchange(cue, line))
        try:
            # The read belongs to the child, not to the decision deadline.
            # Late answers still consume input and must drain in order.
            return await asyncio.shield(self._pending)
        except asyncio.CancelledError:
            self.abandoned += 1
            raise

    async def _exchange(self, cue, line):
        start = time.monotonic()
        try:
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
