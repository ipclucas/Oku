"""Nearest fast-transport hub (Shinkansen station or major airport) for every catalog place.

Writes pipeline/enrichment/hubs.json (list of hubs) and pipeline/enrichment/access.json
({placeId: {hub, kind, km}}), straight-line distance. Wikidata responses are cached under
pipeline/cache/wiki/ so a re-run makes no network calls.

  python3 pipeline/enrich_access.py
"""
import re
import urllib.parse

from common import PIPELINE_DIR, load_json, save_json
from enrich_wiki import cached_get, haversine_km

CATALOG_FILE = PIPELINE_DIR / "out" / "catalog.json"
HUBS_FILE = PIPELINE_DIR / "enrichment" / "hubs.json"
ACCESS_FILE = PIPELINE_DIR / "enrichment" / "access.json"
SPARQL = "https://query.wikidata.org/sparql"
# Not usable hubs: depots/bases that carry a station label, and Hokkaido stations still under construction.
EXCLUDE_NAMES = {"Shin-Naka-Oguni Signal Base", "Shin-Otaru Station", "Shin-Yakumo Station"}
DEDUPE_KM = 1.5   # same-named stations closer than this are one hub

QUERY = """
SELECT DISTINCT ?s ?sLabel ?coord ?lineLabel WHERE {
  ?s wdt:P81|wdt:P1192 ?line .
  ?s wdt:P31/wdt:P279* wd:Q55488 ; wdt:P17 wd:Q17 ; wdt:P625 ?coord .
  ?line rdfs:label ?lineLabel .
  FILTER(LANG(?lineLabel) = "en" && CONTAINS(?lineLabel, "Shinkansen") && !CONTAINS(?lineLabel, "Chūō"))
  ?s rdfs:label ?sLabel . FILTER(LANG(?sLabel) = "en")
}
"""

AIRPORTS = [  # busy domestic airports (name, lat, lon)
    ("Tokyo Haneda Airport", 35.5494, 139.7798), ("Narita International Airport", 35.7720, 140.3929),
    ("Kansai International Airport", 34.4347, 135.2440), ("Osaka Itami Airport", 34.7855, 135.4382),
    ("Chubu Centrair International Airport", 34.8584, 136.8054), ("Fukuoka Airport", 33.5859, 130.4507),
    ("New Chitose Airport", 42.7752, 141.6923), ("Naha Airport", 26.1958, 127.6459),
    ("Sendai Airport", 38.1397, 140.9170), ("Hiroshima Airport", 34.4361, 132.9194),
    ("Kagoshima Airport", 31.8034, 130.7195), ("Kumamoto Airport", 32.8373, 130.8551),
    ("Nagasaki Airport", 32.9169, 129.9136), ("Matsuyama Airport", 33.8272, 132.6997),
    ("Takamatsu Airport", 34.2142, 134.0156), ("Kochi Ryoma Airport", 33.5461, 133.6694),
    ("Komatsu Airport", 36.3946, 136.4065), ("Toyama Airport", 36.6483, 137.1875),
    ("Okayama Airport", 34.7569, 133.8553), ("Hakodate Airport", 41.7700, 140.8219),
    ("Aomori Airport", 40.7347, 140.6908), ("Akita Airport", 39.6156, 140.2186),
    ("Izumo Airport", 35.4136, 132.8900), ("Yonago Kitaro Airport", 35.4922, 133.2358),
    ("Oita Airport", 33.4794, 131.7372), ("Miyazaki Airport", 31.8772, 131.4486),
    # regional airports with regular flights to/from Tokyo
    ("Asahikawa Airport", 43.6708, 142.4475), ("Tokachi-Obihiro Airport", 42.7333, 143.2172),
    ("Kushiro Airport", 43.0411, 144.1928), ("Memanbetsu Airport", 43.8806, 144.1642),
    ("Wakkanai Airport", 45.4042, 141.8008), ("Misawa Airport", 40.7033, 141.3683),
    ("Odate-Noshiro Airport", 40.1919, 140.3714), ("Hanamaki Airport", 39.4286, 141.1350),
    ("Yamagata Airport", 38.4119, 140.3714), ("Shonai Airport", 38.8122, 139.7869),
    ("Niigata Airport", 37.9558, 139.1206), ("Noto Airport", 37.2931, 136.9619),
    ("Nanki-Shirahama Airport", 33.6622, 135.3644), ("Tottori Sand Dunes Conan Airport", 35.5300, 134.1667),
    ("Iwami Airport", 34.6764, 131.7903), ("Yamaguchi Ube Airport", 33.9300, 131.2786),
    ("Tokushima Airport", 34.1328, 134.6067), ("Kitakyushu Airport", 33.8458, 131.0350),
    ("Saga Airport", 33.1497, 130.3022), ("Ishigaki Airport", 24.3964, 124.2450),
    ("Miyako Airport", 24.7828, 125.2950), ("Amami Airport", 28.4306, 129.7125),
]


