import overlays


def seg(cls, name, coords):
    return {"properties": {"N02_002": cls, "N02_003": name}, "geometry": {"type": "LineString", "coordinates": coords}}


def road(until, coords):
    return {"properties": {"N06_003": until}, "geometry": {"type": "MultiLineString", "coordinates": [coords]}}


def test_merge_joins_segments_in_any_direction():
    a, b, c, d = (135.0, 35.0), (135.1, 35.0), (135.2, 35.1), (135.3, 35.1)
    merged = overlays.merge_lines([[b, c], [b, a], [d, c]])
    assert len(merged) == 1
    assert merged[0] in ([a, b, c, d], [d, c, b, a])


def test_merge_stops_at_junctions_and_drops_duplicates():
    hub, x, y, z = (135.0, 35.0), (135.1, 35.0), (135.0, 35.1), (134.9, 35.0)
    assert len(overlays.merge_lines([[hub, x], [hub, y], [z, hub], [x, hub]])) == 3


def test_merge_closed_loop_ends():
    a, b, c = (135.0, 35.0), (135.1, 35.0), (135.0, 35.1)
    merged = overlays.merge_lines([[a, b], [b, c], [c, a]])
    assert len(merged) == 1 and merged[0][0] == merged[0][-1]


def test_simplify_drops_small_wiggles_keeps_real_bends_and_ends():
    line = [(135.0, 35.0), (135.05, 35.0002), (135.1, 35.0), (135.1, 35.1)]   # ~22 m wiggle, then a corner
    assert overlays.simplify(line, 100) == [line[0], line[2], line[3]]


def test_build_splits_kinds_and_skips_retired_roads():
    fc = overlays.build(
        [seg("1", "北陸新幹線", [(136.6, 36.5), (136.2, 36.0)]), seg("2", "高山線", [(137.2, 36.1), (137.2, 36.2)])],
        [road(9999, [(135.0, 35.0), (135.1, 35.0)]), road(2010, [(130.0, 33.0), (130.1, 33.0)])])
    kinds = [(f["properties"]["kind"], f["properties"].get("name"), len(f["geometry"]["coordinates"])) for f in fc["features"]]
    assert kinds == [("expressway", None, 1), ("rail", None, 1), ("shinkansen", "Hokuriku Shinkansen", 1)]
