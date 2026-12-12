from .constants import FRONT, BACK


class SideView:
    __slots__ = ("side", "rows", "sealed", "seal_weft", "junction_wefts",
                 "seal_count", "duplicate_ack_count", "duplicate_end_count",
                 "event_count")

    def __init__(self, side, rows, sealed, seal_weft, junction_wefts,
                 seal_count, duplicate_ack_count, duplicate_end_count,
                 event_count):
        self.side = side
        self.rows = rows
        self.sealed = sealed
        self.seal_weft = seal_weft
        self.junction_wefts = junction_wefts
        self.seal_count = seal_count
        self.duplicate_ack_count = duplicate_ack_count
        self.duplicate_end_count = duplicate_end_count
        self.event_count = event_count

    @property
    def max_weft(self):
        return max(self.rows) if self.rows else -1

    @property
    def finished_rows(self):
        return len(self.rows)

    def row(self, weft):
        return self.rows.get(weft, b"")

    def status_line(self):
        state = "SEALED" if self.sealed else "WEAVING"
        tail = " weft=%d" % self.seal_weft if self.sealed else ""
        return ("[%s] %s rows=%d junction=%s%s"
                % (self.side, state, self.finished_rows,
                   ",".join(map(str, self.junction_wefts)) or "-", tail))


class ConsoleViewer:
    """Read-only flip view; one side's sealed pattern never renders for the
    other side."""

    def __init__(self, console, showing=FRONT):
        self._console = console
        self.showing = showing

    def flip(self):
        self.showing = BACK if self.showing == FRONT else FRONT
        return self.showing

    def view(self):
        return self._console.side_view(self.showing)

    def view_side(self, side):
        return self._console.side_view(side)

    def progress_lines(self):
        return [self._console.side_view(FRONT).status_line(),
                self._console.side_view(BACK).status_line()]

    def render_grid(self, nrows):
        side = self.showing
        grid = self._console.grid(side, nrows)
        head = "side=%s %s" % (side, "SEALED"
                               if self._console.is_sealed(side) else "OPEN")
        lines = [head]
        for weft, cells in enumerate(grid):
            if cells:
                lines.append("%3d | %s" % (weft, cells.hex()))
            else:
                lines.append("%3d | (pending)" % weft)
        return "\n".join(lines)
