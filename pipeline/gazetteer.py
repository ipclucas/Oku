"""Step 2: GeoNames gazetteer for Japan.

Downloads JP.zip + admin1CodesASCII.txt into data/ (once), and builds a name index:
normalized name -> candidate places. Names come from asciiname, ASCII alternatenames
and Japanese-script alternatenames (the Maibaru channel titles are in Japanese).

Place IDs are `gn:<geonameid>` of the canonical feature, chosen deterministically.
Run as a script to (re)download and print index stats.
"""
import io
import math
import re
import sys
import unicodedata
import urllib.request
import zipfile
from collections import defaultdict
from dataclasses import dataclass, field

from common import ALIASES_FILE, DATA_DIR, load_json, urlopen

GEONAMES_URL = "https://download.geonames.org/export/dump/"
JP_ZIP = DATA_DIR / "JP.zip"
ADMIN1_FILE = DATA_DIR / "admin1CodesASCII.txt"

# ---------------------------------------------------------------- normalization

LATIN_SUFFIXES = {
    "shi", "machi", "cho", "mura", "son", "gun", "city", "town", "village",
    "prefecture", "pref", "ken", "fu", "ku", "eki",
}
JA_SUFFIXES = ("市", "町", "村", "県", "府", "都", "区", "郡")
SINGLE_CHAR_NAMES = {"萩", "堺"}           # one-kanji towns we trust (Hagi, Sakai); others are too noisy
JA_CHAR = r"ぁ-ゟ゠-ヿ一-鿿々〆ヶ"
_JA_ONLY = re.compile(r"^[%s]+$" % JA_CHAR)
_HIRAGANA_ONLY = re.compile(r"^[ぁ-ゟー]+$")
_KATAKANA_ONLY = re.compile(r"^[゠-ヿー]+$")
_HAS_JA = re.compile(r"[%s]" % JA_CHAR)


def fold_ascii(s):
    """Strip macrons/accents: 'Ōsaka' -> 'Osaka'. Non-Latin characters are kept."""
    s = unicodedata.normalize("NFKD", s)
    return "".join(c for c in s if not unicodedata.combining(c))


def is_ascii_name(s):
    return fold_ascii(s).isascii()


def norm_latin(s):
    """Lowercase, strip macrons, drop spaces/hyphens/apostrophes/punctuation."""
    return re.sub(r"[^a-z0-9]", "", fold_ascii(s).lower())


def latin_keys(raw):
    """Index keys for a romanized name: the full name and the name minus
    -shi/-machi/-mura/city/town/village/prefecture/-ken style suffix words."""
    tokens = [t for t in re.split(r"[\s\-'’]+", fold_ascii(raw).lower()) if t]
    tokens = [re.sub(r"[^a-z0-9]", "", t) for t in tokens]
    tokens = [t for t in tokens if t]
    if not tokens:
        return set()
    keys = {"".join(tokens)}
    while len(tokens) > 1 and tokens[-1] in LATIN_SUFFIXES:
        tokens = tokens[:-1]
        keys.add("".join(tokens))
    return {k for k in keys if len(k) >= 3}


def norm_ja(s):
    s = unicodedata.normalize("NFKC", s)
    return re.sub(r"[\s・·\-'’]", "", s)


def ja_keys(raw):
    """Index keys for a Japanese-script name; adds the suffix-stripped form
    (倉吉市 -> 倉吉) when at least two characters remain. Empty if not pure Japanese."""
    s = norm_ja(raw)
    if not s or not _JA_ONLY.match(s):
        return set()
    if _HIRAGANA_ONLY.match(s):
        return set()                      # readings like おのみち: far too common in prose
    if _KATAKANA_ONLY.match(s) and len(s) < 3:
        return set()
    keys = {s}
    if len(s) == 1:
        return keys if s in SINGLE_CHAR_NAMES else set()
    if s[-1] in JA_SUFFIXES and len(s) - 1 >= 2 and not _HIRAGANA_ONLY.match(s[:-1]) \
            and not re.match(r"[ぁ-ゟ]", s[-2]):        # '春の町' -> '春の' is not a name
        keys.add(s[:-1])
    return {k for k in keys if len(k) >= 2 or k in SINGLE_CHAR_NAMES}


# ---------------------------------------------------------------- feature tables

