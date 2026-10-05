"""Step 3: extract the Japanese location(s) of a video from its title and description.

Title-first matching against the gazetteer. Description is a secondary signal:
  * chapter lines ("03:12 Onomichi") give extra, ordered places;
  * hashtags and the intro blurb give prefecture context (and places if the title has none);
  * link / affiliate / Google-Maps-list boilerplate is ignored.

Tweak the constants below to change behaviour.
"""
import re
import unicodedata
from dataclasses import dataclass, field

from gazetteer import fold_ascii, latin_keys, norm_ja, _HAS_JA

# ----------------------------------------------------------------- tunables

MAX_PLACES_PER_VIDEO = 6        # more places than this -> region scope (see DECISIONS.md)

# importance thresholds (see gazetteer.importance_of: ADM1 ~200, big city ~140, town ~90, hamlet ~20)
MIN_IMPORTANCE = 40             # no prefecture mentioned: candidate must be at least this notable
MIN_IMPORTANCE_IN_CONTEXT = 15  # candidate lies in a prefecture the video mentions
MIN_IMPORTANCE_OUT_OF_CONTEXT = 130   # candidate lies elsewhere than the mentioned prefecture(s)
MIN_IMPORTANCE_SHORT_LATIN = 90       # 3-letter romanized names ("Ise") need to be very notable
ANCHOR_MIN_IMPORTANCE = 50      # an unambiguous match this notable also hints at the prefecture
ANCHOR_STRONG_IMPORTANCE = 90   # ...and a second prefecture only counts if its anchor is this notable
MIN_IMPORTANCE_SECONDARY = 40   # places that come only from chapters / the blurb must be this notable
CLEAR_RATIO = 1.5               # best candidate this much more important than the next -> "clear"

# Names that are both a prefecture and a city: treat the mention as the city
# ("Kyoto sightseeing" is about the city), unless nothing else is mentioned (see below).
CITY_FIRST = {"Tokyo", "Kyoto", "Osaka"}

ROUTE_CUES = re.compile(
    r"→|➡|⇒|\bfrom\b.+\bto\b|\w\s+to\s+\w|road ?trip|cycl|hik(e|ing)|walk|train|railway|rail |"
    r"縦断|横断|街道|鉄道|電車|列車|ローカル線|線で|線に乗|特急|新幹線|江ノ電|ルート|サイクリング|自転車|徒歩|"
    r"ウォーク|縦走|ドライブ|ロードトリップ|ぶらり途中下車|を辿る|辿る|から.{1,12}へ",
    re.I,
)

STOPWORDS_LATIN = {
    "date", "tour", "tours", "travel", "trip", "day", "days", "night", "best", "top", "food", "the", "and",
    "from", "with", "one", "two", "three", "walk", "cycling", "hike", "hiking", "train", "ride", "road",
    "guide", "vlog", "japan", "japanese", "kaido", "road", "island", "lake", "mount", "mountain", "river",
    "temple", "shrine", "castle", "city", "town", "village", "beach", "park", "hot", "spring", "springs",
    "onsen", "hotel", "ryokan", "station", "street", "ito", "ino", "ina", "nishi", "higashi", "kita",
    "minami", "oka", "tama", "ami", "aki", "eda", "obi", "ako", "uki", "ama", "sue", "ichi", "mine", "kami",
    "shima", "yama", "kawa", "machi", "mura", "cho", "ken", "shi", "new", "old", "big", "little", "great",
    "love", "life", "time", "good", "nice", "easy", "free", "family", "winter", "summer", "spring",
    "autumn", "fall", "snow", "rain", "sun", "sea", "ocean", "bay", "gate", "bridge", "garden",
}
STOPWORDS_JA = {
    "日本", "世界", "旅行", "観光", "絶景", "最高", "温泉", "旅館", "民宿", "名物", "全部", "大満喫", "初めて",
    "一周", "北部", "南部", "東部", "西部", "中部", "本島", "地方", "周辺", "市内", "街道", "鉄道", "電車",
    "海岸", "高原", "公園", "神社", "城下", "日帰", "本当", "最強", "大人", "夏休", "冬", "春", "秋", "夏",
    "神宮", "大仏", "昭和", "下町", "山間", "東北", "横丁", "大自然", "原風景", "中心",
}

