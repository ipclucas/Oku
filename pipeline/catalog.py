"""Assemble catalog.json: extraction -> LLM extractions -> manual overrides -> validation.

Precedence (high to low): overrides.json, llm_extractions.json, GeoNames extraction.
"""
from collections import Counter
from datetime import datetime, timezone

from extract import MAX_PLACES_PER_VIDEO, classify_scope, extract_video, majority_prefecture
from refs import RefError, resolve_ref

SCHEMA_VERSION = 1
SCOPES = {"spot", "multi", "route", "region"}
CONFIDENCES = {"high", "medium", "low", "manual"}
KINDS = {"spot", "city", "town", "village", "island", "area", "prefecture", "region"}
ENTRY_KEYS = {"exclude", "noLocation", "scope", "places", "region", "anchor", "note"}


class CatalogError(Exception):
    pass


def _entry_check(vid, entry, kind):
    unknown = set(entry) - ENTRY_KEYS
    if unknown:
        raise CatalogError("%s entry for %s has unknown keys: %s" % (kind, vid, ", ".join(sorted(unknown))))
    if entry.get("scope") not in (None, *SCOPES):
        raise CatalogError("%s entry for %s: bad scope %r" % (kind, vid, entry["scope"]))


def apply_entry(rec, entry, gaz, confidence):
    """Apply an override / LLM entry to a video record: the fields it names replace the
    extracted ones. Scope is re-derived from the places when the entry gives places but no scope."""
    places = list(rec["placeIds"])
    scope, region_id, anchor = rec["scope"], rec["regionId"], rec["anchor"]
    try:
        if "places" in entry:
            places = [resolve_ref(r, gaz).id for r in entry["places"]]
            places = list(dict.fromkeys(places))
        if "region" in entry:
            region_id = None if entry["region"] is None else resolve_ref(entry["region"], gaz).id
    except RefError as e:
        raise CatalogError("video %s: %s" % (rec["id"], e))
    if "anchor" in entry:
        anchor = entry["anchor"]
    if "scope" in entry:
        scope = entry["scope"]
    elif entry.get("region"):
        scope = "region"
    elif "places" in entry:
        scope, places, region_id = classify_scope(places, gaz, rec["title"], region_id)
    if scope is None:
        raise CatalogError("video %s: entry needs a scope or places (nothing was extracted)" % rec["id"])
    if scope == "region":
        region_id = region_id or majority_prefecture(places, gaz)
    else:
        region_id = None
    rec.update(scope=scope, placeIds=places, regionId=region_id, anchor=anchor, confidence=confidence)
    if entry.get("note"):
        rec["note"] = entry["note"]
    rec["status"] = "ok"


def _blank(raw_video, channel_id):
    return {
        "id": raw_video["id"], "channelId": channel_id, "title": raw_video["title"],
        "publishedAt": raw_video["publishedAt"], "durationSec": raw_video["durationSec"],
        "embeddable": raw_video["embeddable"],
        "scope": None, "placeIds": [], "regionId": None, "anchor": None, "confidence": None,
        "status": "unresolved", "source": "geonames", "matches": [], "note": "",
        "geonamesPlaceIds": [],     # GeoNames-only guess, kept for the review page's disagreement flag
    }


def build_records(raw_channels, gaz, overrides, llm):
    """One record per fetched video. record['status']: ok | unresolved | foreign | excluded | no-location."""
    records = []
    for raw in raw_channels:
        for v in raw["videos"]:
            rec = _blank(v, raw["channel"]["id"])
            ext = extract_video(v, gaz)
            rec.update(status=ext.status, scope=ext.scope, placeIds=list(ext.places), regionId=ext.region_id,
                       geonamesPlaceIds=list(ext.places) + ([ext.region_id] if ext.region_id else []),
                       confidence=ext.confidence, matches=ext.matches, note=ext.note)
            rec["description"] = v.get("description", "")
            llm_entry, override = llm.get(v["id"]), overrides.get(v["id"])
            if llm_entry is not None and override is None:
                _entry_check(v["id"], llm_entry, "llm_extractions")
                if llm_entry.get("noLocation") or llm_entry.get("exclude"):
                    rec.update(status="no-location", scope=None, placeIds=[], regionId=None, source="llm")
                else:
                    apply_entry(rec, llm_entry, gaz, "medium")
                    rec["source"] = "llm"
            if override is not None:
                _entry_check(v["id"], override, "overrides")
                rec["source"] = "manual"
                if override.get("exclude"):
                    rec.update(status="excluded", scope=None, placeIds=[], regionId=None, confidence="manual")
                else:
                    apply_entry(rec, override, gaz, "manual")
            records.append(rec)
    return records


