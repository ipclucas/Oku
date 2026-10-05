from gazetteer import fold_ascii, ja_keys, kind_for, latin_keys, norm_latin


def test_normalization_strips_macrons_and_separators():
    assert fold_ascii("Ōsaka") == "Osaka"
    assert norm_latin("Shōdo-shima") == "shodoshima"
    assert norm_latin("Kōya San") == "koyasan"
    assert norm_latin("Nozawa Onsen's") == "nozawaonsens"


def test_latin_suffix_stripping():
    assert latin_keys("Onomichi-shi") == {"onomichishi", "onomichi"}
    assert latin_keys("Kyoto Prefecture") == {"kyotoprefecture", "kyoto"}
    assert "hakone" in latin_keys("Hakone Machi")
    assert latin_keys("Ōmihachiman Shi") >= {"omihachiman"}
    # no separate suffix word -> no stripping ("Oshi" must not become "O")
    assert latin_keys("Kurashi") == {"kurashi"}


def test_japanese_keys():
    assert ja_keys("倉吉市") == {"倉吉市", "倉吉"}
    assert ja_keys("小菅村") == {"小菅村", "小菅"}
    assert ja_keys("おのみち") == set()           # hiragana readings are too common in prose
    assert ja_keys("京") == set()                  # single kanji: too noisy
    assert ja_keys("萩") == {"萩"}                 # ...except the whitelisted Hagi


def test_canonical_city_prefers_ppl_over_adm2(gaz):
    onomichi = gaz.lookup("Onomichi", "Hiroshima")
    assert onomichi.id == "gn:101"                # PPLA2, not the ADM2 "Onomichi-shi" or the pop-0 PPL
    assert onomichi.kind == "city"
    assert gaz.lookup("尾道") is onomichi          # Japanese alias came from the ADM2 duplicate
    assert gaz.lookup("尾道市") is onomichi


def test_place_ids_are_deterministic(gaz):
    from conftest import ADMIN1, FEATURES
    from gazetteer import Gazetteer
    other = Gazetteer(list(reversed(FEATURES)), ADMIN1)
    for name, pref in [("Matsuyama", "Ehime"), ("Matsuyama", "Okayama"), ("Toyo Shima", "Kagawa"), ("Kyoto", None)]:
        assert gaz.lookup(name, pref).id == other.lookup(name, pref).id


def test_kinds():
    assert kind_for("ADM1", 0) == "prefecture"
    assert kind_for("PPLA2", 1000) == "city"
    assert kind_for("PPL", 80000) == "city"
    assert kind_for("PPL", 5000) == "town"
    assert kind_for("PPL", 100) == "village"
    assert kind_for("ISL", 0, "Ogi Shima") == "island"
    assert kind_for("ISL", 0, "Honshū") == "region"
    assert kind_for("PEN", 0) == "region" and kind_for("VAL", 0) == "region"
    assert kind_for("CSTL", 0) == "spot"


def test_prefecture_lookup_and_city_of_same_name(gaz):
    assert gaz.lookup("Kyoto").fcode == "ADM1"                 # plain name -> the prefecture
    assert gaz.lookup("Kyoto", "Kyoto").fcode == "PPLA"        # "Kyoto, Kyoto" -> the city
    assert gaz.find_prefecture("Hiroshima Prefecture") == "11"
    assert gaz.find_prefecture("広島県") == "11"
    assert gaz.find_prefecture("Atlantis") is None
