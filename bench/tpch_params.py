from __future__ import annotations

import datetime as dt

# Fixed parameter set derived from tpch/tpch-kit/ref_data/1/subparam_1

PARAMS = {
    1: {"delta": 96},
    2: {"size": 28, "type": "STEEL", "region": "MIDDLE EAST"},
    3: {"segment": "BUILDING", "date": dt.date(1995, 3, 31)},
    4: {"date": dt.date(1997, 9, 1)},
    5: {"region": "MIDDLE EAST", "date": dt.date(1994, 1, 1)},
    6: {"date": dt.date(1994, 1, 1), "discount": 0.05, "quantity": 25},
    7: {"nation1": "IRAN", "nation2": "UNITED STATES"},
    8: {
        "nation": "UNITED STATES",
        "region": "AMERICA",
        "type": "MEDIUM BRUSHED STEEL",
    },
    9: {"color": "lime"},
    10: {"date": dt.date(1994, 9, 1)},
    11: {"nation": "KENYA", "fraction": 0.0001},
    12: {"shipmode1": "SHIP", "shipmode2": "AIR", "date": dt.date(1993, 1, 1)},
    13: {"word1": "special", "word2": "packages"},
    14: {"date": dt.date(1993, 9, 1)},
    15: {"date": dt.date(1995, 7, 1)},
    16: {
        "brand": "Brand#45",
        "type": "ECONOMY BURNISHED",
        "sizes": [50, 22, 48, 47, 49, 3, 30, 5],
    },
    17: {"brand": "Brand#54", "container": "WRAP DRUM"},
    18: {"quantity": 314},
    19: {
        "brand1": "Brand#53",
        "brand2": "Brand#55",
        "brand3": "Brand#55",
        "qty1": 6,
        "qty2": 20,
        "qty3": 22,
    },
    20: {"color": "ivory", "date": dt.date(1997, 1, 1), "nation": "UNITED KINGDOM"},
    21: {"nation": "UNITED KINGDOM"},
    22: {"codes": ["33", "34", "10", "24", "11", "18", "16"]},
}
