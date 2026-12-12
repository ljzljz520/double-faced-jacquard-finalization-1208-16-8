import binascii
import struct

MAGIC = b"JQ"
VERSION = 1
HEADER = struct.Struct(">2sBBHB")
HEADER_SIZE = HEADER.size
CRC_SIZE = 2
MIN_FRAME = HEADER_SIZE + CRC_SIZE

FLAG_ACK = 0x01
FLAG_END = 0x02
FLAG_JUNCTION = 0x04


def encode_frame(weft, cells=b"", *, ack=False, end=False, junction=False,
                 version=VERSION):
    flags = (FLAG_ACK if ack else 0) | (FLAG_END if end else 0) | (
        FLAG_JUNCTION if junction else 0)
    if not 0 <= weft <= 0xFFFF:
        raise ValueError("weft number out of range")
    if not 0 <= len(cells) <= 0xFF:
        raise ValueError("row too long")
    body = HEADER.pack(MAGIC, version, flags, weft, len(cells)) + bytes(cells)
    crc = binascii.crc_hqx(body, 0xFFFF)
    return body + struct.pack(">H", crc)


class Frame:
    __slots__ = ("version", "flags", "weft", "cells")

    def __init__(self, version, flags, weft, cells):
        self.version = version
        self.flags = flags
        self.weft = weft
        self.cells = cells

    @property
    def is_ack(self):
        return bool(self.flags & FLAG_ACK)

    @property
    def is_end(self):
        return bool(self.flags & FLAG_END)

    @property
    def is_junction(self):
        return bool(self.flags & FLAG_JUNCTION)

    def __repr__(self):
        bits = []
        if self.is_ack:
            bits.append("ack")
        if self.is_end:
            bits.append("end")
        if self.is_junction:
            bits.append("junction")
        return "Frame(weft=%d, %s, cells=%d)" % (
            self.weft, "|".join(bits) or "data", len(self.cells))


class StreamFramer:
    """Incremental reassembler for one physical channel.

    A framer instance belongs to exactly one side; each side must own its
    own buffer so that bytes arriving on the other channel can never be
    matched against a half frame held here.
    """

    def __init__(self):
        self._buf = bytearray()
        self.resyncs = 0

    def _find_complete_frame(self, buf):
        """Find the earliest complete, CRC-valid frame inside buf.

        Returns (pos, total, frame fields) or None. None means every magic
        candidate is either incomplete or CRC-invalid; callers retain the
        whole buffer so a frame split across feeds can finish. Complete but
        invalid candidates are skipped so garbage before a real frame can
        never starve it.
        """
        search = 0
        while True:
            pos = buf.find(MAGIC, search)
            if pos < 0 or len(buf) < pos + MIN_FRAME:
                return None
            _, version, flags, weft, ncells = HEADER.unpack_from(buf, pos)
            total = MIN_FRAME + ncells
            if len(buf) < pos + total:
                search = pos + 1
                continue
            body = bytes(buf[pos:pos + total - CRC_SIZE])
            (crc,) = struct.unpack_from(">H", buf, pos + total - CRC_SIZE)
            if (binascii.crc_hqx(body, 0xFFFF) == crc
                    and version == VERSION):
                return pos, total, version, flags, weft, ncells
            search = pos + 1

    def feed(self, data):
        self._buf.extend(data)
        frames = []
        buf = self._buf
        while True:
            found = self._find_complete_frame(buf)
            if found is None:
                magic_pos = buf.find(MAGIC)
                if magic_pos < 0:
                    # Keep the final byte: a feed can end on the first byte
                    # of a two-byte magic, whose partner arrives next.
                    if len(buf) > 1:
                        del buf[:len(buf) - 1]
                        self.resyncs += 1
                elif magic_pos > 0:
                    del buf[:magic_pos]
                    self.resyncs += 1
                break
            pos, total, version, flags, weft, ncells = found
            if pos > 0:
                del buf[:pos]
                self.resyncs += 1
            cells = bytes(buf[HEADER_SIZE:HEADER_SIZE + ncells])
            frames.append(Frame(version, flags, weft, cells))
            del buf[:total]
        return frames
