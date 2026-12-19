"""Canonical cells for both digests and non-native storage."""

import math
import struct


class RawText(bytes):
    pass


def text_value(data):
    try:
        return data.decode()
    except UnicodeDecodeError:
        return RawText(data)


def storage(value):
    if isinstance(value, float) and (
        not math.isfinite(value) or (value == 0 and math.copysign(1, value) < 0)
    ):
        return "encoded"
    return {
        type(None): "null",
        int: "integer",
        float: "real",
        str: "text",
        bytes: "blob",
        RawText: "encoded",
    }[type(value)]


def pack(value):
    if value is None:
        tag, data = b"n", b""
    elif isinstance(value, int):
        tag, data = b"i", struct.pack(">q", value)
    elif isinstance(value, float):
        tag, data = b"r", struct.pack(">d", value)
    elif isinstance(value, str):
        tag, data = b"t", value.encode()
    elif isinstance(value, RawText):
        tag, data = b"t", bytes(value)
    else:
        tag, data = b"b", value
    return tag + len(data).to_bytes(8) + data


def unpack(data):
    pos = 0
    while pos < len(data):
        tag = data[pos : pos + 1]
        size = int.from_bytes(data[pos + 1 : pos + 9])
        pos += 9
        raw = data[pos : pos + size]
        if len(raw) != size or pos > len(data):
            raise ValueError
        pos += size
        if tag == b"n" and not size:
            yield None
        elif tag == b"b":
            yield raw
        elif tag == b"t":
            yield text_value(raw)
        else:
            yield struct.unpack({b"i": ">q", b"r": ">d"}[tag], raw)[0]


def preview(v):
    if v is None:
        return {"type": "null", "value": None}
    if isinstance(v, bytes):
        return {
            "type": "raw text" if isinstance(v, RawText) else "blob",
            "bytes": len(v),
            "value": v[:64].hex(),
            "truncated": len(v) > 64,
        }
    if isinstance(v, str):
        return {"type": "text", "value": v[:4096], "truncated": len(v) > 4096}
    return {"type": "integer" if isinstance(v, int) else "real", "value": str(v)}