def make_catalog(records, raw_channels, gaz):
    """Catalog dict (contract in CLAUDE.md) from the records that have a location."""
    videos = []
    for r in records:
        if r["status"] != "ok":
            continue
        videos.append({
            "id": r["id"], "channelId": r["channelId"], "title": r["title"], "publishedAt": r["publishedAt"],
            "durationSec": r["durationSec"], "embeddable": r["embeddable"], "scope": r["scope"],
            "placeIds": r["placeIds"], "regionId": r["regionId"], "anchor": r["anchor"],
            "confidence": r["confidence"], "titleEn": r.get("titleEn"),
        })
    videos.sort(key=lambda v: (v["publishedAt"], v["id"]), reverse=True)
    used = set()
    for v in videos:
        used.update(v["placeIds"])
        if v["regionId"]:
            used.add(v["regionId"])
    places = [gaz.places[pid].to_catalog() for pid in sorted(used)]
    channels = [dict(c["channel"]) for c in raw_channels]
    return {
        "schemaVersion": SCHEMA_VERSION,
        "generatedAt": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "channels": channels,
        "places": places,
        "videos": videos,
    }


def validate_catalog(cat):
    """Check the invariants from CLAUDE.md; raise CatalogError listing every violation."""
    errors = []
    if cat.get("schemaVersion") != SCHEMA_VERSION:
        errors.append("schemaVersion must be %d" % SCHEMA_VERSION)
    place_ids = [p["id"] for p in cat["places"]]
    for pid, n in Counter(place_ids).items():
        if n > 1:
            errors.append("duplicate place id %s" % pid)
    pset = set(place_ids)
    for p in cat["places"]:
        if not (p["id"].startswith("gn:") or p["id"].startswith("custom:")):
            errors.append("place id %s must be gn:<id> or custom:<slug>" % p["id"])
        if p["kind"] not in KINDS:
            errors.append("place %s: bad kind %r" % (p["id"], p["kind"]))
        if not (-90 <= p["lat"] <= 90 and -180 <= p["lon"] <= 180):
            errors.append("place %s: coordinates out of range" % p["id"])
        if not p.get("name"):
            errors.append("place %s has no name" % p["id"])
    channel_ids = {c["id"] for c in cat["channels"]}
    referenced = set()
    seen = set()
    for v in cat["videos"]:
        vid = v["id"]
        if vid in seen:
            errors.append("duplicate video id %s" % vid)
        seen.add(vid)
        if v["channelId"] not in channel_ids:
            errors.append("video %s: unknown channel %s" % (vid, v["channelId"]))
        if v["scope"] not in SCOPES:
            errors.append("video %s: bad scope %r" % (vid, v["scope"]))
        if v["confidence"] not in CONFIDENCES:
            errors.append("video %s: bad confidence %r" % (vid, v["confidence"]))
        ids = v["placeIds"]
        if len(set(ids)) != len(ids):
            errors.append("video %s: duplicate placeIds" % vid)
        for pid in ids + ([v["regionId"]] if v["regionId"] else []):
            referenced.add(pid)
            if pid not in pset:
                errors.append("video %s references missing place %s" % (vid, pid))
        if v["scope"] == "region":
            if not v["regionId"]:
                errors.append("video %s: region scope needs a regionId" % vid)
        else:
            if v["regionId"] is not None:
                errors.append("video %s: regionId only allowed for region scope" % vid)
            if not ids:
                errors.append("video %s: needs at least one placeId" % vid)
            if v["scope"] == "spot" and len(ids) != 1:
                errors.append("video %s: spot scope needs exactly 1 place (has %d)" % (vid, len(ids)))
            if v["scope"] in ("multi", "route") and not (2 <= len(ids) <= MAX_PLACES_PER_VIDEO):
                errors.append("video %s: %s scope needs 2-%d places (has %d)" % (vid, v["scope"], MAX_PLACES_PER_VIDEO, len(ids)))
        if v["anchor"] is not None:
            if v["scope"] != "region":
                errors.append("video %s: anchor only allowed for region scope" % vid)
            elif not (isinstance(v["anchor"], list) and len(v["anchor"]) == 2
                      and all(isinstance(x, (int, float)) for x in v["anchor"])):
                errors.append("video %s: anchor must be [lat, lon]" % vid)
    for pid in sorted(pset - referenced):
        errors.append("place %s is not referenced by any video" % pid)
    if errors:
        raise CatalogError("catalog invariants violated:\n  - " + "\n  - ".join(errors))
