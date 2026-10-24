import copy

import pytest

from catalog import CatalogError, apply_entry, build_records, make_catalog, validate_catalog
from refs import RefError, resolve_ref

CHANNEL = {"channel": {"id": "UC1", "title": "Test"}, "shortsSkipped": 0, "videos": []}


def raw(*videos):
    r = copy.deepcopy(CHANNEL)
    for i, (title, desc) in enumerate(videos):
        r["videos"].append({"id": "v%d" % i, "title": title, "description": desc, "publishedAt": "2024-01-0%dT00:00:00Z" % (i + 1),
                            "durationSec": 600, "embeddable": True})
    return [r]


def build(gaz, videos, overrides=None, llm=None):
    channels = raw(*videos)
    records = build_records(channels, gaz, overrides or {}, llm or {})
    return records, make_catalog(records, channels, gaz)


def test_refs(fresh_gaz):
    assert resolve_ref("Onomichi", fresh_gaz).id == "gn:101"
    assert resolve_ref("Matsuyama, Okayama", fresh_gaz).id == "gn:121"
    assert resolve_ref("尾道", fresh_gaz).id == "gn:101"
    assert resolve_ref("gn:110", fresh_gaz).name == "Imabari"
    p = resolve_ref({"name": "Secret Beach!", "lat": 33.1, "lon": 131.2, "kind": "spot", "prefecture": "Ehime"}, fresh_gaz)
    assert p.id == "custom:secret-beach" and p.prefecture == "Ehime"
    with pytest.raises(RefError):
        resolve_ref("Atlantis", fresh_gaz)
    with pytest.raises(RefError):
        resolve_ref({"name": "No coords"}, fresh_gaz)


def test_extraction_flows_into_valid_catalog(fresh_gaz):
    records, cat = build(fresh_gaz, [("Onomichi to Imabari by bike", ""), ("Kurashiki", ""), ("Nothing here", "")])
    validate_catalog(cat)
    assert {v["scope"] for v in cat["videos"]} == {"route", "spot"}
    assert len(cat["videos"]) == 2 and records[2]["status"] == "unresolved"
    # only referenced places are kept, and they are deduplicated
    assert sorted(p["id"] for p in cat["places"]) == ["gn:101", "gn:110", "gn:130"]


def test_override_exclude(fresh_gaz):
    records, cat = build(fresh_gaz, [("Kurashiki", "")], overrides={"v0": {"exclude": True}})
    assert cat["videos"] == [] and cat["places"] == []
    assert records[0]["status"] == "excluded"


def test_override_replaces_fields_and_sets_manual_confidence(fresh_gaz):
    _, cat = build(fresh_gaz, [("Kurashiki", "")], overrides={"v0": {"places": ["Onomichi", "Imabari"]}})
    v = cat["videos"][0]
    assert v["confidence"] == "manual" and v["scope"] == "multi" and v["placeIds"] == ["gn:101", "gn:110"]
    _, cat = build(fresh_gaz, [("Kurashiki", "")], overrides={"v0": {"scope": "route", "places": ["Onomichi", "Imabari"]}})
    assert cat["videos"][0]["scope"] == "route"


def test_override_custom_coordinate_place(fresh_gaz):
    ref = {"name": "Hidden Onsen", "lat": 34.5, "lon": 133.3, "kind": "spot", "prefecture": "Hiroshima"}
    records, cat = build(fresh_gaz, [("Mystery trip", "")], overrides={"v0": {"scope": "spot", "places": [ref]}})
    validate_catalog(cat)
    assert cat["videos"][0]["placeIds"] == ["custom:hidden-onsen"]
    assert cat["places"][0] == {"id": "custom:hidden-onsen", "name": "Hidden Onsen", "prefecture": "Hiroshima",
                                "lat": 34.5, "lon": 133.3, "kind": "spot"}


