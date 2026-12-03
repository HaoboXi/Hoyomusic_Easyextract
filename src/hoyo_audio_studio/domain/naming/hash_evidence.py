"""Validated research FNV-1 and protobuf boundary routines (not FNV-1a)."""
import re

STRING_PATTERN = re.compile(rb'[A-Za-z_][A-Za-z0-9_.:/-]{2,200}')


def fnv(name):
    h = 2166136261
    for c in name.lower().encode('utf8'):
        h = ((h * 16777619) ^ c) & 0xffffffff
    return h


def vi(data, pos):
    value = 0
    for i in range(10):
        if pos >= len(data):
            raise ValueError('truncated varint')
        c = data[pos]
        pos += 1
        value |= (c & 127) << (7 * i)
        if c < 128:
            return value, pos
    raise ValueError('oversize varint')


def string_boundary(data, start, end):
    for at in range(max(0, start - 8), start):
        try:
            tag, pos = vi(data, at)
            if tag >> 3 == 0 or tag & 7 != 2:
                continue
            length, pos = vi(data, pos)
            if pos == start and pos + length == end:
                return at, tag >> 3
        except ValueError:
            pass
    return None


def resolve(index, ident):
    rows = index.get(int(ident), [])
    names = {r['name'].lower() for r in rows}
    if len(names) != 1:
        return '', len(names) > 1
    return sorted(r['name'] for r in rows)[0], False