# base importance per feature code (population/notability is added on top)
FCODE_BASE = {
    "ADM1": 200, "PPLC": 120, "PPLA": 90, "PPLA2": 55, "PPLA3": 40, "PPLA4": 30,
    "PPL": 20, "PPLX": 20, "PPLL": 15, "ADM2": 50, "ADM3": 35,
    "ISL": 40, "ISLS": 30, "PEN": 40, "VAL": 30, "RGN": 60, "AREA": 30,
    "MT": 30, "MTS": 20, "VLC": 30, "CAPE": 15, "BCH": 20, "GRGE": 15,
    "LK": 30, "LKC": 30, "BAY": 20, "FLLS": 20, "SPNG": 15, "SPA": 30,
    "CSTL": 45, "TMPL": 25, "SHRN": 25, "GDN": 20, "HSTS": 20, "MNMT": 15,
    "RUIN": 15, "PRK": 20,
}
PLACE_FCODES = set(FCODE_BASE)
PPL_FCODES = {"PPLC", "PPLA", "PPLA2", "PPLA3", "PPLA4", "PPL", "PPLL", "PPLX"}
CLUSTER_FCODES = PPL_FCODES | {"ADM2", "ADM3", "RSTN"}   # merged into one canonical city entry
CANON_RANK = {"PPLC": 0, "PPLA": 1, "PPLA2": 2, "PPLA3": 3, "PPLA4": 4, "PPL": 5, "PPLL": 6, "PPLX": 7}
# GeoNames "regions" that are islands but are used as regions in titles
BIG_ISLANDS = {"honshu", "kyushu", "shikoku"}

PREF_JA = {
    "Hokkaido": "北海道", "Aomori": "青森", "Iwate": "岩手", "Miyagi": "宮城", "Akita": "秋田",
    "Yamagata": "山形", "Fukushima": "福島", "Ibaraki": "茨城", "Tochigi": "栃木", "Gunma": "群馬",
    "Saitama": "埼玉", "Chiba": "千葉", "Tokyo": "東京", "Kanagawa": "神奈川", "Niigata": "新潟",
    "Toyama": "富山", "Ishikawa": "石川", "Fukui": "福井", "Yamanashi": "山梨", "Nagano": "長野",
    "Gifu": "岐阜", "Shizuoka": "静岡", "Aichi": "愛知", "Mie": "三重", "Shiga": "滋賀",
    "Kyoto": "京都", "Osaka": "大阪", "Hyogo": "兵庫", "Nara": "奈良", "Wakayama": "和歌山",
    "Tottori": "鳥取", "Shimane": "島根", "Okayama": "岡山", "Hiroshima": "広島", "Yamaguchi": "山口",
    "Tokushima": "徳島", "Kagawa": "香川", "Ehime": "愛媛", "Kochi": "高知", "Fukuoka": "福岡",
    "Saga": "佐賀", "Nagasaki": "長崎", "Kumamoto": "熊本", "Oita": "大分", "Miyazaki": "宮崎",
    "Kagoshima": "鹿児島", "Okinawa": "沖縄",
}
PREF_JA_SUFFIX = {"Hokkaido": "", "Tokyo": "都", "Kyoto": "府", "Osaka": "府"}  # others: 県


@dataclass(eq=False)
class Place:
    id: str
    name: str
    prefecture: str            # may be None
    admin1: str                # GeoNames admin1 code, e.g. "34"
    lat: float
    lon: float
    kind: str
    fcode: str
    importance: float
    pop: int = 0
    display: str = None        # nicer name from an LLM/override ref ("Mihonoseki" for "Mihonosekicho-mihonoseki")

    @property
    def display_name(self):
        return self.display or self.name

    def to_catalog(self):
        return {
            "id": self.id, "name": self.display_name, "prefecture": self.prefecture,
            "lat": round(self.lat, 5), "lon": round(self.lon, 5), "kind": self.kind,
        }


def kind_for(fcode, pop, ascii_name=""):
    if fcode == "ADM1":
        return "prefecture"
    if fcode in ("PPLC", "PPLA", "PPLA2"):
        return "city"
    if fcode == "PPLA3":
        return "town"
    if fcode == "PPLA4":
        return "village"
    if fcode == "PPL":
        return "city" if pop >= 50000 else "town" if pop >= 3000 else "village"
    if fcode in ("PPLX", "PPLL"):
        return "area"
    if fcode in ("ISL", "ISLS"):
        return "region" if norm_latin(ascii_name) in BIG_ISLANDS else "island"
    if fcode in ("PEN", "VAL", "RGN", "AREA"):
        return "region"
    if fcode in ("ADM2", "ADM3"):
        n = ascii_name.lower()
        if n.endswith(" shi"):
            return "city"
        if n.endswith(" mura") or n.endswith(" son"):
            return "village"
        if n.endswith(" ku"):
            return "area"
        return "town"
    return "spot"


