"""Japan Guide matching tests. No network; HTML snippets are hand-written imitations of the structure."""
import japan_guide as jg

CARD = """
<div class="spot_list__category"><div class="spot_list__category__header">
<a class="spot_list__category__label" href="/list/e1210.html">Tochigi Prefecture</a></div>
<ul>
<li class="spot_list__spot o-card" id="/e/e1.html">
  <a class="spot_list__spot__name" href="/e/e1.html">Foo<span>bar<span class="dot_rating">&bull;&bull;</span></span></a>
  <div class="user_ratings">
    <span class="user_ratings__value">4.4</span>
    <span class="user_ratings__value">1,801</span>
  </div>
</li>
<li class="spot_list__spot o-card" id="/e/e2.html">
  <a class="spot_list__spot__name" href="/e/e2.html">Unrated Town</a>
  <div class="user_ratings"></div>
</li></ul></div>
<div class="spot_list__category"><div class="spot_list__category__header">
<span class="spot_list__category__label">Side Trips from Foo</span></div>
<li class="spot_list__spot o-card"><a class="spot_list__spot__name" href="/e/e3.html">Far Place</a>
<span class="user_ratings__value">3.5</span><span class="user_ratings__value">9</span></li></div>
"""

HEADER = """<h1 class="page_title__title">Example Temple</h1>
<span class="place_details__number">3.7</span>
<span class="place_details__small">(1,234)</span>
<span class="place_details__number">#7</span>
<span class="place_details__small">of 84 most visited</span>"""


def test_parse_header_score_and_reviews():
    h = jg.parse_header(HEADER)
    assert h == {"name": "Example Temple", "score": 3.7, "reviews": 1234}


def test_parse_header_without_score():
    assert jg.parse_header("<h1 class='x'>nothing</h1>")["score"] is None


def test_parse_cards_and_region_page():
    cards = jg.parse_cards(CARD)
    assert [c["name"] for c in cards] == ["Foobar", "Unrated Town", "Far Place"]
    assert cards[0]["score"] == 4.4 and cards[0]["beenThere"] == 1801
    assert cards[1]["score"] is None
    items = jg.parse_region_page(CARD)
    assert {i["prefecture"] for i in items} == {"Tochigi"}
    assert len(items) == 2  # the side-trip group is not a prefecture group


def test_attractions_side_trips_have_no_prefecture():
    items = {i["name"]: i for i in jg.parse_destination_attractions(CARD, "Tochigi")}
    assert items["Far Place"]["prefecture"] is None
    assert items["Foobar"]["prefecture"] == "Tochigi"


def test_norm_strips_macrons_suffixes_and_punctuation():
    assert jg.norm("Ōmi-Hachiman") == jg.norm("Omi Hachiman") == "omihachiman"
    assert jg.norm("Takayama-shi") == jg.norm("Takayama") == "takayama"
    assert jg.norm("Yunotsu Onsen") == jg.norm("Yunotsu")
    assert jg.norm("Ogi Island") == "ogi"
    assert jg.norm("Mount Gassan") == jg.norm("Mt. Gassan")
    assert jg.norm("Island") == "island"  # a lone word is never stripped away


def entry(name, pref, kind_type, url):
    return {"name": name, "prefecture": pref, "type": kind_type, "url": url, "score": 4.0}


def place(pid, name, pref, kind):
    return {"id": pid, "name": name, "prefecture": pref, "kind": kind}


def test_exact_match_and_no_guessing():
    index = [entry("Takayama", "Gifu", "destination", "u1")]
    hit, how = jg.match_place(place("a", "Takayama", "Gifu", "city"), index)
    assert hit["url"] == "u1" and how == "exact"
    assert jg.match_place(place("a", "Takayama", "Nagano", "city"), index) == (None, None)
    assert jg.match_place(place("a", "Takaoka", "Gifu", "city"), index) == (None, None)


def test_prefecture_disambiguation():
    index = [entry("Fuchu", "Tokyo", "destination", "tokyo"), entry("Fuchu", "Hiroshima", "destination", "hiro")]
    assert jg.match_place(place("a", "Fuchu", "Hiroshima", "city"), index)[0]["url"] == "hiro"


def test_type_preference_by_kind():
    index = [entry("Obuse", "Nagano", "destination", "d"), entry("Obuse", "Nagano", "attraction", "a")]
    assert jg.match_place(place("a", "Obuse", "Nagano", "town"), index)[0]["url"] == "d"
    assert jg.match_place(place("a", "Obuse", "Nagano", "spot"), index)[0]["url"] == "a"


def test_ambiguous_same_type_is_left_unmatched():
    index = [entry("Obuse", "Nagano", "destination", "d1"), entry("Obuse", "Nagano", "destination", "d2")]
    assert jg.match_place(place("a", "Obuse", "Nagano", "town"), index) == (None, None)


def test_alias_match():
    index = [entry("Shirakawago & Gokayama", "Gifu", "destination", "s")]
    hit, how = jg.match_place(place("a", "Shirakawa", "Gifu", "town"), index)
    assert hit["url"] == "s" and how == "alias"
    index = [entry("Iwami Ginzan", "Shimane", "destination", "i")]
    assert jg.match_place(place("b", "Omori (Iwami Ginzan)", "Shimane", "village"), index)[1] == "alias"


def test_unknown_prefecture_attraction_only_when_unique():
    index = [entry("Spot", None, "attraction", "x")]
    assert jg.match_place(place("a", "Spot", "Gifu", "spot"), index)[0]["url"] == "x"
    index.append(entry("Spot", None, "attraction", "y"))
    assert jg.match_place(place("a", "Spot", "Gifu", "spot"), index) == (None, None)


def test_override_precedence():
    index = [entry("A", "Gifu", "destination", "https://www.japan-guide.com/e/e1.html")]
    assert jg.apply_override("p", {}, index) == (None, None)
    assert jg.apply_override("p", {"p": None}, index) == ("skip", None)
    kind, e = jg.apply_override("p", {"p": "/e/e1.html"}, index)
    assert kind == "url" and e["name"] == "A"
    kind, e = jg.apply_override("p", {"p": "https://www.japan-guide.com/e/e9.html"}, index)
    assert kind == "url" and e["url"].endswith("e9.html")