# Non-Japan videos are skipped. Katakana keys use katakana-boundary lookarounds in _FOREIGN.
FOREIGN_WORDS = [
    "台湾", "台北", "台中", "台南", "高雄", "花蓮", "九份", "淡水", "阿里山", "日月潭", "宜蘭", "嘉義", "台東",
    "香港", "マカオ", "韓国", "ソウル", "釜山", "タイ", "バンコク", "チェンマイ", "プーケット", "パタヤ", "アユタヤ",
    "ラオス", "ベトナム", "カンボジア", "シンガポール", "マレーシア", "インドネシア", "バリ島", "フィリピン",
    "ミャンマー", "中国(?!地方)", "上海", "北京", "インド", "ネパール", "スリランカ", "ウズベキスタン", "トルコ",
    "ケニア", "アフリカ", "エジプト", "モロッコ", "ヨーロッパ", "欧州", "北欧", "中欧", "フランス", "パリ", "スペイン",
    "イタリア", "ドイツ", "スイス", "ポルトガル", "オーストリア", "チェコ", "ハンガリー", "スロバキア", "デンマーク",
    "ノルウェー", "スウェーデン", "フィンランド", "イギリス", "ロンドン", "アメリカ", "ハワイ", "ニューヨーク", "カナダ",
    "オーストラリア", "ニュージーランド", "ギリシャ", "クロアチア", "メキシコ", "ペルー", "クアラルンプール",
    "thailand", "taiwan", "korea", "hong kong", "vietnam", "bangkok", "europe", "france", "italy", "paris",
]
def _foreign_pattern(w):
    stem = w.split("(")[0]
    if re.fullmatch(r"[ァ-ヶー]{1,3}", stem):        # タイ, インド, パリ, トルコ: not inside longer katakana words
        return r"(?<![ァ-ヶー])%s(?![ァ-ヶー])" % w
    return w


_FOREIGN = re.compile("|".join(_foreign_pattern(w) for w in FOREIGN_WORDS) + r"|[\u0E00-\u0E7F\uAC00-\uD7AF]", re.I)
_FLAGS = re.compile("[\U0001F1E6-\U0001F1FF]{2}")


# ----------------------------------------------------------------- description parsing

_CHAPTER = re.compile(r"^\s*[\(\[（]?(?:\d{1,2}:)?\d{1,2}:\d{2}[\)\]）]?\s*[-–—:：]?\s*(.+?)\s*$")
_BOILERPLATE_LINE = re.compile(r"https?://|JTB|ツアー|お申込|お申し込|予約|キャンペーン|協力|提供|メンバーシップ|@|PR\b", re.I)
_GENERIC_CHAPTER = re.compile(r"^(オープニング|エンディング|opening|ending|intro|outro|プロローグ|おわりに|はじめに)", re.I)


def parse_description(desc):
    """-> (blurb, chapters, hashtags). Everything after a 🌏 / === marker, link lines,
    affiliate lines and membership boilerplate is dropped from the blurb."""
    blurb_lines, chapters, tags = [], [], []
    in_blurb = True
    for line in (desc or "").splitlines():
        for t in re.findall(r"#([^\s#　]+)", line):
            tags.append(t)
        m = _CHAPTER.match(line)
        if m:
            in_blurb = False
            text = m.group(1)
            if not _GENERIC_CHAPTER.match(text) and not _BOILERPLATE_LINE.search(text):
                chapters.append(text)
            continue
        if line.strip().startswith(("🌏", "=", "💐", "📮", "🥇")):
            in_blurb = False
        if in_blurb and line.strip() and not line.strip().startswith("#") and not _BOILERPLATE_LINE.search(line) and not line.strip().startswith("🌟今回参加"):
            blurb_lines.append(line.strip())
    return "\n".join(blurb_lines)[:800], chapters, tags


# ----------------------------------------------------------------- scanning text for names