def parse_point(wkt):
    m = re.match(r"Point\(\s*([-\d.eE+]+)\s+([-\d.eE+]+)\s*\)", wkt)
    return (float(m.group(2)), float(m.group(1))) if m else None


def clean_name(name):
    """'JR Central Tokyo Station' -> 'Tokyo Station'; '(Tōkaidō Shinkansen)' and odd hyphens dropped."""
    name = name.replace("\u2010", "-").replace("\u2011", "-")
    name = re.sub(r"^JR\s+(?:(?:Central|East|West|Kyushu|Hokkaido|Shikoku)\s+)?", "", name)
    name = re.sub(r"\s*\([^)]*\)\s*$", "", name)
    return re.sub(r"\s+", " ", name).strip()


def dedupe_hubs(rows):
    """rows: [(name, lat, lon)] -> unique hubs (same name within DEDUPE_KM merged)."""
    out = []
    for name, lat, lon in rows:
        name = clean_name(name)
        if name in EXCLUDE_NAMES:
            continue
        if any(h["name"] == name and haversine_km(lat, lon, h["lat"], h["lon"]) < DEDUPE_KM for h in out):
            continue
        out.append({"name": name, "kind": "shinkansen", "lat": round(lat, 5), "lon": round(lon, 5)})
    return sorted(out, key=lambda h: h["name"])


def fetch_shinkansen():
    url = SPARQL + "?" + urllib.parse.urlencode({"query": QUERY, "format": "json"})
    body = cached_get(url)
    rows, lines = [], set()
    for b in body["results"]["bindings"]:
        pt = parse_point(b["coord"]["value"])
        if pt:
            rows.append((b["sLabel"]["value"], pt[0], pt[1]))
            lines.add(b["lineLabel"]["value"])
    return dedupe_hubs(rows), sorted(lines)


def nearest_hub(lat, lon, hubs):
    best = min(hubs, key=lambda h: haversine_km(lat, lon, h["lat"], h["lon"]))
    return {"hub": best["name"], "kind": best["kind"],
            "km": round(haversine_km(lat, lon, best["lat"], best["lon"]), 1)}


def main():
    catalog = load_json(CATALOG_FILE)
    shinkansen, lines = fetch_shinkansen()
    print("Shinkansen stations: %d on %d lines" % (len(shinkansen), len(lines)))
    for ln in lines:
        print("  line:", ln)
    hubs = shinkansen + [{"name": n, "kind": "airport", "lat": la, "lon": lo} for n, la, lo in AIRPORTS]
    save_json(HUBS_FILE, hubs)
    access = {p["id"]: nearest_hub(p["lat"], p["lon"], hubs) for p in catalog["places"]}
    save_json(ACCESS_FILE, dict(sorted(access.items())))
    print("wrote", HUBS_FILE, "and", ACCESS_FILE)


if __name__ == "__main__":
    main()
