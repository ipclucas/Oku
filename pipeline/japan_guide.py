#!/usr/bin/env python3
"""Match Oku places to japan-guide.com pages and record their user-review scores.

PRIVACY: japan-guide.com forbids republishing its content, and this repo is public.
Scores, review counts, HTML and any page text stay under pipeline/private/ or pipeline/out/
(both gitignored). The only committed output is the page URL (enrichment/japan_guide_urls.json).

Site structure (as of writing):
  /list/e11xx.html   region pages (Hokkaido ... Kyushu/Okinawa). Each is a card list of "top
                     destinations", grouped by prefecture (category label like "Tochigi Prefecture").
                     Each card has a name link, a score (user_ratings__value) and a "been there"
                     count. The been-there count is NOT the review count.
  /e/e<N>.html       destination or attraction page. Header shows
                     `place_details__number` (score) followed by `place_details__small` "(reviews)":
                     score out of 5 and the review count. Destination pages also list their
                     attractions as the same kind of cards, grouped by area.
Flow: region pages -> destinations per prefecture -> (only for places still unmatched) destination
pages of that prefecture for attractions -> match -> fetch the header of each matched page for
the authoritative score and review count.

Usage:
  python3 pipeline/japan_guide.py            # polite fetch (cached; re-runs make zero requests)
  python3 pipeline/japan_guide.py --offline  # never touch the network; use the cache only
"""
import argparse
import html as htmllib
import re
import sys
import time
import unicodedata
from datetime import datetime, timezone
from urllib.error import HTTPError, URLError
from urllib.request import Request

try:
    from common import OUT_DIR, PIPELINE_DIR, load_json, save_json, urlopen
except ImportError:  # imported as pipeline.japan_guide
    from pipeline.common import OUT_DIR, PIPELINE_DIR, load_json, save_json, urlopen

BASE = "https://www.japan-guide.com"
USER_AGENT = "OkuTripPlanner/0.1 (personal hobby project; https://github.com/ipclucas/Oku)"
MIN_INTERVAL = 1.6  # seconds between requests
# Region pages (Hokkaido..Kyushu) plus the Okinawa page, which has no region page of its own.
# The value is the prefecture to assume when the page has no per-prefecture groups.
REGION_PAGES = {"/list/e%d.html" % n: None for n in range(1101, 1109)}
REGION_PAGES["/list/e1247.html"] = "Okinawa"
REGION_PAGES["/list/e1101.html"] = "Hokkaido"

PRIVATE_DIR = PIPELINE_DIR / "private"
CACHE = PRIVATE_DIR / "cache"
OVERRIDES_FILE = PIPELINE_DIR / "japan_guide_overrides.json"
PRIVATE_OUT = PRIVATE_DIR / "japan_guide.json"
BENCHMARK_OUT = OUT_DIR / "oku-benchmark-japan-guide.json"
URLS_OUT = PIPELINE_DIR / "enrichment" / "japan_guide_urls.json"
CATALOG = OUT_DIR / "catalog.json"

# --- small tables -----------------------------------------------------------------------------
# Our normalized name -> alternative normalized japan-guide names. Only add forms you have seen.
ALIASES = {
    "kawaguchiko": ["lake kawaguchi", "kawaguchiko"],
    "shirakawa": ["shirakawago", "shirakawago gokayama"],
    "hida furukawa": ["furukawa"],
    "omori iwami ginzan": ["iwami ginzan"],
    "ouchijuku": ["ouchi juku"],
    "gujo hachiman": ["gujo hachiman"],
}
# Places whose catalog prefecture is null: which prefecture to crawl and match in.
PREFECTURE_FALLBACK = {
    "gn:1859727": "Yamanashi",   # Kawaguchiko
    "gn:1864593": "Shiga",       # Chikubushima
}
# Trailing words ignored when comparing names.
SUFFIX_WORDS = {"shi", "machi", "cho", "mura", "onsen", "island", "city", "town", "village"}

# --- parsing ----------------------------------------------------------------------------------


def absolute(href):
    href = href.split("#")[0]
    if href.startswith("/"):
        return BASE + href
    return href


