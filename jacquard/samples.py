import random

from .protocol import encode_frame
from .constants import FRONT, BACK


class PairSpec:
    __slots__ = ("pair_id", "nrows", "ncols", "junction_wefts",
                 "front_junction_positions", "back_junction_positions",
                 "seal_order", "replay_side", "front_end_weft",
                 "back_end_weft", "front_acks", "back_acks",
                 "front_pattern", "back_pattern", "front_stream",
                 "back_stream")

    def __init__(self, **kwargs):
        for key, value in kwargs.items():
            setattr(self, key, value)


def _row(rng, ncols):
    return bytes(rng.randrange(0, 256) for _ in range(ncols))


def _build_stream(rng, nrows, junction_set, end_weft, acks, pattern):
    order = list(range(nrows))
    rng.shuffle(order)
    frames = []
    for weft in order:
        frames.append(encode_frame(
            weft, pattern[weft],
            end=(weft == end_weft),
            junction=(weft in junction_set)))
    for weft in acks:
        frames.append(encode_frame(weft, ack=True))
    rng.shuffle(frames)
    return b"".join(frames)


def generate_pair(pair_id, rng):
    nrows = rng.randint(24, 48)
    ncols = rng.randint(4, 12)
    njunction = rng.randint(2, 4)
    junction_wefts = sorted(rng.sample(range(4, nrows - 4), njunction))
    junction_set = set(junction_wefts)

    # Same shared joining wefts, but each side sits at a different
    # measurable completion position at that weft.
    front_junction_positions = {
        w: rng.randint(1, ncols - 1) for w in junction_wefts}
    back_junction_positions = {
        w: rng.randint(1, ncols - 1) for w in junction_wefts}
    while back_junction_positions == front_junction_positions:
        back_junction_positions = {
            w: rng.randint(1, ncols - 1) for w in junction_wefts}

    front_pattern = [_row(rng, ncols) for _ in range(nrows)]
    back_pattern = [_row(rng, ncols) for _ in range(nrows)]

    front_end_weft = rng.randrange(nrows)
    back_end_weft = rng.randrange(nrows)
    front_acks = sorted(rng.sample(range(nrows), rng.randint(1, 3)))
    back_acks = sorted(rng.sample(range(nrows), rng.randint(1, 3)))

    seal_order = (FRONT, BACK) if pair_id % 2 == 0 else (BACK, FRONT)
    replay_side = FRONT if pair_id % 3 == 0 else (BACK if pair_id % 3 == 1
                                                  else None)

    front_stream = _build_stream(
        rng, nrows, junction_set, front_end_weft, front_acks, front_pattern)
    back_stream = _build_stream(
        rng, nrows, junction_set, back_end_weft, back_acks, back_pattern)

    # Deliberately replay a late confirmation (END plus an ACK) on one side.
    if replay_side is not None:
        replay = encode_frame(
            front_end_weft if replay_side == FRONT else back_end_weft,
            end=True) + encode_frame(
            front_acks[0] if replay_side == FRONT else back_acks[0],
            ack=True)
        if replay_side == FRONT:
            front_stream += replay
        else:
            back_stream += replay

    return PairSpec(
        pair_id=pair_id, nrows=nrows, ncols=ncols,
        junction_wefts=junction_wefts,
        front_junction_positions=front_junction_positions,
        back_junction_positions=back_junction_positions,
        seal_order=seal_order, replay_side=replay_side,
        front_end_weft=front_end_weft, back_end_weft=back_end_weft,
        front_acks=front_acks, back_acks=back_acks,
        front_pattern=front_pattern, back_pattern=back_pattern,
        front_stream=front_stream, back_stream=back_stream)


def generate_sample_set(count=24, seed=20261212):
    rng = random.Random(seed)
    return [generate_pair(i, rng) for i in range(count)]
