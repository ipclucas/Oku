"""Rail and expressway lines for the map: MLIT National Land Numerical Information -> docs/data/transport.geojson.

Sources (CC BY 4.0, credited in the app as MLIT 国土数値情報): N02 railways, N06 expressways. The zips are
cached in pipeline/cache/overlays/. Only needs re-running when a new edition comes out (bump EDITION).

  python3 pipeline/overlays.py
"""
import json
import math
import urllib.request
import zipfile
from collections import defaultdict

from common import CACHE_DIR, REPO_ROOT, urlopen

EDITION = "25"   # data as of the end of 2025
URL = "https://nlftp.mlit.go.jp/ksj/gml/data/{0}/{0}-{1}/{0}-{1}_GML.zip"
TARGET = REPO_ROOT / "docs" / "data" / "transport.geojson"

SHINKANSEN = {
    "東北新幹線": "Tohoku Shinkansen", "山陽新幹線": "Sanyo Shinkansen", "東海道新幹線": "Tokaido Shinkansen",
    "北陸新幹線": "Hokuriku Shinkansen", "九州新幹線": "Kyushu Shinkansen", "上越新幹線": "Joetsu Shinkansen",
    "北海道新幹線": "Hokkaido Shinkansen", "西九州新幹線": "Nishi-Kyushu Shinkansen",
}
TOLERANCE_M = {"shinkansen": 60, "expressway": 80, "rail": 100}   # how far a simplified line may stray
CURRENT = 9999   # N06_003 (year the section stopped existing) for sections still in use


def download(code):
    path = CACHE_DIR / "overlays" / f"{code}-{EDITION}.zip"
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        with urlopen(urllib.request.Request(URL.format(code, EDITION))) as r:
            path.write_bytes(r.read())
    return path


def read_features(path, suffix):
    with zipfile.ZipFile(path) as z:
        name = next(n for n in z.namelist() if n.endswith(suffix))
        return json.loads(z.read(name).decode("utf-8-sig"))["features"]


def lines_of(geometry):
    return [geometry["coordinates"]] if geometry["type"] == "LineString" else geometry["coordinates"]


def merge_lines(lines):
    """Joins segments end to end wherever exactly two meet, so simplifying works on long lines."""
    key = lambda p: (round(p[0], 6), round(p[1], 6))
    segs, seen = [], set()
    for line in lines:
        pts = [key(p) for p in line]
        pts = [p for i, p in enumerate(pts) if i == 0 or p != pts[i - 1]]
        ident = min(tuple(pts), tuple(reversed(pts)))
        if len(pts) > 1 and ident not in seen:
            seen.add(ident)
            segs.append(pts)
    at = defaultdict(list)
    for i, s in enumerate(segs):
        at[s[0]].append(i)
        at[s[-1]].append(i)
    used, out = set(), []

    def extend(line):
        while len(at[line[-1]]) == 2:
            nxt = next((i for i in at[line[-1]] if i not in used), None)
            if nxt is None:
                break
            used.add(nxt)
            s = segs[nxt]
            line.extend(s[1:] if s[0] == line[-1] else s[-2::-1])
        return line

    for i, s in enumerate(segs):
        if i not in used:
            used.add(i)
            out.append(extend(extend(list(s))[::-1]))
    return out


def simplify(line, tolerance_m):
    """Douglas-Peucker, iterative. Distances are measured in metres on a local flat projection."""
    kx, ky = 111_320 * math.cos(math.radians(line[0][1])), 110_570
    pts = [(x * kx, y * ky) for x, y in line]
    keep, stack = {0, len(line) - 1}, [(0, len(line) - 1)]
    while stack:
        a, b = stack.pop()
        (ax, ay), (bx, by) = pts[a], pts[b]
        dx, dy = bx - ax, by - ay
        length2 = dx * dx + dy * dy
        worst, at = tolerance_m, None
        for i in range(a + 1, b):
            px, py = pts[i]
            t = max(0, min(1, ((px - ax) * dx + (py - ay) * dy) / length2)) if length2 else 0
            d = math.hypot(px - ax - t * dx, py - ay - t * dy)
            if d > worst:
                worst, at = d, i
        if at is not None:
            keep.add(at)
            stack += [(a, at), (at, b)]
    return [line[i] for i in sorted(keep)]


def feature(kind, lines, name=None):
    coords = [[[round(x, 4), round(y, 4)] for x, y in simplify(l, TOLERANCE_M[kind])] for l in merge_lines(lines)]
    return {"type": "Feature", "properties": {"kind": kind, **({"name": name} if name else {})},
            "geometry": {"type": "MultiLineString", "coordinates": coords}}


def build(rail, roads):
    shinkansen, other = defaultdict(list), []
    for f in rail:
        p = f["properties"]
        if p["N02_002"] == "1":
            shinkansen[SHINKANSEN[p["N02_003"]]] += lines_of(f["geometry"])   # KeyError = a new line: name it above
        else:
            other += lines_of(f["geometry"])
    current = [l for f in roads if f["properties"]["N06_003"] == CURRENT for l in lines_of(f["geometry"])]
    return {"type": "FeatureCollection", "features": [
        feature("expressway", current), feature("rail", other),
        *(feature("shinkansen", lines, name) for name, lines in sorted(shinkansen.items()))]}


def main():
    fc = build(read_features(download("N02"), "UTF-8/N02-%s_RailroadSection.geojson" % EDITION),
               read_features(download("N06"), "UTF-8/N06-%s_HighwaySection.geojson" % EDITION))
    TARGET.write_text(json.dumps(fc, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")
    for f in fc["features"]:
        c = f["geometry"]["coordinates"]
        print(f["properties"], len(c), "lines", sum(map(len, c)), "points")
    print(f"{TARGET.relative_to(REPO_ROOT)}: {TARGET.stat().st_size / 1e6:.2f} MB")


if __name__ == "__main__":
    main()
