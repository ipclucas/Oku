from enrich_merge import access_score, apply_enrichment, offbeat_score


def test_offbeat_buckets_from_pageviews():
    assert offbeat_score(150_000) == 1          # Kyoto-level
    assert offbeat_score(10_000) == 1
    assert offbeat_score(9_999) == 2
    assert offbeat_score(2_500) == 2
    assert offbeat_score(800) == 3
    assert offbeat_score(250) == 4
    assert offbeat_score(249) == 5
    assert offbeat_score(0) == 5 and offbeat_score(None) == 5


def test_access_buckets_from_km():
    assert access_score(0) == 5 and access_score(10) == 5
    assert access_score(10.1) == 4
    assert access_score(50) == 3
    assert access_score(90) == 2
    assert access_score(250) == 1


def test_apply_enrichment_adds_only_what_exists():
    cat = {"places": [{"id": "a"}, {"id": "b"}, {"id": "c"}]}
    wiki = {"a": {"article": {"title": "A"}, "pageviews": 3_000, "photos": [{"src": "x"}]},
            "b": {"article": None, "pageviews": 0, "photos": []}}
    access = {"a": {"hub": "Onomichi Stn", "kind": "shinkansen", "km": 3.24}}
    apply_enrichment(cat, wiki=wiki, access=access, jg_urls={"a": "https://example.org/a"})
    a, b, c = cat["places"]
    assert a["offbeat"] == 2 and a["photos"] == [{"src": "x"}] and a["wiki"] == {"title": "A"}
    assert a["access"] == 5 and a["accessHub"] == {"name": "Onomichi Stn", "kind": "shinkansen", "km": 3.2}
    assert a["japanGuideUrl"] == "https://example.org/a"
    assert b["offbeat"] == 5 and b["wiki"] is None and "access" not in b
    assert c == {"id": "c"}