def test_override_region_with_anchor(fresh_gaz):
    _, cat = build(fresh_gaz, [("Mystery trip", "")],
                   overrides={"v0": {"region": "Hiroshima", "places": ["Onomichi"], "anchor": [34.4, 133.2]}})
    validate_catalog(cat)
    v = cat["videos"][0]
    assert v["scope"] == "region" and v["regionId"] == "gn:1" and v["anchor"] == [34.4, 133.2]


def test_precedence_override_over_llm_over_extraction(fresh_gaz):
    vids = [("Onomichi", ""), ("Mystery", ""), ("Mystery two", "")]
    llm = {"v0": {"places": ["Imabari"]},                       # LLM beats even a high-confidence extraction
           "v1": {"places": ["Imabari"]},
           "v2": {"noLocation": True}}
    records, cat = build(fresh_gaz, vids, overrides={"v1": {"places": ["Kurashiki"]}}, llm=llm)
    by = {v["id"]: v for v in cat["videos"]}
    assert by["v0"]["placeIds"] == ["gn:110"] and by["v0"]["confidence"] == "medium"
    assert by["v1"]["placeIds"] == ["gn:130"] and by["v1"]["confidence"] == "manual"
    assert "v2" not in by and records[2]["status"] == "no-location"
    # LLM alone fills in an unresolved video, with medium confidence
    _, cat = build(fresh_gaz, [("Mystery", "")], llm={"v0": {"places": ["Imabari"]}})
    assert cat["videos"][0]["confidence"] == "medium"


def test_unknown_entry_keys_and_bad_refs_fail_loudly(fresh_gaz):
    with pytest.raises(CatalogError):
        build(fresh_gaz, [("Kurashiki", "")], overrides={"v0": {"plaaces": ["x"]}})
    with pytest.raises(CatalogError):
        build(fresh_gaz, [("Kurashiki", "")], overrides={"v0": {"places": ["Atlantis"]}})
    with pytest.raises(CatalogError):                 # nothing extracted and nothing to go on
        build(fresh_gaz, [("Mystery", "")], overrides={"v0": {"note": "hmm"}})


def _good_catalog(gaz):
    return build(gaz, [("Onomichi to Imabari by bike", "")])[1]


def test_validation_accepts_good_catalog(gaz):
    validate_catalog(_good_catalog(gaz))


@pytest.mark.parametrize("mutate,needle", [
    (lambda c: c["videos"][0]["placeIds"].append("gn:999"), "missing place"),
    (lambda c: c["videos"][0].update(scope="region"), "region scope needs a regionId"),
    (lambda c: c["videos"][0].update(regionId="gn:101"), "regionId only allowed"),
    (lambda c: c["videos"][0].update(placeIds=[], scope="multi"), "at least one placeId"),
    (lambda c: c["videos"][0].update(scope="spot"), "exactly 1 place"),
    (lambda c: c["videos"][0].update(anchor=[1, 2]), "anchor only allowed"),
    (lambda c: c["videos"][0].update(confidence="great"), "bad confidence"),
    (lambda c: c["places"].append(dict(c["places"][0])), "duplicate place id"),
    (lambda c: c["places"].append({"id": "gn:5", "name": "X", "prefecture": None, "lat": 1, "lon": 1, "kind": "spot"}), "not referenced"),
    (lambda c: c["places"][0].update(kind="mountain"), "bad kind"),
    (lambda c: c.update(schemaVersion=2), "schemaVersion"),
])
def test_validation_catches_violations(gaz, mutate, needle):
    cat = _good_catalog(gaz)
    mutate(cat)
    with pytest.raises(CatalogError) as e:
        validate_catalog(cat)
    assert needle in str(e.value)


def test_title_translation_is_carried_into_the_catalog(fresh_gaz):
    records, _ = build(fresh_gaz, [("Onomichi", ""), ("Kurashiki", "")])
    records[0]["titleEn"] = "Onomichi, the slope town"
    cat = make_catalog(records, [{"channel": {"id": "UC1", "title": "T"}}], fresh_gaz)
    by = {v["id"]: v for v in cat["videos"]}
    assert by["v0"]["titleEn"] == "Onomichi, the slope town" and by["v1"]["titleEn"] is None
