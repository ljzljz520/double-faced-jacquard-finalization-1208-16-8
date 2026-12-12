import random

from .constants import FRONT, BACK


def cut_stream(stream, rng):
    """Cut a raw byte stream at arbitrary byte offsets (including offsets
    inside a frame's header, payload or CRC)."""
    cuts = {0, len(stream)}
    for _ in range(max(2, len(stream) // 6)):
        cuts.add(rng.randrange(len(stream) + 1))
    cuts = sorted(cuts)
    return [(cuts[i], cuts[i + 1], stream[cuts[i]:cuts[i + 1]])
            for i in range(len(cuts) - 1)
            if cuts[i + 1] > cuts[i]]


def _first_end_span(stream):
    # Walk length prefixes to locate the first END frame's byte span.
    from .protocol import HEADER, MIN_FRAME, MAGIC, FLAG_END
    pos = 0
    while pos < len(stream):
        assert stream[pos:pos + 2] == MAGIC
        _, _, flags, _, ncells = HEADER.unpack_from(stream, pos)
        start = pos
        pos += MIN_FRAME + ncells
        if flags & FLAG_END:
            return start, pos
    raise AssertionError("stream contains no END frame")


def interleave_schedule(front_stream, back_stream, seal_order, rng):
    """Return an ordered list of (side, chunk) byte chunks.

    Both streams are cut at arbitrary byte offsets. Non-sealing chunks are
    alternated; the chunk carrying the final byte of each END frame is
    released strictly in seal_order, so the second side cannot seal early
    no matter where a cut falls.
    """
    front_cuts = cut_stream(front_stream, rng)
    back_cuts = cut_stream(back_stream, rng)
    front_span = _first_end_span(front_stream)
    back_span = _first_end_span(back_stream)

    groups = {FRONT: {"pre": [], "seal": None, "post": []},
              BACK: {"pre": [], "seal": None, "post": []}}
    for side, cuts, span in (
            (FRONT, front_cuts, front_span),
            (BACK, back_cuts, back_span)):
        _, end_end = span
        for start, _, chunk in cuts:
            finish = start + len(chunk)
            if start < end_end <= finish:
                groups[side]["seal"] = chunk
            elif finish <= end_end:
                groups[side]["pre"].append(chunk)
            else:
                groups[side]["post"].append(chunk)
        assert groups[side]["seal"] is not None

    schedule = []
    pre = {FRONT: list(groups[FRONT]["pre"]),
           BACK: list(groups[BACK]["pre"])}
    turn = FRONT
    while pre[FRONT] or pre[BACK]:
        if pre[turn]:
            schedule.append((turn, pre[turn].pop(0)))
        turn = BACK if turn == FRONT else FRONT

    for side in seal_order:
        schedule.append((side, groups[side]["seal"]))
    for side in (FRONT, BACK):
        for chunk in groups[side]["post"]:
            schedule.append((side, chunk))
    return schedule
