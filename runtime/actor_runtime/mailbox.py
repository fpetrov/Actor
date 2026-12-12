"""Bounded reliable controls plus latest-value commands; never an action backlog."""

import asyncio
from collections import OrderedDict, deque

from .errors import ActorError


class OutboundMailbox:
    def __init__(self, control_capacity=32, command_capacity=32):
        self.controls = deque()
        self.commands = OrderedDict()
        self.control_capacity = control_capacity
        self.command_capacity = command_capacity
        self.ready = asyncio.Event()
        self.closed = False
        self.replaced = 0

    def put_control(self, value):
        if self.closed:
            return
        if len(self.controls) >= self.control_capacity:
            raise ActorError("BackpressureLimit", "Reliable control buffer is full")
        self.controls.append(value)
        self.ready.set()

    def put_latest(self, key, value):
        """Return the unsent value displaced by this update, if any."""
        if self.closed:
            return
        previous = None
        if key in self.commands:
            self.replaced += 1
            previous = self.commands[key]
            self.commands[key] = value
            self.commands.move_to_end(key)
        else:
            if len(self.commands) >= self.command_capacity:
                raise ActorError("BackpressureLimit", "Command target buffer is full")
            self.commands[key] = value
        self.ready.set()
        return previous

    def discard(self, value):
        """Withdraw this exact envelope if a stalled writer has not taken it."""
        for key, item in self.commands.items():
            if item is value:
                del self.commands[key]
                return True
        for index, item in enumerate(self.controls):
            if item is value:
                del self.controls[index]
                return True
        return False

    async def get(self, *, order_key=None):
        """Merge surviving command streams by issue order, keeping controls first.

        Latest replacements move to the end. Within each buffer the first
        command therefore also has the lowest surviving ID in that buffer.
        """
        while True:
            if self.controls:
                if order_key is not None and self.commands:
                    control = order_key(self.controls[0])
                    if control and order_key(next(iter(self.commands.values()))) < control:
                        return self.commands.popitem(last=False)[1]
                return self.controls.popleft()
            if self.commands:
                return self.commands.popitem(last=False)[1]
            if self.closed:
                return None
            self.ready.clear()
            await self.ready.wait()

    def close(self):
        self.closed = True
        self.controls.clear()
        self.commands.clear()
        self.ready.set()

    def finish(self):
        self.closed = True
        self.commands.clear()
        self.ready.set()

    def terminate(self, *messages):
        """Replace any backlog with bounded terminal controls, then finish."""
        self.controls.clear()
        self.commands.clear()
        self.closed = True
        self.controls.extend(messages[:self.control_capacity])
        self.ready.set()