def decode(raw):
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        return raw.decode("utf-8", errors="replace")


def clean_text(fragment):
    text = re.sub(r"<[^>]+>", "", fragment)
    text = htmllib.unescape(text).replace("•", "")
    return re.sub(r"\s+", " ", text).strip()


def clean_prefecture(label):
    label = clean_text(label)
    label = re.sub(r"\s+(Prefecture|Metropolis)$", "", label)
    return label


_TOKEN = re.compile(
    r'(?P<cat><a class="spot_list__category__label"[^>]*>(?P<catname>.*?)</a>'
    r'|<span class="spot_list__category__label">(?P<catname2>.*?)</span>)'
    r'|(?P<spot>class="spot_list__spot o-card)',
    re.S,
)
_NAME = re.compile(r'<a class="spot_list__spot__name" href="([^"]+)">(.*?)</a>', re.S)
_VALUE = re.compile(r'class="user_ratings__value">([^<]*)<')


def parse_float(text):
    try:
        return float(text.strip())
    except (ValueError, AttributeError):
        return None


def parse_int(text):
    digits = re.sub(r"[^0-9]", "", text or "")
    return int(digits) if digits else None


def parse_cards(html):
    """Yield {url, name, score, beenThere, category, categoryIsPrefecture} for each card."""
    tokens = list(_TOKEN.finditer(html))
    category, is_pref, out = None, False, []
    for i, tok in enumerate(tokens):
        if tok.group("cat"):
            raw = tok.group("catname") if tok.group("catname") is not None else tok.group("catname2")
            category = clean_text(raw)
            is_pref = (tok.group("catname") is not None
                       and bool(re.search(r"(Prefecture|Metropolis)$|^Hokkaido$", category)))
            continue
        end = tokens[i + 1].start() if i + 1 < len(tokens) else len(html)
        chunk = html[tok.start():end]
        m = _NAME.search(chunk)
        if not m:
            continue
        values = _VALUE.findall(chunk)
        out.append({
            "url": absolute(m.group(1)),
            "name": clean_text(m.group(2)),
            "score": parse_float(values[0]) if values else None,
            "beenThere": parse_int(values[1]) if len(values) > 1 else None,
            "category": category,
            "categoryIsPrefecture": is_pref,
        })
    return out


def parse_region_page(html, default_prefecture=None):
    """-> [{url, name, prefecture, score, beenThere, type: 'destination'}]. Cards in a prefecture
    group get that prefecture; otherwise default_prefecture (single-prefecture pages) or skipped."""
    items = []
    seen = set()
    for card in parse_cards(html):
        if card["categoryIsPrefecture"]:
            pref = clean_prefecture(card["category"])
        elif default_prefecture:
            pref = default_prefecture
        else:
            continue
        if card["url"] in seen:
            continue
        seen.add(card["url"])
        items.append({
            "url": card["url"], "name": card["name"], "prefecture": pref,
            "score": card["score"], "beenThere": card["beenThere"], "type": "destination",
        })
    return items


def parse_destination_attractions(html, prefecture):
    """Attraction cards on a destination page. Side-trip and event groups can lie outside the
    destination's prefecture, so those get prefecture None. Duplicates (top-rated groups) are merged."""
    seen, items = set(), []
    for card in parse_cards(html):
        if card["url"] in seen:
            continue
        seen.add(card["url"])
        label = (card["category"] or "").lower()
        local = not (label.startswith("side trip") or label.startswith("event") or "nearby" in label)
        items.append({
            "url": card["url"], "name": card["name"], "prefecture": prefecture if local else None,
            "score": card["score"], "beenThere": card["beenThere"], "type": "attraction",
        })
    return items


_HEADER = re.compile(
    r'class="place_details__number">\s*(\d(?:\.\d+)?)\s*</span>\s*'
    r'<span class="place_details__small">\s*\(([\d,]+)\)\s*</span>',
    re.S,
)


