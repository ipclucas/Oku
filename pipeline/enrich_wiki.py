"""Enrich catalog places with English Wikipedia data and Commons photos.

Reads pipeline/out/catalog.json, writes pipeline/enrichment/wiki.json (keyed by place id):
  article (title/url/description/extract or null), pageviews (avg monthly, last 12 full months),
  photos (0-4: the place's lead image + famous nearby landmarks, each with licence credit).

Every raw HTTP response is cached under pipeline/cache/wiki/, so a re-run makes no network calls.
Requests are sequential and rate-limited (Wikimedia etiquette).

  python3 pipeline/enrich_wiki.py            # all places
  python3 pipeline/enrich_wiki.py gn:1853992 # only the given ids (merged into the existing file)
"""
import hashlib
import html
import json
import math
import re
import sys
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from datetime import date

from common import PIPELINE_DIR, load_json, save_json, urlopen

CATALOG_FILE = PIPELINE_DIR / "out" / "catalog.json"
OUT_FILE = PIPELINE_DIR / "enrichment" / "wiki.json"
CACHE_DIR = PIPELINE_DIR / "cache" / "wiki"

USER_AGENT = "OkuTripPlanner/0.1 (personal hobby project; https://github.com/ipclucas/Oku)"
API = "https://en.wikipedia.org/w/api.php"
COMMONS_API = "https://commons.wikimedia.org/w/api.php"
PAGEVIEWS = "https://wikimedia.org/api/rest_v1/metrics/pageviews/per-article/en.wikipedia/all-access/user/%s/monthly/%s/%s"
REQUEST_DELAY_S = 0.15

# --- tunables -------------------------------------------------------------------------------
GEOSEARCH_MAX_M = 10000                  # API maximum radius
ARTICLE_MAX_KM = 20.0                    # accepted article must be this close to the place
LANDMARK_RADIUS_KM = {"city": 15.0}      # per place kind; anything else uses the default
LANDMARK_RADIUS_DEFAULT_KM = 8.0         # (both clamped to GEOSEARCH_MAX_M by the geosearch itself)
MAX_PHOTOS = 4                           # lead image + landmarks
MAX_LANDMARK_CANDIDATES = 20             # nearest N filtered candidates get a pageviews lookup
THUMB_WIDTH = 640
EXTRACT_SENTENCES = 2

# Landmark exclusion: matched case-insensitively as whole words against title / description.
EXCLUDE_TITLE_KEYWORDS = [
    "station", "line", "school", "university", "college", "hospital", "district", "subprefecture",
    "prefecture", "expressway", "national route", "airport", "co.", "ltd", "corporation", "company",
    "ward", "football club", "f.c.", "list of", "municipal", "county", "terminal", "tunnel", "dam",
    "case", "incident", "battle", "siege", "assassination", "fire", "landslide", "eruption", "eruptions",
    "roller coaster", "domain", "flight", "typhoon", "accident", "interchange", "bridge line",
]
EXCLUDE_DESC_KEYWORDS = [
    "railway", "railroad", "station", "line", "school", "university", "college", "hospital",
    "company", "corporation", "airline", "expressway", "highway", "football", "baseball", "club",
    "district", "subprefecture", "municipality", "special ward", "bus", "tram", "disambiguation",
    "terminal", "tunnel", "dam", "interchange", "junction", "incident", "politician", "footballer", "singer", "actor", "actress", "manga", "anime", "television",
]
# "City in X Prefecture", "Town in ...", "Village of ..." etc. => administrative article
ADMIN_DESC_RE = re.compile(
    r"\b(city|town|village|ward|neighbou?rhood|suburb|locality|settlement|commune)\s+(in|of|on)\b", re.I)

# Image file names that are almost never a photo of the place.
BAD_FILE_RE = re.compile(
    r"(?<![a-z])(map|flag|emblem|logo|symbol|locator|seal|icon|coat|signature|diagram|plan)(?![a-z])", re.I)
BAD_FILE_EXT = (".svg", ".gif", ".tif", ".tiff", ".pdf", ".ogg", ".webm", ".ogv", ".djvu")

LICENSE_ALLOW_RE = re.compile(r"^(cc[ -]?by|cc[ -]?0|cc0|public domain|pd[ -]|pd$|gfdl|attribution|free art)", re.I)
LICENSE_DENY_RE = re.compile(r"(fair use|non-?free|\bnc\b|-nc\b| nc |-nd\b|all rights reserved|copyrighted|no known)", re.I)

