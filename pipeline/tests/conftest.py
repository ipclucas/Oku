import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from gazetteer import Gazetteer  # noqa: E402

ADMIN1 = {"11": "Hiroshima", "05": "Ehime", "31": "Okayama", "17": "Kagawa", "26": "Nagano",
          "22": "Kyoto", "40": "Tokyo", "13": "Hyogo"}


def feat(gid, name, admin1, fcode, pop=0, alts=(), lat=35.0, lon=135.0):
    fclass = {"ADM1": "A", "ADM2": "A", "ADM3": "A", "ISL": "T", "CSTL": "S"}.get(fcode, "P")
    return {"id": gid, "name": name, "lat": lat, "lon": lon, "fclass": fclass, "fcode": fcode,
            "admin1": admin1, "admin2": "", "pop": pop, "alts": list(alts)}


FEATURES = [
    feat(1, "Hiroshima", "11", "ADM1", alts=["Hiroshima-ken"], lat=34.4, lon=132.46),
    feat(2, "Ehime", "05", "ADM1", lat=33.6, lon=132.8),
    feat(3, "Okayama", "31", "ADM1", lat=34.9, lon=133.8),
    feat(4, "Kagawa", "17", "ADM1", lat=34.3, lon=134.0),
    feat(5, "Nagano", "26", "ADM1", lat=36.2, lon=138.2),
    feat(6, "Kyoto", "22", "ADM1", lat=35.2, lon=135.4),
    feat(7, "Tokyo", "40", "ADM1", lat=35.7, lon=139.7),
    feat(8, "Hyogo", "13", "ADM1", lat=35.0, lon=134.8),
    # Onomichi: ADM2 + PPLA2 + duplicate PPL, with Japanese alias on the municipality only
    feat(100, "Onomichi-shi", "11", "ADM2", pop=144935, alts=["尾道市"]),
    feat(101, "Onomichi", "11", "PPLA2", pop=131170, lat=34.409, lon=133.205),
    feat(102, "Onomichi", "11", "PPL", pop=0, lat=34.4, lon=133.2),
    feat(110, "Imabari", "05", "PPLA2", pop=170986, alts=["今治"], lat=34.066, lon=132.998),
    feat(111, "Imabari-shi", "05", "ADM2", pop=115355, alts=["今治市"]),
    feat(120, "Matsuyama", "05", "PPLA", pop=511192, alts=["松山", "松山市"], lat=33.84, lon=132.77),
    feat(121, "Matsuyama", "31", "PPL", pop=0, alts=["松山"], lat=34.8, lon=133.6),     # hamlet, Okayama
    feat(122, "Matsuyama", "40", "PPL", pop=0, lat=35.6, lon=139.5),
    feat(130, "Kurashiki", "31", "PPLA2", pop=477000, alts=["倉敷"], lat=34.58, lon=133.77),
    feat(131, "Hakone", "40", "PPL", pop=11293, alts=["箱根"], lat=35.23, lon=139.1),
    feat(140, "Ogi Shima", "17", "ISL", pop=202, alts=["男木島"], lat=34.43, lon=134.05),
    feat(141, "Toyo Shima", "17", "ISL", pop=1000, alts=["豊島"], lat=34.48, lon=134.1),
    feat(142, "Toyo Shima", "05", "ISL", pop=0, lat=34.1, lon=133.0),
    feat(150, "Date", "40", "PPLA2", pop=36000, lat=42.4, lon=140.9),     # English word "date"
    feat(160, "Himeji castle", "13", "CSTL", lat=34.84, lon=134.69, alts=["姫路城"]),
    feat(170, "Kamikochi", "26", "PPL", pop=2000, lat=36.25, lon=137.64),
    feat(171, "Matsumoto", "26", "PPLA2", pop=243000, alts=["松本"], lat=36.24, lon=137.97),
    feat(172, "Azumino", "26", "PPLA2", pop=96000, alts=["安曇野"], lat=36.3, lon=137.9),
    feat(173, "Omachi", "26", "PPLA2", pop=26000, alts=["大町"], lat=36.5, lon=137.85),
    feat(174, "Komagane", "26", "PPLA2", pop=33000, alts=["駒ヶ根"], lat=35.7, lon=137.93),
    feat(175, "Suwa", "26", "PPLA2", pop=50000, alts=["諏訪"], lat=36.04, lon=138.1),
    feat(176, "Iiyama", "26", "PPLA2", pop=21000, alts=["飯山"], lat=36.85, lon=138.37),
    feat(177, "Nozawa Onsen", "26", "PPLA3", pop=3600, alts=["野沢温泉"], lat=36.92, lon=138.44),
    feat(180, "Kyoto", "22", "PPLA", pop=1460000, lat=35.01, lon=135.77),
    feat(181, "Arashiyama", "22", "PPL", pop=50000, alts=["嵐山"], lat=35.01, lon=135.67),
]


@pytest.fixture(scope="session")
def gaz():
    return Gazetteer(FEATURES, ADMIN1)


@pytest.fixture()
def fresh_gaz():
    """Function-scoped copy for tests that register custom places."""
    return Gazetteer(FEATURES, ADMIN1)