@dataclass
class Mention:
    text: str
    start: int
    cands: list                      # gazetteer Places, already filtered
    place: object = None             # chosen Place
    quality: str = ""                # clear | context | weak
    source: str = ""                 # title | chapter | blurb | hashtag
    after: str = ""                  # the few characters following the mention
    homonym_city: bool = False       # prefecture-named city picked via CITY_FIRST
    embedded: bool = False           # glued to a neighbouring kanji: maybe part of a longer unknown word


def _acceptable(key, cands, explicit):
    """Filter candidates by notability / prefecture context. Returns the surviving list."""
    ja = bool(_HAS_JA.search(key))
    if ja:
        if key in STOPWORDS_JA:
            return []
    elif key in STOPWORDS_LATIN or len(key) < 3:
        return []
    out = []
    for c in cands:
        if explicit:
            need = MIN_IMPORTANCE_IN_CONTEXT if c.admin1 in explicit else MIN_IMPORTANCE_OUT_OF_CONTEXT
        else:
            need = MIN_IMPORTANCE
        if not ja and len(key) == 3:
            need = max(need, MIN_IMPORTANCE_SHORT_LATIN)
        if c.importance >= need:
            out.append(c)
    return out


_KANJI = re.compile(r"[一-鿿々]")


def _glued(text, start, end):
    return bool((start > 0 and _KANJI.match(text[start - 1])) or (end < len(text) and _KANJI.match(text[end])))


def scan(text, gaz, explicit=frozenset(), source="title"):
    """Find place mentions in text, longest name first, left to right, no overlaps.

    Japanese text is scanned character by character; romanized text by word n-grams.
    `explicit` = admin1 codes of the prefectures the video is about (tightens/loosens the
    importance threshold per candidate, see _acceptable)."""
    text = unicodedata.normalize("NFKC", text)
    found = []
    i, n = 0, len(text)
    while i < n:
        if _HAS_JA.match(text[i]):
            for L in range(min(gaz.max_ja_len, n - i), 0, -1):
                key = text[i:i + L]
                if key in gaz.index:
                    if text[i + L:i + L + 1] == "道" or text[i + L:i + L + 2] == "街道":
                        continue                                  # 中山道, 出雲街道: a road, not a town
                    cands = _acceptable(key, gaz.index[key], explicit)
                    if cands:
                        found.append((i, i + L, key, cands, _glued(text, i, i + L)))
                        i += L - 1
                        break
        i += 1
    # Latin: word n-grams over the macron-folded text
    folded = fold_ascii(text).lower()
    toks = [(m.group(), m.start(), m.end()) for m in re.finditer(r"[a-z0-9]+", folded)]
    j = 0
    while j < len(toks):
        hit = None
        for L in range(min(4, len(toks) - j), 0, -1):
            key = "".join(t[0] for t in toks[j:j + L])
            if key in gaz.index:
                cands = _acceptable(key, gaz.index[key], explicit)
                if cands:
                    hit = (toks[j][1], toks[j + L - 1][2], key, cands, False, L)
                    break
        if hit:
            found.append(hit[:5])
            j += hit[5]
        else:
            j += 1
    found.sort(key=lambda h: h[0])
    return [Mention(text[s:e], s, c, source=source, after=text[e:e + 3], embedded=g) for s, e, _, c, g in found]


def resolve(mention, preferred):
    """Choose one candidate. `preferred` = admin1 codes (mentioned prefectures + anchors)."""
    cands = mention.cands
    pool = [c for c in cands if c.admin1 in preferred] or cands
    adm1 = [c for c in pool if c.fcode == "ADM1"]
    if adm1 and adm1[0].name in CITY_FIRST:
        cities = [c for c in pool if c.fcode != "ADM1" and c.fcode.startswith("PPL")]
        if cities:
            pool = cities
            mention.homonym_city = True
    ranked = sorted(pool, key=lambda c: (-c.importance, int(c.id[3:])))
    best = ranked[0]
    if len(cands) == 1 or best.fcode == "ADM1":
        quality = "clear"
    elif len(pool) < len(cands):
        quality = "context"
    elif len(ranked) == 1 or best.importance >= CLEAR_RATIO * ranked[1].importance:
        quality = "clear"
    else:
        quality = "weak"
    mention.place, mention.quality = best, quality
    return mention


# ----------------------------------------------------------------- per-video extraction