# Aliases: normalized place name -> extra article titles to try.
ALIASES = {
    "kawaguchiko": ["Lake Kawaguchi", "Kawaguchiko"],
    "oshinohakkai": ["Oshino Hakkai", "Oshino, Yamanashi"],
    "omoriiwamiginzan": ["Iwami Ginzan Silver Mine", "Ōmori, Shimane"],
    "sadoisland": ["Sado Island"],
    "ogiisland": ["Ogijima"],
    "kouriisland": ["Kouri Island"],
    "kinosaki": ["Kinosaki Onsen"],
    "chikubushima": ["Chikubu Island", "Chikubushima"],
    "unzenonsen": ["Unzen Onsen", "Unzen, Nagasaki"],
    "gujohachiman": ["Gujō Hachiman", "Gujō, Gifu"],
    "mountgassan": ["Mount Gassan", "Gassan"],
    "yamanobenomichi": ["Yamanobe no Michi"],
    "tottorisanddunes": ["Tottori Sand Dunes"],
    "kyotango": ["Kyōtango, Kyoto"],
    "ouchijuku": ["Ōuchi-juku"],
    "ginzanonsen": ["Ginzan Onsen"],
    "tsumago": ["Tsumago-juku", "Tsumago-juku"], "magome": ["Magome-juku"], "narai": ["Narai-juku"],
    "yamadera": ["Risshaku-ji", "Yamadera, Yamagata"],
}

PREFECTURES = {
    "hokkaido", "aomori", "iwate", "miyagi", "akita", "yamagata", "fukushima", "ibaraki", "tochigi",
    "gunma", "saitama", "chiba", "tokyo", "kanagawa", "niigata", "toyama", "ishikawa", "fukui",
    "yamanashi", "nagano", "gifu", "shizuoka", "aichi", "mie", "shiga", "kyoto", "osaka", "hyogo",
    "nara", "wakayama", "tottori", "shimane", "okayama", "hiroshima", "yamaguchi", "tokushima",
    "kagawa", "ehime", "kochi", "fukuoka", "saga", "nagasaki", "kumamoto", "oita", "miyazaki",
    "kagoshima", "okinawa",
}
TYPE_WORDS = {"town", "city", "village", "island", "area", "ward", "district", "prefecture", "japan"}


# --- pure helpers (unit-tested) --------------------------------------------------------------
def _fold(s):
    s = unicodedata.normalize("NFKD", s)
    return "".join(c for c in s if not unicodedata.combining(c)).lower()


def normalize_title(title, prefecture=None):
    """Lower-case, no macrons/hyphens/spaces; drops ', <Prefecture>', ' (town)', ' (Gifu)' suffixes."""
    t = _fold(title).strip()
    prefs = set(PREFECTURES)
    if prefecture:
        prefs.add(_fold(prefecture))
    m = re.match(r"^(.*?)\s*\(([^)]*)\)\s*$", t)
    if m and (m.group(2).strip() in prefs or m.group(2).strip() in TYPE_WORDS):
        t = m.group(1)
    m = re.match(r"^(.*?),\s*([^,]+)$", t)
    if m and (m.group(2).strip() in prefs):
        t = m.group(1)
    m = re.match(r"^(.*?)\s*\(([^)]*)\)\s*$", t)
    if m and (m.group(2).strip() in prefs or m.group(2).strip() in TYPE_WORDS):
        t = m.group(1)
    t = re.sub(r"\bprefecture\b", "", t)
    return re.sub(r"[^a-z0-9]", "", t)


def haversine_km(lat1, lon1, lat2, lon2):
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dphi, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dphi / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 6371.0088 * 2 * math.asin(math.sqrt(a))


def name_variants(name):
    """Normalized names a matching article may carry: the name itself, a '(...)'-free form, aliases."""
    base = normalize_title(name)
    out = {base}
    stripped = re.sub(r"\s*\([^)]*\)", "", name)
    out.add(normalize_title(stripped))
    for alias in ALIASES.get(base, []):
        out.add(normalize_title(alias))
    out.discard("")
    return out


def match_rank(place, cand):
    """Lower is better; None = not acceptable. cand: {title, description, lat, lon, disambig}."""
    title = cand["title"]
    desc = (cand.get("description") or "")
    if cand.get("disambig") or "disambiguation" in desc.lower():
        return None
    if cand.get("lat") is None or cand.get("lon") is None:
        return None
    if haversine_km(place["lat"], place["lon"], cand["lat"], cand["lon"]) > ARTICLE_MAX_KM:
        return None
    pname = place["name"]
    if re.search(r"\bprefecture$", _fold(title).strip()) and "prefecture" not in _fold(pname):
        return None
    if normalize_title(title, place.get("prefecture")) not in name_variants(pname):
        return None
    if title == pname:
        return 0
    if _fold(title) == _fold(pname):
        return 1
    if re.sub(r"[^a-z0-9]", "", _fold(title)) == re.sub(r"[^a-z0-9]", "", _fold(pname)):
        return 1
    return 2


