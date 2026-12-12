from .protocol import StreamFramer
from .constants import FRONT, BACK, SIDES


class Event:
    __slots__ = ("side", "kind", "weft", "cells")

    def __init__(self, side, kind, weft, cells=b""):
        self.side = side
        self.kind = kind
        self.weft = weft
        self.cells = cells

    def __repr__(self):
        return "Event(side=%s, kind=%s, weft=%d)" % (
            self.side, self.kind, self.weft)


class ChannelState:
    __slots__ = ("framer", "grid", "sealed", "seal_weft", "seal_count",
                 "junction_wefts", "ack_wefts", "duplicate_ack_count",
                 "duplicate_end_count", "events")

    def __init__(self):
        self.framer = StreamFramer()
        self.grid = {}
        self.sealed = False
        self.seal_weft = None
        self.seal_count = 0
        self.junction_wefts = []
        self.ack_wefts = set()
        self.duplicate_ack_count = 0
        self.duplicate_end_count = 0
        self.events = []

    def snapshot(self, side):
        from .viewer import SideView
        return SideView(side, dict(self.grid), self.sealed, self.seal_weft,
                        list(self.junction_wefts), self.seal_count,
                        self.duplicate_ack_count, self.duplicate_end_count,
                        len(self.events))


class InspectionConsole:
    """Two-channel double-sided tape console with strictly isolated state."""

    def __init__(self):
        self._channels = {FRONT: ChannelState(), BACK: ChannelState()}
        self.events = []

    def feed(self, side, data):
        if side not in SIDES:
            raise ValueError("unknown side: %r" % (side,))
        ch = self._channels[side]
        produced = []
        for frame in ch.framer.feed(data):
            event = self._apply(side, ch, frame)
            if event is not None:
                ch.events.append(event)
                self.events.append(event)
                produced.append(event)
        return produced

    def _apply(self, side, ch, frame):
        if frame.is_ack:
            if frame.weft in ch.ack_wefts:
                ch.duplicate_ack_count += 1
            else:
                ch.ack_wefts.add(frame.weft)
            return None
        if frame.is_junction:
            if frame.weft not in ch.junction_wefts:
                ch.junction_wefts.append(frame.weft)
                ch.junction_wefts.sort()
        # Data rows arriving out of order (even after an earlier END frame)
        # still belong to the same tape; record them before deciding whether
        # this frame is the seal.
        data_event = None
        if frame.cells:
            if frame.weft not in ch.grid:
                ch.grid[frame.weft] = frame.cells
                if not ch.sealed:
                    data_event = Event(side, "weft", frame.weft, frame.cells)
        if frame.is_end:
            if ch.sealed:
                # Replayed confirmations must never re-open a finished tape
                # and must never emit a second seal event.
                ch.duplicate_end_count += 1
                return data_event
            ch.sealed = True
            ch.seal_weft = frame.weft
            ch.seal_count = 1
            return Event(side, "seal", frame.weft)
        return data_event

    def side_view(self, side):
        return self._channels[side].snapshot(side)

    def is_sealed(self, side):
        return self._channels[side].sealed

    def seal_weft(self, side):
        return self._channels[side].seal_weft

    def junction_wefts(self, side):
        return list(self._channels[side].junction_wefts)

    def grid(self, side, nrows):
        return [self._channels[side].grid.get(i, b"") for i in range(nrows)]

    def seal_events(self):
        return [e for e in self.events if e.kind == "seal"]