def importance_of(fcode, pop, n_alts):
    return FCODE_BASE.get(fcode, 10) + 8 * math.log10(pop + 1) + min(15.0, n_alts * 0.25)


# ---------------------------------------------------------------- downloading / parsing

def download():
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    for name, dest in (("JP.zip", JP_ZIP), ("admin1CodesASCII.txt", ADMIN1_FILE)):
        if dest.exists():
            continue
        print("downloading %s ..." % name)
        with urlopen(urllib.request.Request(GEONAMES_URL + name), timeout=120) as r:
            dest.write_bytes(r.read())


def read_features():
    """Parse JP.txt into feature dicts (only the codes we may use)."""
    download()
    feats = []
    with zipfile.ZipFile(JP_ZIP) as z, z.open("JP.txt") as f:
        for line in io.TextIOWrapper(f, encoding="utf-8"):
            c = line.rstrip("\n").split("\t")
            fcode = c[7]
            if fcode not in PLACE_FCODES and fcode not in CLUSTER_FCODES:
                continue
            if fcode == "ADM1" or c[6] in ("P", "A", "T", "H", "L", "S"):
                feats.append({
                    "id": int(c[0]), "name": c[2] or c[1], "lat": float(c[4]), "lon": float(c[5]),
                    "fclass": c[6], "fcode": fcode, "admin1": c[10], "admin2": c[11],
                    "pop": int(c[14] or 0), "alts": c[3].split(",") if c[3] else [],
                })
    return feats


def read_admin1():
    """admin1 code -> prefecture ASCII name (admin1CodesASCII.txt)."""
    download()
    out = {}
    for line in ADMIN1_FILE.read_text(encoding="utf-8").splitlines():
        parts = line.split("\t")
        if parts[0].startswith("JP."):
            out[parts[0][3:]] = parts[2]
    return out


# ---------------------------------------------------------------- the gazetteer