@dataclass
class Extraction:
    id: str
    status: str                      # ok | unresolved | foreign
    scope: str = None                # spot | multi | route | region
    places: list = field(default_factory=list)       # place ids, ordered
    region_id: str = None
    confidence: str = None           # high | medium | low
    matches: list = field(default_factory=list)      # [{src, text, place, quality}]
    note: str = ""


def is_foreign(title):
    """Non-Japan video: a foreign place keyword, Thai/Hangul script, or any flag emoji but 🇯🇵."""
    title = unicodedata.normalize("NFKC", title)
    if any(f != "🇯🇵" for f in _FLAGS.findall(title)):
        return True
    return bool(_FOREIGN.search(title))


def is_regional(place):
    return place.kind in ("prefecture", "region")


def has_route_cue(title):
    return bool(ROUTE_CUES.search(unicodedata.normalize("NFKC", title)))


def majority_prefecture(place_ids, gaz):
    """Id of the prefecture (ADM1 place) most of the places fall in; None if unknown."""
    counts = {}
    for pid in place_ids:
        code = gaz.places[pid].admin1
        if code in gaz.prefectures:
            counts[code] = counts.get(code, 0) + 1
    if not counts:
        return None
    return gaz.prefectures[sorted(counts, key=lambda c: (-counts[c], c))[0]].id


def classify_scope(place_ids, gaz, title, region_id=None):
    """Scope rules (shared with overrides). place_ids: ordered local (non-regional) places;
    region_id: explicitly chosen region place, if any. Returns (scope, place_ids, region_id)."""
    if len(place_ids) > MAX_PLACES_PER_VIDEO:
        return "region", place_ids, region_id or majority_prefecture(place_ids, gaz)
    if not place_ids:
        return "region", [], region_id
    if len(place_ids) == 1:
        return "spot", place_ids, None
    return ("route" if has_route_cue(title) else "multi"), place_ids, None


def anchor_prefectures(mentions):
    """No prefecture is named: infer it from unambiguous, notable matches. The prefecture with
    most such matches wins; others count only if their place is a real town/city (so one stray
    substring match in a longer word can't drag in another prefecture)."""
    stats = {}
    for m in mentions:
        if len({c.admin1 for c in m.cands}) == 1 and max(c.importance for c in m.cands) >= ANCHOR_MIN_IMPORTANCE:
            n, top = stats.get(m.cands[0].admin1, (0, 0))
            stats[m.cands[0].admin1] = (n + 1, max(top, max(c.importance for c in m.cands)))
    if not stats:
        return set()
    primary = max(stats, key=lambda a: (stats[a][0], stats[a][1]))
    return {a for a, (n, top) in stats.items() if a == primary or top >= ANCHOR_STRONG_IMPORTANCE}




_PARTICLES = re.compile("[のをにはがでへともや！？!?。、]")


def unmatched_title_segments(title, mentions):
    """Name-like segments after the first ｜ ("｜石見銀山｜温泉津温泉") that contain no match."""
    spans = [(m.start, m.start + len(m.text)) for m in mentions]
    out, pos = [], 0
    parts = re.split(r"([｜|/／・])", title)
    seen_bar = False
    for part in parts:
        start = title.find(part, pos) if part else pos
        pos = start + len(part)
        if part in ("｜", "|"):
            seen_bar = True
            continue
        part_s = part.strip()
        if not seen_bar or not (2 <= len(part_s) <= 12) or _PARTICLES.search(part_s):
            continue
        if not any(a < pos and b > start for a, b in spans):
            out.append(part_s)
    return out


