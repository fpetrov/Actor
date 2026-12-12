"""A one-owner observation stream for callback-driven environments."""
from __future__ import annotations

import asyncio
from dataclasses import replace

from .port import Frame


class FrameStream:
    """Store only the latest immutable view and wake every waiting consumer.

    Use one stream per owner and episode. Publish on the reading event
    loop. A producer on another thread must use loop.call_soon_threadsafe.
    Sequence gaps are allowed. Critical events must remain visible in the
    projection until they have been handled.
    """

    def __init__(self, initial: Frame):
        if not isinstance(initial, Frame):
            raise ValueError("A stream requires an initial frame")
        self._current = initial
        self._changed = asyncio.Event()

    def read(self) -> Frame:
        return self._current

    def _check(self, frame):
        if not isinstance(frame, Frame) or frame.boundary[:2] != self._current.boundary[:2]:
            raise ValueError("Different owner or episode")

    def publish(self, frame: Frame) -> None:
        self._check(frame)
        if self._current.status != "playing" or frame.sequence <= self._current.sequence:
            raise ValueError("Closed stream or non-advancing frame")
        previous, self._changed = self._changed, asyncio.Event()
        self._current = frame
        previous.set()

    def truncate(self) -> None:
        """Wake listeners on an external cutoff without inventing a result."""
        if self._current.status == "playing":
            self.publish(replace(self._current, status="truncated", legal=(),
                                 sequence=self._current.sequence + 1))

    async def wait_newer(self, after: Frame) -> Frame:
        self._check(after)
        if after.sequence > self._current.sequence:
            raise ValueError("Cannot wait from a future sequence")
        if after.sequence == self._current.sequence:
            if self._current.status != "playing":
                raise ValueError("No later observation after the stream closed")
            await self._changed.wait()
        return self._current
