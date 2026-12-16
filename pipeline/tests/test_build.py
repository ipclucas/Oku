import json

from build import llm_queue
from catalog import build_records, make_catalog, validate_catalog
from refs import ref_for, resolve_ref
from review import render


def _channels(*titles):
    return [{"channel": {"id": "UC1", "title": "T"}, "shortsSkipped": 0, "videos": [
        {"id": "v%d" % i, "title": t, "description": "d" * 2000, "publishedAt": "2024-01-0%dT00:00:00Z" % (i + 1),
         "durationSec": 100, "embeddable": True} for i, t in enumerate(titles)]}]


def test_llm_queue_has_every_unhandled_japan_video(fresh_gaz):
    chans = _channels("Mystery", "Kurashiki", "Mystery 2", "Mystery 3", "台湾旅行")
    records = build_records(chans, fresh_gaz, {"v2": {"exclude": True}}, {"v3": {"noLocation": True}})
    q = llm_queue(records, {"v2": {}}, {"v3": {}})
    assert [x["id"] for x in q] == ["v0", "v1"]                 # v2/v3 handled, v4 non-Japan
    assert len(q[0]["description"]) == 800 and set(q[0]) == {"id", "title", "description"}


def test_ref_for_round_trips_to_the_same_place(fresh_gaz):
    for pid in ["gn:101", "gn:121", "gn:140", "gn:160", "gn:6", "gn:180"]:
        place = fresh_gaz.places[pid]
        assert resolve_ref(ref_for(place, fresh_gaz), fresh_gaz).id == pid


def test_review_page_renders(fresh_gaz, tmp_path):
    chans = _channels("Onomichi to Imabari", "Mystery", "台湾旅行")
    records = build_records(chans, fresh_gaz, {}, {})
    cat = make_catalog(records, chans, fresh_gaz)
    validate_catalog(cat)
    out = tmp_path / "review.html"
    render(records, fresh_gaz, out)
    html = out.read_text(encoding="utf-8")
    assert "unpkg.com/leaflet" in html and "v0" in html and "i.ytimg.com/vi/" in html
    blob = html.split("const D = ", 1)[1].split(";\nconst COLORS", 1)[0]
    data = json.loads(blob)
    assert [r["id"] for r in data["rows"]][0] == "v1"            # unresolved first
    assert len(data["foreign"]) == 1


def test_lookup_ref_snaps_to_nearby_geonames_place_else_custom(fresh_gaz):
    near = resolve_ref({"name": "Onomichi", "lat": 34.42, "lon": 133.21, "lookup": True}, fresh_gaz)
    assert near.id.startswith("gn:")
    far = resolve_ref({"name": "Onomichi", "lat": 36.0, "lon": 138.0, "lookup": True}, fresh_gaz)
    assert far.id == "custom:onomichi"
    plain = resolve_ref({"name": "Onomichi Port", "lat": 34.42, "lon": 133.21}, fresh_gaz)
    assert plain.id.startswith("custom:")


def test_lookup_ref_gives_geonames_place_a_nicer_display_name(fresh_gaz):
    place = resolve_ref({"name": "Onomichi City", "lat": 34.41, "lon": 133.2, "lookup": True}, fresh_gaz)
    assert place.id.startswith("gn:") and place.to_catalog()["name"] == "Onomichi City"
    again = resolve_ref({"name": "Onomichi Town", "lat": 34.41, "lon": 133.2, "lookup": True}, fresh_gaz)
    assert again.to_catalog()["name"] == "Onomichi City"      # first name wins, deterministic
