from extract import MAX_PLACES_PER_VIDEO, classify_scope, extract_video, is_foreign, parse_description


def run(gaz, title, description=""):
    return extract_video({"id": "x", "title": title, "description": description}, gaz)


def names(gaz, ex):
    return [gaz.places[i].name for i in ex.places]


def test_route_with_two_places_from_title(gaz):
    ex = run(gaz, "Cycling the Shimanami Kaido: Onomichi to Imabari")
    assert ex.status == "ok" and ex.scope == "route"
    assert names(gaz, ex) == ["Onomichi", "Imabari"]
    assert ex.confidence == "high"


def test_single_clear_match_is_spot_high(gaz):
    ex = run(gaz, "A perfect day in Kurashiki")
    assert (ex.scope, ex.confidence, names(gaz, ex)) == ("spot", "high", ["Kurashiki"])


def test_no_place_is_unresolved(gaz):
    ex = run(gaz, "Q&A: your questions about travel budgets answered")
    assert ex.status == "unresolved" and ex.places == [] and ex.region_id is None


def test_stopwordy_title_does_not_false_match(gaz):
    # "Date" is a city in the fixture; "date", "night", "tour" are just English
    ex = run(gaz, "Best date night tour: travel tips and food guide")
    assert ex.status == "unresolved"


def test_ambiguity_resolved_by_prefecture_context(gaz):
    # plain "Matsuyama": the big Ehime city wins on importance
    assert gaz.places[run(gaz, "Matsuyama in a day").places[0]].prefecture == "Ehime"
    # ... but if the title names Okayama, the Okayama one is meant
    ex = run(gaz, "Matsuyama, Okayama: a quiet weekend")
    assert [gaz.places[i].prefecture for i in ex.places] == ["Okayama"]
    assert ex.confidence in ("medium", "high")
    # prefecture only mentioned in the description hashtags
    ex = run(gaz, "Matsuyama in a day", "Nice trip\n#Okayama")
    assert gaz.places[ex.places[0]].prefecture == "Okayama"


def test_ambiguity_resolved_by_other_places(gaz):
    # Ogi Shima is only in Kagawa; so "Toyo Shima" means the Kagawa one
    ex = run(gaz, "Island hopping: Ogi Shima and Toyo Shima")
    assert [gaz.places[i].prefecture for i in ex.places] == ["Kagawa", "Kagawa"]


def test_japanese_title_with_prefecture_context(gaz):
    ex = run(gaz, "【 岡山旅行 】松山の静かな週末")
    assert [gaz.places[i].prefecture for i in ex.places] == ["Okayama"]


def test_prefecture_only_is_region(gaz):
    ex = run(gaz, "冬の長野 美しい雪景色")
    assert ex.scope == "region" and gaz.places[ex.region_id].name == "Nagano"
    assert ex.places == [] and ex.confidence == "high"


def test_prefecture_plus_places_drops_prefecture_from_places(gaz):
    ex = run(gaz, "長野旅行｜松本｜安曇野")
    assert ex.scope == "multi" and names(gaz, ex) == ["Matsumoto", "Azumino"]


def test_origin_city_is_not_a_destination(gaz):
    ex = run(gaz, "東京からすぐ！ 箱根")
    assert names(gaz, ex) == ["Hakone"] and ex.scope == "spot"


def test_chapters_add_places_and_route_order(gaz):
    desc = "Intro text.\n\n00:00 オープニング\n01:10 松本\n05:30 安曇野\n09:00 Kamikochi\n\nhttps://example.com/Kyoto"
    ex = run(gaz, "長野を鉄道で巡る旅", desc)
    assert ex.scope == "route"
    assert names(gaz, ex) == ["Matsumoto", "Azumino", "Kamikochi"]


def test_link_and_affiliate_boilerplate_is_ignored(gaz):
    desc = "今回のツアーはこちら https://example.com/kurashiki\nJTBで予約 Kurashiki\n#maibaru"
    blurb, chapters, tags = parse_description(desc)
    assert blurb == "" and chapters == [] and tags == ["maibaru"]
    assert run(gaz, "ありがとう", desc).status == "unresolved"


def test_description_only_is_medium(gaz):
    ex = run(gaz, "私の休日", "尾道で過ごしました。")
    assert ex.status == "ok" and names(gaz, ex) == ["Onomichi"] and ex.confidence == "medium"


def test_more_than_six_places_is_region_with_prefecture(gaz):
    ex = run(gaz, "長野 ｜松本｜安曇野｜大町｜駒ヶ根｜諏訪｜飯山｜野沢温泉")
    assert len(ex.places) == 7 > MAX_PLACES_PER_VIDEO
    assert ex.scope == "region"
    assert gaz.places[ex.region_id].name == "Nagano" and gaz.places[ex.region_id].kind == "prefecture"
    assert ex.confidence != "high"


def test_classify_scope_rules(gaz):
    ids = ["gn:101", "gn:110"]
    assert classify_scope(["gn:101"], gaz, "Onomichi")[0] == "spot"
    assert classify_scope(ids, gaz, "Onomichi and Imabari")[0] == "multi"
    assert classify_scope(ids, gaz, "Onomichi to Imabari by bike")[0] == "route"
    assert classify_scope(ids, gaz, "尾道から今治へ")[0] == "route"
    assert classify_scope(ids, gaz, "しまなみ海道を自転車で")[0] == "route"
    scope, _, region = classify_scope([], gaz, "x", region_id="gn:1")
    assert (scope, region) == ("region", "gn:1")


def test_foreign_videos_are_skipped():
    assert is_foreign("台湾旅行 台北グルメ")
    assert is_foreign("タイ旅行 バンコク")
    assert is_foreign("4年間ありがとうございました🇹🇭")
    assert not is_foreign("松山の旅 🇯🇵")
    assert not is_foreign("スタイル抜群の街")          # "タイ" inside a longer katakana word
    assert not is_foreign("中国地方を巡る")            # Chugoku region of Japan


def test_region_with_unplaceable_sights_is_low_confidence(gaz):
    ex = run(gaz, "長野旅行｜白馬村｜八方尾根")          # sights the gazetteer does not know
    assert ex.scope == "region" and ex.confidence == "low"
