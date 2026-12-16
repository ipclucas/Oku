from datetime import date

from enrich_access import clean_name, dedupe_hubs, nearest_hub
from enrich_wiki import (accept_article, credit_line, is_excluded_landmark, license_ok, months_window,
                         normalize_title, strip_html, thumb_src)

ONOMICHI = {"name": "Onomichi", "prefecture": "Hiroshima", "lat": 34.41, "lon": 133.20, "kind": "city"}


def cand(title, lat, lon, desc="", disambig=False):
    return {"title": title, "description": desc, "lat": lat, "lon": lon, "disambig": disambig}


def test_normalize_title():
    assert normalize_title("Onomichi, Hiroshima", "Hiroshima") == "onomichi"
    assert normalize_title("Ōmi-Hachiman") == normalize_title("Omihachiman") == "omihachiman"
    assert normalize_title("Shirakawa, Gifu (village)", "Gifu") == "shirakawa"
    assert normalize_title("Ito (city)") == "ito"
    assert normalize_title("Kyoto Prefecture") == "kyoto"


def test_accept_article_matches_and_prefers_exact():
    cands = [cand("Onomichi, Hiroshima", 34.41, 133.2), cand("Onomichi", 34.40, 133.19)]
    assert accept_article(ONOMICHI, cands)["title"] == "Onomichi"


def test_accept_article_rejects_far_wrong_and_disambiguation():
    assert accept_article(ONOMICHI, [cand("Onomichi", 35.7, 139.7)]) is None          # >20 km
    assert accept_article(ONOMICHI, [cand("Mihara, Hiroshima", 34.4, 133.1)]) is None  # other name
    assert accept_article(ONOMICHI, [cand("Onomichi", 34.41, 133.2, disambig=True)]) is None
    assert accept_article(ONOMICHI, [cand("Onomichi", None, None)]) is None
    kyoto = {"name": "Kyoto", "prefecture": "Kyoto", "lat": 35.0, "lon": 135.77, "kind": "city"}
    assert accept_article(kyoto, [cand("Kyoto Prefecture", 35.0, 135.7)]) is None


def test_accept_article_alias():
    kawa = {"name": "Kawaguchiko", "prefecture": None, "lat": 35.5, "lon": 138.76, "kind": "spot"}
    assert accept_article(kawa, [cand("Lake Kawaguchi", 35.52, 138.75)])["title"] == "Lake Kawaguchi"


def test_landmark_exclusion():
    assert is_excluded_landmark("Onomichi Station", "Railway station in Japan")
    assert is_excluded_landmark("Mihara", "City in Hiroshima Prefecture, Japan")
    assert is_excluded_landmark("Hiroshima University", "")
    assert is_excluded_landmark("Sanyo Main Line", "Railway line")
    assert is_excluded_landmark("Ono District", "District in Gifu Prefecture, Japan")
    assert not is_excluded_landmark("Senkō-ji", "Buddhist temple in Onomichi")
    assert not is_excluded_landmark("Himeji Castle", "Japanese castle")
    assert not is_excluded_landmark("Linden Park", "")      # 'line' must be a whole word


def test_license_filter():
    ok = {"LicenseShortName": {"value": "CC BY-SA 4.0"}}
    assert license_ok(ok)
    assert license_ok({"LicenseShortName": {"value": "Public domain"}})
    assert license_ok({"LicenseShortName": {"value": "CC0"}})
    assert not license_ok({})
    assert not license_ok({"LicenseShortName": {"value": "Fair use"}})
    assert not license_ok({"LicenseShortName": {"value": "CC BY-NC 2.0"}})
    assert not license_ok({"LicenseShortName": {"value": "CC BY 4.0"}, "NonFree": {"value": "true"}})
    assert not license_ok({"LicenseShortName": {"value": "All rights reserved"}})


def test_credit_and_html():
    assert strip_html('<a href="x">Jane &amp; Doe</a>') == "Jane & Doe"
    ext = {"LicenseShortName": {"value": "CC BY-SA 3.0"}, "Artist": {"value": '<a href="u">Jane Doe</a>'}}
    assert credit_line(ext) == "Jane Doe · CC BY-SA 3.0"
    assert credit_line({"LicenseShortName": {"value": "CC0"}, "Artist": {"value": "Unknown authorUnknown author"}}) \
        == "Unknown author · CC0"


def test_thumb_and_window():
    assert thumb_src("https://thumb.wikimedia.org/a/b.jpg/640px-b.jpg?utm=1") == \
        "https://upload.wikimedia.org/a/b.jpg/640px-b.jpg"
    assert months_window(date(2026, 12, 15)) == ("20251201", "20261130")
    assert months_window(date(2026, 1, 3)) == ("20250101", "20251231")


def test_nearest_hub_and_dedupe():
    hubs = [{"name": "Tokyo Station", "kind": "shinkansen", "lat": 35.681, "lon": 139.767},
            {"name": "Narita", "kind": "airport", "lat": 35.772, "lon": 140.393}]
    r = nearest_hub(35.66, 139.78, hubs)         # ~2.7 km from Tokyo Station
    assert r["hub"] == "Tokyo Station" and r["kind"] == "shinkansen" and 2 < r["km"] < 4
    assert nearest_hub(35.76, 140.30, hubs)["hub"] == "Narita"
    rows = [("JR East Tokyo Station", 35.681, 139.767), ("JR Central Tokyo Station", 35.6812, 139.7671),
            ("Sendai Station", 38.26, 140.88), ("Sendai Station", 31.83, 130.30)]
    assert [h["name"] for h in dedupe_hubs(rows)] == ["Sendai Station", "Sendai Station", "Tokyo Station"]
    assert clean_name("JR Hakata Station") == "Hakata Station"
    assert clean_name("Nagoya Station (Tōkaidō Shinkansen)") == "Nagoya Station"
