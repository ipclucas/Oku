#!/usr/bin/env python3
"""Run the whole pipeline: fetch (cached) -> extract -> llm_extractions -> overrides -> validate -> write.

  python3 pipeline/build.py              # writes pipeline/out/{catalog.json,review.html,llm_queue.json}
  python3 pipeline/build.py --refresh    # re-fetch from YouTube first
  python3 pipeline/build.py --install    # also copy catalog.json to docs/data/catalog.json
"""
import argparse
import shutil
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from catalog import CatalogError, build_records, make_catalog, validate_catalog
from common import INSTALL_TARGET, LLM_FILE, OUT_DIR, OVERRIDES_FILE, TRANSLATIONS_FILE, load_json, save_json
from fetch import fetch_all
from gazetteer import load_gazetteer
from enrich_merge import apply_enrichment
from review import render

LLM_QUEUE_DESCRIPTION_CHARS = 800


def llm_queue(records, overrides, llm):
    """Japan videos the LLM pass hasn't covered yet (its extraction beats GeoNames substring matching)."""
    out = []
    for r in records:
        if r["id"] in overrides or r["id"] in llm or r["status"] == "foreign":
            continue
        out.append({"id": r["id"], "title": r["title"],
                    "description": r["description"][:LLM_QUEUE_DESCRIPTION_CHARS]})
    return out


def summarize(records, catalog, shorts, gaz):
    status = Counter(r["status"] for r in records)
    videos = catalog["videos"]
    print("\n=== summary ===")
    print("videos fetched: %d (+%d shorts skipped)" % (len(records), shorts))
    print("in catalog: %d videos, %d places" % (len(videos), len(catalog["places"])))
    print("  by scope:      " + ", ".join("%s %d" % kv for kv in sorted(Counter(v["scope"] for v in videos).items())))
    print("  by confidence: " + ", ".join("%s %d" % kv for kv in sorted(Counter(v["confidence"] for v in videos).items())))
    print("not in catalog: unresolved %d, non-Japan %d, excluded by override %d, no-location (llm) %d" % (
        status["unresolved"], status["foreign"], status["excluded"], status["no-location"]))
    counts = Counter()
    for v in videos:
        for pid in set(v["placeIds"]) | ({v["regionId"]} if v["regionId"] else set()):
            counts[pid] += 1
    print("top places:")
    names = {p["id"]: p for p in catalog["places"]}
    for pid, n in counts.most_common(20):
        p = names[pid]
        print("  %3d  %s (%s, %s)" % (n, p["name"], p["prefecture"], p["kind"]))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--refresh", action="store_true", help="re-fetch channels from the YouTube API")
    ap.add_argument("--install", action="store_true", help="copy catalog.json into docs/data/")
    args = ap.parse_args()

    raw_channels = fetch_all(args.refresh)
    gaz = load_gazetteer()
    overrides = load_json(OVERRIDES_FILE, default={})
    llm = load_json(LLM_FILE, default={})
    known = {v["id"] for raw in raw_channels for v in raw["videos"]}
    for name, entries in (("overrides.json", overrides), ("llm_extractions.json", llm)):
        for vid in entries:
            if vid not in known and not vid.startswith("_"):
                print("warning: %s has an entry for unknown video id %s" % (name, vid))

    # "_note"-style keys are comments, but YouTube ids can start with "_" too, so known ids always count.
    def entries(d):
        return {k: v for k, v in d.items() if k in known or not k.startswith("_")}

    try:
        records = build_records(raw_channels, gaz, entries(overrides), entries(llm))
        translations = load_json(TRANSLATIONS_FILE, default={})
        for r in records:
            r["titleEn"] = translations.get(r["id"])
        catalog = make_catalog(records, raw_channels, gaz)
        apply_enrichment(catalog)       # photos, off-beat, access, Japan Guide URL (no-ops until generated)
        validate_catalog(catalog)
    except CatalogError as e:
        raise SystemExit("ERROR: %s" % e)

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    save_json(OUT_DIR / "catalog.json", catalog)
    save_json(OUT_DIR / "llm_queue.json", llm_queue(records, overrides, llm))
    translate_queue = [{"id": r["id"], "title": r["title"]} for r in records if not r["titleEn"]]
    save_json(OUT_DIR / "translate_queue.json", translate_queue)
    render(records, gaz, OUT_DIR / "review.html", {p["id"]: p for p in catalog["places"]})
    summarize(records, catalog, sum(r["shortsSkipped"] for r in raw_channels), gaz)
    print("\nwrote %s, %s, %s" % (OUT_DIR / "catalog.json", OUT_DIR / "review.html", OUT_DIR / "llm_queue.json"))
    print("llm queue: %d videos, translate queue: %d videos" % (
        len(load_json(OUT_DIR / "llm_queue.json")), len(translate_queue)))
    if args.install:
        INSTALL_TARGET.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(OUT_DIR / "catalog.json", INSTALL_TARGET)
        print("installed -> %s" % INSTALL_TARGET)


if __name__ == "__main__":
    main()