def parse_header(html):
    """-> {name, score, reviews} from a destination/attraction page header (score may be None)."""
    title = re.search(r'<h1 class="page_title__title">(.*?)</h1>', html, re.S)
    m = _HEADER.search(html)
    return {
        "name": clean_text(title.group(1)) if title else None,
        "score": float(m.group(1)) if m else None,
        "reviews": parse_int(m.group(2)) if m else None,
    }


# --- matching ---------------------------------------------------------------------------------


def norm(name):
    """Lowercase, strip macrons/parentheticals/hyphens/spaces' effect and trailing -shi/-machi/Onsen/Island."""
    s = unicodedata.normalize("NFKD", name or "")
    s = "".join(c for c in s if not unicodedata.combining(c)).lower()
    s = s.replace("ō", "o")
    s = re.sub(r"\([^)]*\)", " ", s)
    words = re.findall(r"[a-z0-9]+", s)
    words = ["mt" if w in ("mount", "mt") else w for w in words]
    while len(words) > 1 and words[-1] in SUFFIX_WORDS:
        words.pop()
    # hyphens/spaces do not matter: "Hida-Furukawa" == "Hida Furukawa" == "Hidafurukawa"
    return "".join(words)


def alias_names(place):
    """Normalized alternative names for a place, from the alias table (keyed on its normalized name,
    also on its name with a parenthetical kept as words, e.g. 'Omori (Iwami Ginzan)')."""
    keys = {norm(place["name"]), norm(re.sub(r"[()]", " ", place["name"]))}
    out = []
    for key, aliases in ALIASES.items():
        if norm(key) in keys:
            out.extend(norm(a) for a in aliases)
    return out


def place_prefecture(place):
    return place.get("prefecture") or PREFECTURE_FALLBACK.get(place["id"])


def type_preference(kind):
    return "attraction" if kind == "spot" else "destination"


def _pick(candidates, place):
    """Reduce same-name candidates to one, or None if ambiguous."""
    if not candidates:
        return None
    pref = type_preference(place.get("kind"))
    preferred = [c for c in candidates if c["type"] == pref]
    pool = preferred or candidates
    urls = {c["url"] for c in pool}
    if len(urls) == 1:
        return pool[0]
    return None


def match_place(place, index):
    """Return (entry, matchedBy) or (None, None). Never guesses between several candidates."""
    pref = place_prefecture(place)
    for matched_by, wanted in (("exact", {norm(place["name"])}), ("alias", set(alias_names(place)))):
        if not wanted:
            continue
        named = [e for e in index if norm(e["name"]) in wanted]
        same = [e for e in named if pref and e.get("prefecture") == pref]
        hit = _pick(same, place)
        if hit:
            return hit, matched_by
        if same:
            continue  # ambiguous inside the prefecture: do not fall back to elsewhere
        unknown = [e for e in named if e.get("prefecture") is None]
        hit = _pick(unknown, place)
        if hit:
            return hit, matched_by
    return None, None


def apply_override(place_id, overrides, index):
    """-> ('skip', None) for a null override, ('url', entry-ish) for a URL, or (None, None)."""
    if place_id not in overrides:
        return None, None
    url = overrides[place_id]
    if url is None:
        return "skip", None
    url = absolute(url)
    for e in index:
        if e["url"] == url:
            return "url", e
    return "url", {"url": url, "name": None, "prefecture": None, "score": None, "type": "attraction"}


# --- fetching ---------------------------------------------------------------------------------


class Fetcher:
    def __init__(self, offline=False):
        self.offline = offline
        self.requests = 0
        self._last = 0.0

    def path(self, url):
        slug = re.sub(r"[^A-Za-z0-9]+", "_", url.replace(BASE, "").strip("/")) or "index"
        return CACHE / (slug + ".html")

    def get(self, url):
        """HTML text for a url from the cache, else one polite request. None if unavailable."""
        url = absolute(url)
        path = self.path(url)
        if path.exists():
            data = path.read_bytes()
            return decode(data) if data else None
        if self.offline:
            return None
        wait = MIN_INTERVAL - (time.monotonic() - self._last)
        if wait > 0:
            time.sleep(wait)
        CACHE.mkdir(parents=True, exist_ok=True)
        self._last = time.monotonic()
        self.requests += 1
        req = Request(url, headers={"User-Agent": USER_AGENT})
        try:
            with urlopen(req) as resp:
                raw = resp.read()
        except HTTPError as err:
            if err.code == 404:
                path.write_bytes(b"")
            print("  %s -> HTTP %s" % (url, err.code), file=sys.stderr)
            return None
        except URLError as err:
            print("  %s -> %s" % (url, err), file=sys.stderr)
            return None
        path.write_bytes(raw)
        return decode(raw)