def extract_video(video, gaz):
    vid = video["id"]
    title = unicodedata.normalize("NFKC", video.get("title") or "")
    if is_foreign(title):
        return Extraction(vid, "foreign", note="non-Japan (title keyword)")
    blurb, chapters, tags = parse_description(video.get("description") or "")
    tag_text = " ".join(tags)

    # pass 1 (no context): which prefecture(s) is the video about?
    #   explicit = prefectures named in title/hashtags (or as 〇〇県 in the blurb)
    #   anchors  = prefectures of unambiguous, notable title matches (only if none is named)
    title_first = scan(title, gaz)
    explicit = {c.admin1 for m in title_first + scan(tag_text, gaz) for c in m.cands if c.fcode == "ADM1"}
    for m in scan(blurb, gaz):
        if m.text in gaz.formal_prefecture_names:              # 山形県, not 山形 (登山口 contains 山口!)
            explicit |= {c.admin1 for c in m.cands if c.fcode == "ADM1"}
    clean = [m for m in title_first if not m.embedded]      # "鶴岡八幡宮" must not make Tsuruoka an anchor
    preferred = frozenset(explicit or anchor_prefectures(clean) or anchor_prefectures(title_first))

    # pass 2: scan with the prefecture context
    t_m = scan(title, gaz, preferred, "title")
    c_m = [m for ch in chapters for m in scan(ch, gaz, preferred, "chapter")]
    b_m = scan(blurb, gaz, preferred, "blurb")
    h_m = scan(tag_text, gaz, preferred, "hashtag")
    for m in t_m + c_m + b_m + h_m:
        resolve(m, preferred)

    def keep_secondary(m):
        p = m.place
        return (m.quality != "weak" and (is_regional(p) or p.importance >= MIN_IMPORTANCE_SECONDARY)
                and (not preferred or p.admin1 in preferred))
    c_m, b_m, h_m = [[m for m in ms if keep_secondary(m)] for ms in (c_m, b_m, h_m)]

    ex = Extraction(vid, "unresolved")
    ex.matches = [{"src": m.source, "text": m.text, "place": m.place.id, "quality": m.quality}
                  for m in t_m + c_m + b_m + h_m]

    def uniq(mentions, local=True):
        seen, out = set(), []
        for m in mentions:
            if is_regional(m.place) == (not local) and m.place.id not in seen:
                seen.add(m.place.id)
                out.append(m)
        return out

    t_local, t_reg = uniq(t_m), uniq(t_m, local=False)
    # "Tokyo" in "...from Tokyo" is where the trip starts, and a prefecture-named city next to
    # other places is just context ("Kyoto trip: Arashiyama, ...")
    if len(t_local) > 1:
        t_local = [m for m in t_local
                   if not (m.after.startswith("発") or (m.after.startswith("から") and not m.after.startswith("から始")))
                   and not m.homonym_city] or t_local
    elif t_local and t_local[0].homonym_city and t_local[0].after.startswith(("発", "から")):
        t_local = []
    c_local, b_local = uniq(c_m), uniq(b_m)
    b_reg = uniq(b_m + h_m, local=False)

    if t_local:
        source = "title"
        local = uniq(t_local + c_local)
        if len(local) > 1:
            local = [m for m in local if not m.homonym_city] or local
    elif c_local:
        source, local = "chapter", c_local
    elif b_local:
        source, local = "blurb", b_local
    else:
        source, local = None, []

    if local:
        ids = [m.place.id for m in local]
        ex.scope, ex.places, ex.region_id = classify_scope(ids, gaz, title)
        if source == "title":
            quals = [m.quality for m in t_local]
            conf = "low" if "weak" in quals else "medium" if "context" in quals else "high"
        else:
            conf = "medium"
        if ex.scope == "region" and conf == "high":
            conf = "medium"
        ex.confidence, ex.status = conf, "ok"
        return ex

    # no local place: a prefecture / named region only
    reg = t_reg or b_reg
    if reg:
        regions = [m.place for m in reg]
        specific = [p for p in regions if p.kind == "region"]       # a valley/peninsula beats its prefecture
        prefs = [p for p in regions if p.kind == "prefecture"]
        if specific:
            head, members = specific[0], specific[1:] + (prefs if len(prefs) > 1 else [])
        else:
            head, members = prefs[0], prefs[1:]
        ex.scope, ex.region_id, ex.places = "region", head.id, [p.id for p in members]
        ex.confidence, ex.status = ("high" if t_reg else "medium"), "ok"
        if t_reg and unmatched_title_segments(title, t_m):
            ex.confidence = "low"           # the title lists sights we could not place: worth a second look
            ex.note = "title lists unmatched sights"
        return ex
    ex.note = "no place found"
    return ex


def extract_all(videos, gaz):
    return [extract_video(v, gaz) for v in videos]
