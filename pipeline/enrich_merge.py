"""Merge the committed enrichment files into the public catalog's places (DECISIONS.md "Computed place info").

Inputs (all optional; a missing file just means fewer fields):
  enrichment/wiki.json               article, pageviews, photos      (enrich_wiki.py)
  enrichment/access.json             nearest fast-transport hub      (enrich_access.py)
  enrichment/japan_guide_urls.json   japan-guide.com URL only        (japan_guide.py; scores stay private)

Scores use fixed thresholds, not percentiles, so a place's score doesn't drift when the catalog grows.
"""
from common import PIPELINE_DIR, load_json

ENRICHMENT_DIR = PIPELINE_DIR / "enrichment"

# Average monthly English-Wikipedia views → off-the-beaten-path score. Higher views = more mainstream.
# (min views, score), checked top-down; anything below the last line — or no article — scores 5.
OFFBEAT_THRESHOLDS = [(10_000, 1), (2_500, 2), (800, 3), (250, 4)]

# Straight-line km to the nearest Shinkansen station / major airport → ease-of-access score.
ACCESS_THRESHOLDS = [(10, 5), (25, 4), (50, 3), (90, 2)]   # (max km, score); farther = 1


def offbeat_score(pageviews):
    for min_views, score in OFFBEAT_THRESHOLDS:
        if (pageviews or 0) >= min_views:
            return score
    return 5


def access_score(km):
    for max_km, score in ACCESS_THRESHOLDS:
        if km <= max_km:
            return score
    return 1


def apply_enrichment(catalog, wiki=None, access=None, jg_urls=None):
    """Adds optional fields to each place in-place: wiki, photos, offbeat, access, accessHub, japanGuideUrl."""
    wiki = load_json(ENRICHMENT_DIR / "wiki.json", default={}) if wiki is None else wiki
    access = load_json(ENRICHMENT_DIR / "access.json", default={}) if access is None else access
    jg_urls = load_json(ENRICHMENT_DIR / "japan_guide_urls.json", default={}) if jg_urls is None else jg_urls
    for place in catalog["places"]:
        pid = place["id"]
        w = wiki.get(pid)
        if w is not None:
            place["wiki"] = w.get("article")
            place["photos"] = w.get("photos") or []
            place["offbeat"] = offbeat_score(w.get("pageviews") if w.get("article") else 0)
        hub = access.get(pid)
        if hub is not None:
            place["access"] = access_score(hub["km"])
            place["accessHub"] = {"name": hub["hub"], "kind": hub["kind"], "km": round(hub["km"], 1)}
        if jg_urls.get(pid):
            place["japanGuideUrl"] = jg_urls[pid]
    return catalog