class Gazetteer:
    def __init__(self, features, admin1):
        """features: list of dicts as produced by read_features(); admin1: code -> name."""
        self.admin1 = admin1
        self.places = {}                          # id -> Place
        self.index = defaultdict(list)            # key -> [Place]
        self.prefectures = {}                     # admin1 code -> Place
        self._pref_by_key = {}                    # normalized prefecture name -> code
        self.formal_prefecture_names = set()      # 山形県, 東京都, 京都府, 北海道 ...
        self._build(features)
        self.max_ja_len = min(12, max([len(k) for k in self.index if _HAS_JA.search(k)] or [2]))

    # -- construction
    def _add(self, place, keys):
        for k in keys:
            lst = self.index[k]
            if place not in lst:
                lst.append(place)

    def _build(self, features):
        # prefectures first
        for f in features:
            if f["fcode"] != "ADM1":
                continue
            pref = self.admin1.get(f["admin1"], f["name"])
            pl = Place("gn:%d" % f["id"], pref, pref, f["admin1"], f["lat"], f["lon"], "prefecture",
                       "ADM1", importance_of("ADM1", 0, 0))
            self.places[pl.id] = pl
            self.prefectures[f["admin1"]] = pl
            keys = latin_keys(pref) | latin_keys(f["name"])
            for a in f["alts"]:
                if is_ascii_name(a) and norm_latin(a) == norm_latin(pref):
                    keys |= latin_keys(a)
            ja = PREF_JA.get(pref)
            if ja:
                formal = ja + PREF_JA_SUFFIX.get(pref, "県")
                keys |= {ja, formal}
                self.formal_prefecture_names.add(formal)
            self._add(pl, keys)
            self._pref_by_key[norm_latin(pref)] = f["admin1"]
            if ja:
                self._pref_by_key[ja] = f["admin1"]

        # cluster populated places / municipalities / stations that are the same town
        clusters = defaultdict(list)
        singles = []
        for f in features:
            if f["fcode"] == "ADM1":
                continue
            if f["fcode"] in CLUSTER_FCODES:
                base = sorted(latin_keys(f["name"]), key=len)
                clusters[(f["admin1"], base[0] if base else str(f["id"]))].append(f)
            else:
                singles.append(f)

        for (admin1, _), members in clusters.items():
            cands = [m for m in members if m["fcode"] in PPL_FCODES] or \
                    [m for m in members if m["fcode"] in ("ADM2", "ADM3")]
            if not cands:
                continue                         # stations only: not a place by itself
            canon = min(cands, key=lambda m: (CANON_RANK.get(m["fcode"], 9), -m["pop"], m["id"]))
            pop = max(m["pop"] for m in members)
            n_alts = max(len(m["alts"]) for m in members)
            fcode = canon["fcode"]
            pl = Place("gn:%d" % canon["id"], canon["name"], self.admin1.get(admin1), admin1,
                       canon["lat"], canon["lon"], kind_for(fcode, pop, canon["name"]), fcode,
                       importance_of(fcode, pop, n_alts), pop)
            self.places[pl.id] = pl
            keys = set()
            for m in members:
                keys |= latin_keys(m["name"]) if m["fcode"] != "RSTN" else set()
                for a in m["alts"]:
                    if m["fcode"] == "RSTN":
                        if a.endswith("駅"):
                            keys |= ja_keys(a[:-1])
                    elif is_ascii_name(a):
                        keys |= latin_keys(a)
                    else:
                        keys |= ja_keys(a)
            self._add(pl, keys)

        for f in singles:
            fcode = f["fcode"]
            pl = Place("gn:%d" % f["id"], f["name"], self.admin1.get(f["admin1"]), f["admin1"],
                       f["lat"], f["lon"], kind_for(fcode, f["pop"], f["name"]), fcode,
                       importance_of(fcode, f["pop"], len(f["alts"])), f["pop"])
            self.places[pl.id] = pl
            keys = latin_keys(f["name"])
            for a in f["alts"]:
                keys |= latin_keys(a) if is_ascii_name(a) else ja_keys(a)
            self._add(pl, keys)

    def add_custom(self, place_id, name, lat, lon, kind="spot", prefecture=None):
        """Register a place that GeoNames doesn't know (id `custom:<slug>`). The same id again
        within CUSTOM_SAME_PLACE_KM is the same place (first coordinates win); farther is an error."""
        code = self.find_prefecture(prefecture) if prefecture else None
        pref_name = self.prefectures[code].name if code else prefecture
        new = Place(place_id, name, pref_name, code or "", float(lat), float(lon), kind, "CUSTOM", 0.0)
        old = self.places.get(place_id)
        if old is not None:
            from refs import distance_km
            if distance_km(old.lat, old.lon, new.lat, new.lon) > CUSTOM_SAME_PLACE_KM:
                raise ValueError("two different custom places share the id %s" % place_id)
            return old
        self.places[place_id] = new
        return new

    def add_aliases(self, aliases):
        """aliases: {"白川郷": "Shirakawa-go, Gifu"}: extra names for places GeoNames knows
        under another name. The aliased place is trusted (importance raised)."""
        for alias, ref in aliases.items():
            name, _, pref = ref.partition(",")
            place = self.lookup(name.strip(), pref.strip() or None)
            if place is None:
                raise ValueError("alias %r -> %r: no such place" % (alias, ref))
            place.importance = max(place.importance, 60.0)
            self._add(place, ja_keys(alias) | latin_keys(alias))
        self.max_ja_len = min(12, max([len(k) for k in self.index if _HAS_JA.search(k)] or [2]))

    # -- lookup used by place references (overrides / LLM)
    def find_prefecture(self, text):
        """Prefecture admin1 code for 'Hiroshima', 'Hiroshima Prefecture', '広島県'..."""
        k = norm_ja(text)
        if k in self._pref_by_key:
            return self._pref_by_key[k]
        for key in latin_keys(text) | {k, k[:-1] if k and k[-1] in "県府都" else k}:
            if key in self._pref_by_key:
                return self._pref_by_key[key]
        return None

    def lookup(self, name, prefecture=None):
        """Best place for a name (Latin or Japanese), optionally within a prefecture.
        Deterministic: highest importance, then lowest geonameid. None if nothing matches."""
        keys = latin_keys(name) | ja_keys(name)
        cands = []
        for k in keys:
            cands += self.index.get(k, [])
        if prefecture:
            code = self.find_prefecture(prefecture)
            if code is None:
                return None
            cands = [c for c in cands if c.admin1 == code]
            cands = [c for c in cands if c.fcode != "ADM1"] or cands     # "Nara, Nara" = the city
        if not cands:
            return None
        return min(set(cands), key=lambda p: (-p.importance, int(p.id[3:])))


_CACHED = None
CUSTOM_SAME_PLACE_KM = 5


def load_gazetteer():
    """Parse GeoNames (downloading on first use). Cached per process."""
    global _CACHED
    if _CACHED is None:
        _CACHED = Gazetteer(read_features(), read_admin1())
        aliases = load_json(ALIASES_FILE, default={})
        _CACHED.add_aliases({k: v for k, v in aliases.items() if not k.startswith("_")})
    return _CACHED


if __name__ == "__main__":
    g = load_gazetteer()
    print("places: %d, index keys: %d, max JA key length: %d" % (len(g.places), len(g.index), g.max_ja_len))