def accept_article(place, cands):
    """Best acceptable candidate (rank, then distance) or None."""
    best = None
    for c in cands:
        r = match_rank(place, c)
        if r is None:
            continue
        key = (r, haversine_km(place["lat"], place["lon"], c["lat"], c["lon"]))
        if best is None or key < best[0]:
            best = (key, c)
    return best[1] if best else None


def _kw_re(words):
    return re.compile(r"(?<![a-z])(" + "|".join(re.escape(w) for w in words) + r")(?![a-z])", re.I)


_TITLE_EXCL = _kw_re(EXCLUDE_TITLE_KEYWORDS)
_DESC_EXCL = _kw_re(EXCLUDE_DESC_KEYWORDS)


def is_excluded_landmark(title, description):
    """True for administrative/municipal articles, stations, lines, schools, companies, etc."""
    if _TITLE_EXCL.search(title or ""):
        return True
    d = description or ""
    return bool(_DESC_EXCL.search(d) or ADMIN_DESC_RE.search(d))


def bad_file_name(file_name):
    n = file_name.lower()
    return n.endswith(BAD_FILE_EXT) or bool(BAD_FILE_RE.search(re.sub(r"^file:", "", n)))


def strip_html(s):
    s = re.sub(r"<[^>]+>", "", s or "")
    return re.sub(r"\s+", " ", html.unescape(s)).strip()


def _meta(ext, key):
    return strip_html((ext.get(key) or {}).get("value", ""))


def license_ok(ext):
    """True only for clearly free licences. ext = imageinfo extmetadata."""
    if _meta(ext, "NonFree").lower() in ("true", "1", "yes"):
        return False
    lic = _meta(ext, "LicenseShortName")
    terms = _meta(ext, "UsageTerms")
    if not lic:
        return False
    if LICENSE_DENY_RE.search(lic) or LICENSE_DENY_RE.search(terms):
        return False
    return bool(LICENSE_ALLOW_RE.match(lic))


def thumb_src(url):
    """Canonical upload.wikimedia.org thumbnail URL (API returns thumb.wikimedia.org + tracking query)."""
    return url.split("?")[0].replace("//thumb.wikimedia.org/", "//upload.wikimedia.org/")


def credit_line(ext):
    author = _meta(ext, "Artist") or _meta(ext, "Credit") or "Wikimedia Commons contributor"
    half = len(author) // 2
    if half and len(author) % 2 == 0 and author[:half] == author[half:]:
        author = author[:half]            # "Unknown authorUnknown author"
    if len(author) > 80:
        author = author[:77].rstrip() + "..."
    return "%s · %s" % (author, _meta(ext, "LicenseShortName"))


def wiki_url(title):
    return "https://en.wikipedia.org/wiki/" + urllib.parse.quote(title.replace(" ", "_"), safe="_(),'!*~:")


def months_window(today=None):
    """(start, end) YYYYMMDD strings covering the last 12 full calendar months."""
    t = today or date.today()
    y, m = t.year, t.month
    end_y, end_m = (y, m - 1) if m > 1 else (y - 1, 12)
    start_y, start_m = end_y - 1, end_m + 1
    if start_m == 13:
        start_y, start_m = end_y, 1
    last_day = (date(end_y + (end_m == 12), end_m % 12 + 1, 1) - date.resolution).day
    return "%04d%02d01" % (start_y, start_m), "%04d%02d%02d" % (end_y, end_m, last_day)


# --- cached HTTP -----------------------------------------------------------------------------
_last_request = [0.0]


