#!/usr/bin/env python3
"""Generates docs/icons/*.png (stdlib only): a white map pin on an indigo square.

Full-bleed square on purpose: the 512 icon is declared "maskable", and the pin stays inside the
central ~60% safe zone. Run from the repo root: python3 tools/make_icons.py
"""
import math, struct, zlib
from pathlib import Path

BG, FG = (0x43, 0x38, 0xCA), (255, 255, 255)
OUT = Path(__file__).resolve().parent.parent / 'docs' / 'icons'

def in_pin(x, y):
    """Unit-square coords. Pin = circle head + tapered tip, minus a hole."""
    cx, cy, r, tipy = 0.5, 0.42, 0.18, 0.74
    d = math.hypot(x - cx, y - cy)
    if d < r * 0.42:
        return False
    if d <= r:
        return True
    # tip: tapers from the circle's full width at its centre line down to a point
    if y > cy and y <= tipy:
        half = r * ((tipy - y) / (tipy - cy)) ** 0.85
        return abs(x - cx) <= half
    return False

def render(size, ss=3):
    rows = []
    for py in range(size):
        row = bytearray([0])
        for px in range(size):
            hit = sum(in_pin((px + (i + .5) / ss) / size, (py + (j + .5) / ss) / size) for i in range(ss) for j in range(ss))
            t = hit / (ss * ss)
            row += bytes(round(BG[k] + (FG[k] - BG[k]) * t) for k in range(3))
        rows.append(bytes(row))
    return b''.join(rows)

def png(size):
    def chunk(tag, data):
        c = struct.pack('>I', len(data)) + tag + data
        return c + struct.pack('>I', zlib.crc32(tag + data))
    return (b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', size, size, 8, 2, 0, 0, 0))
            + chunk(b'IDAT', zlib.compress(render(size), 9)) + chunk(b'IEND', b''))

if __name__ == '__main__':
    OUT.mkdir(parents=True, exist_ok=True)
    for name, size in [('icon-192.png', 192), ('icon-512.png', 512), ('apple-touch-icon.png', 180)]:
        (OUT / name).write_bytes(png(size))
        print('wrote', OUT / name)