# --- main -------------------------------------------------------------------------------------


def build(places, overrides, fetcher):
    wanted_prefs = {place_prefecture(p) for p in places} - {None}
    dest_index = {}
    for region, default_pref in REGION_PAGES.items():
        html = fetcher.get(region)
        if not html:
            continue
        for item in parse_region_page(html, default_pref):
            if item["prefecture"] in wanted_prefs:
                dest_index[item["url"]] = item
    index = list(dest_index.values())

    results, unmatched = {}, []
    crawled_prefs = set()
    pending = []
    for place in places:
        results[place["id"]] = None
        pending.append(place)

    def run_matching(candidates):
        still = []
        for place in candidates:
            kind, ov = apply_override(place["id"], overrides, index)
            if kind == "skip":
                continue
            if kind == "url":
                results[place["id"]] = (ov, "override")
                continue
            entry, how = match_place(place, index)
            if entry:
                results[place["id"]] = (entry, how)
            else:
                still.append(place)
        return still

    pending = run_matching(pending)
    # Attractions: only crawl destination pages of prefectures that still have unmatched places.
    for place in pending:
        pref = place_prefecture(place)
        if not pref or pref in crawled_prefs:
            continue
        crawled_prefs.add(pref)
        for dest in [d for d in dest_index.values() if d["prefecture"] == pref]:
            html = fetcher.get(dest["url"])
            if html:
                for att in parse_destination_attractions(html, pref):
                    if att["url"] not in dest_index and att["url"] not in {i["url"] for i in index}:
                        index.append(att)
    run_matching(pending)

    # Authoritative score and review count from each matched page's header.
    private = {}
    for place in places:
        res = results.get(place["id"])
        if not res:
            unmatched.append(place["name"])
            continue
        entry, how = res
        header = {"name": None, "score": None, "reviews": None}
        html = fetcher.get(entry["url"])
        if html:
            header = parse_header(html)
        private[place["id"]] = {
            "url": entry["url"],
            "name": header["name"] or entry.get("name"),
            "type": entry["type"],
            "score": header["score"] if header["score"] is not None else None,
            "reviews": header["reviews"],
            "matchedBy": how,
        }
    return index, private, unmatched


def write_outputs(private):
    save_json(PRIVATE_OUT, private)
    fetched_at = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    rated = {
        pid: {"score": v["score"], "reviews": v["reviews"], "url": v["url"]}
        for pid, v in private.items() if v["score"] is not None
    }
    save_json(BENCHMARK_OUT, {
        "schemaVersion": 1, "kind": "oku-benchmark", "source": "japan-guide.com",
        "fetchedAt": fetched_at, "places": rated,
    })
    save_json(URLS_OUT, {pid: v["url"] for pid, v in sorted(private.items())})


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--offline", action="store_true", help="use the cache only; no requests")
    args = ap.parse_args(argv)

    catalog = load_json(CATALOG)
    if not catalog:
        raise SystemExit("Missing %s; run pipeline/build.py first" % CATALOG)
    places = catalog["places"]
    overrides = load_json(OVERRIDES_FILE, default={}) or {}

    fetcher = Fetcher(offline=args.offline)
    index, private, unmatched = build(places, overrides, fetcher)
    write_outputs(private)

    print("japan-guide: %d requests, %d index entries" % (fetcher.requests, len(index)))
    print("matched %d / %d, unmatched %d" % (len(private), len(places), len(unmatched)))
    if unmatched:
        print("unmatched: " + ", ".join(unmatched))


if __name__ == "__main__":
    main()