def cached_get(url, accept_404=False):
    """GET with on-disk cache; returns parsed JSON (or None for an accepted 404)."""
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    path = CACHE_DIR / (hashlib.sha1(url.encode()).hexdigest() + ".json")
    if path.exists():
        data = json.loads(path.read_text(encoding="utf-8"))
        return data.get("__body") if "__body" in data and data.get("__cache") else data
    for attempt in range(6):
        wait = REQUEST_DELAY_S - (time.time() - _last_request[0])
        if wait > 0:
            time.sleep(wait)
        req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/json"})
        try:
            with urlopen(req) as resp:
                body = json.loads(resp.read().decode("utf-8"))
            _last_request[0] = time.time()
        except urllib.error.HTTPError as e:
            _last_request[0] = time.time()
            if e.code == 404 and accept_404:
                path.write_text(json.dumps({"__cache": 1, "__body": None}), encoding="utf-8")
                return None
            if e.code in (429, 500, 502, 503, 504):
                time.sleep(2 + 3 * attempt)
                continue
            raise
        if isinstance(body, dict) and (body.get("error") or {}).get("code") == "maxlag":
            time.sleep(5)
            continue
        path.write_text(json.dumps({"__cache": 1, "__body": body}, ensure_ascii=False), encoding="utf-8")
        return body
    raise SystemExit("giving up on %s" % url)


def api_query(base=API, **params):
    """Action API query following 'continue'; returns merged {pageid: page} (and raw pages list)."""
    params = dict(params, action="query", format="json", formatversion="2", maxlag="5")
    pages = {}
    cont = {}
    for _ in range(8):
        q = dict(params, **cont)
        url = base + "?" + urllib.parse.urlencode(sorted(q.items()))
        body = cached_get(url)
        for p in (body.get("query") or {}).get("pages", []):
            cur = pages.setdefault(p.get("pageid", p.get("title")), {})
            for k, v in p.items():
                if isinstance(v, list) and isinstance(cur.get(k), list):
                    cur[k] = cur[k] + v
                else:
                    cur[k] = v
        if "continue" not in body:
            break
        cont = body["continue"]
    return pages


PAGE_PROPS = dict(prop="coordinates|pageimages|description|pageprops", coprimary="primary", colimit="max",
                  piprop="name", pilimit="max", ppprop="disambiguation")


def to_cand(p):
    co = (p.get("coordinates") or [{}])[0]
    return {"title": p["title"], "description": p.get("description") or "", "lat": co.get("lat"),
            "lon": co.get("lon"), "disambig": "disambiguation" in (p.get("pageprops") or {}),
            "image": p.get("pageimage")}


def geosearch(lat, lon):
    pages = api_query(generator="geosearch", ggscoord="%s|%s" % (lat, lon), ggsradius=GEOSEARCH_MAX_M,
                      ggslimit=100, ggsnamespace=0, **PAGE_PROPS)
    return [to_cand(p) for p in pages.values() if p.get("coordinates")]


def search_cands(query):
    pages = api_query(generator="search", gsrsearch=query, gsrlimit=8, gsrnamespace=0, **PAGE_PROPS)
    return [to_cand(p) for p in pages.values()]


def title_cands(titles):
    pages = api_query(titles="|".join(titles), redirects=1, **PAGE_PROPS)
    return [to_cand(p) for p in pages.values() if not p.get("missing")]


def find_article(place, nearby):
    # Manual pin (wiki_overrides.json: place id -> article title) beats every automatic rule.
    forced = load_json(PIPELINE_DIR / "wiki_overrides.json", default={}).get(place["id"])
    if forced:
        cands = title_cands([forced])
        if cands:
            return cands[0]
    c = accept_article(place, nearby)
    if c:
        return c
    name = re.sub(r"\s*\([^)]*\)", "", place["name"]).strip()
    queries = []
    if place.get("prefecture"):
        queries.append('"%s" %s' % (name, place["prefecture"]))
    queries.append('"%s" Japan' % name)
    queries.append(name)
    for alias in ALIASES.get(normalize_title(place["name"]), []):
        queries.append(alias)
    # exact titles first (cheap, handles aliases and redirects)
    exact = [place["name"], name] + ALIASES.get(normalize_title(place["name"]), [])
    if place.get("prefecture"):
        exact += ["%s, %s" % (name, place["prefecture"])]
    c = accept_article(place, title_cands(list(dict.fromkeys(exact))[:50]))
    if c:
        return c
    for q in queries:
        c = accept_article(place, search_cands(q))
        if c:
            return c
    return None


def article_extract(title):
    pages = api_query(titles=title, redirects=1, prop="extracts", exintro=1, explaintext=1,
                      exsentences=EXTRACT_SENTENCES)
    for p in pages.values():
        ex = re.sub(r"\s+", " ", p.get("extract") or "").strip()
        return ex
    return ""


def avg_monthly_views(title):
    start, end = months_window()
    url = PAGEVIEWS % (urllib.parse.quote(title.replace(" ", "_"), safe=""), start, end)
    body = cached_get(url, accept_404=True)
    items = (body or {}).get("items") or []
    if not items:
        return 0
    return round(sum(i["views"] for i in items) / 12)


def total_monthly_views(title):
    """Article views plus its same-name redirects. Many Japanese town articles were renamed recently
    ("Hikone, Shiga" -> "Hikone"), and most of the last year's traffic still sits on the old title."""
    pages = api_query(titles=title, prop="redirects", rdlimit="max", rdnamespace=0)
    base = normalize_title(title)
    redirects = [r["title"] for p in pages.values() for r in p.get("redirects") or []]
    variants = [title] + [r for r in redirects if normalize_title(r) == base]
    return sum(avg_monthly_views(t) for t in dict.fromkeys(variants))


def file_info(file_name):
    """Photo dict for a Commons file, or None if not a free photo."""
    if bad_file_name(file_name):
        return None
    pages = api_query(COMMONS_API, titles="File:" + file_name, prop="imageinfo",
                      iiprop="url|extmetadata", iiurlwidth=THUMB_WIDTH)
    for p in pages.values():
        ii = (p.get("imageinfo") or [None])[0]
        if not ii or not ii.get("thumburl"):
            continue
        ext = ii.get("extmetadata") or {}
        if not license_ok(ext):
            return None
        return {"src": thumb_src(ii["thumburl"]), "credit": credit_line(ext), "sourceUrl": ii.get("descriptionurl")
                or "https://commons.wikimedia.org/wiki/File:" + urllib.parse.quote(file_name.replace(" ", "_"))}
    return None


def landmark_radius(place):
    return min(LANDMARK_RADIUS_KM.get(place["kind"], LANDMARK_RADIUS_DEFAULT_KM), GEOSEARCH_MAX_M / 1000)


def enrich_place(place):
    nearby = geosearch(place["lat"], place["lon"])
    art = find_article(place, nearby)
    result = {"article": None, "pageviews": 0, "photos": []}
    used_files, own_norm = set(), set()
    photos = []
    if art:
        result["article"] = {"title": art["title"], "url": wiki_url(art["title"]),
                             "description": art["description"], "extract": article_extract(art["title"])}
        result["pageviews"] = total_monthly_views(art["title"])
        own_norm = {normalize_title(art["title"], place.get("prefecture"))}
        if art.get("image") is None:  # title-based lookups carry the lead image too, search ones may not
            for c in title_cands([art["title"]]):
                if c["title"] == art["title"]:
                    art["image"] = c.get("image")
        if art.get("image"):
            info = file_info(art["image"])
            if info:
                used_files.add(art["image"])
                photos.append(dict(info, caption=place["name"], articleUrl=wiki_url(art["title"])))
    own_norm |= name_variants(place["name"])
    radius = landmark_radius(place)
    cands = []
    for c in nearby:
        if not c.get("image") or c["disambig"]:
            continue
        if normalize_title(c["title"], place.get("prefecture")) in own_norm:
            continue
        if is_excluded_landmark(c["title"], c["description"]):
            continue
        d = haversine_km(place["lat"], place["lon"], c["lat"], c["lon"])
        if d <= radius:
            cands.append((d, c))
    cands.sort(key=lambda x: x[0])
    scored = [(avg_monthly_views(c["title"]), -d, c) for d, c in cands[:MAX_LANDMARK_CANDIDATES]]
    scored.sort(key=lambda x: (x[0], x[1]), reverse=True)
    for views, _, c in scored:
        if len(photos) >= MAX_PHOTOS:
            break
        if c["image"] in used_files:
            continue
        info = file_info(c["image"])
        if not info:
            continue
        used_files.add(c["image"])
        photos.append(dict(info, caption=c["title"], articleUrl=wiki_url(c["title"])))
    for p in photos:
        result["photos"].append({k: p[k] for k in ("src", "caption", "credit", "sourceUrl", "articleUrl")})
    return result


def main(argv):
    catalog = load_json(CATALOG_FILE)
    if not catalog:
        raise SystemExit("missing %s (run build.py first)" % CATALOG_FILE)
    only = set(argv)
    out = load_json(OUT_FILE, default={}) if only else {}
    places = [p for p in catalog["places"] if not only or p["id"] in only]
    for i, place in enumerate(places, 1):
        out[place["id"]] = enrich_place(place)
        a = out[place["id"]]["article"]
        print("[%d/%d] %s -> %s (%d views, %d photos)" % (
            i, len(places), place["name"], a["title"] if a else None, out[place["id"]]["pageviews"],
            len(out[place["id"]]["photos"])), flush=True)
    save_json(OUT_FILE, dict(sorted(out.items())))
    print("wrote", OUT_FILE)


if __name__ == "__main__":
    main(sys.argv[1:])
