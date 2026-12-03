"""Curated Yale facilities for map markers.

Restaurants and bars were removed in #113: users can't interact with them,
so the map shows events and Yale facilities only.

Coordinates are from OpenStreetMap (© OpenStreetMap contributors, ODbL 1.0).
The list is static so rendering the map makes no geocoding/network requests.
"""

YALE_AREA_PLACES = [
    {
        "name": "Yale School of Management, Edward P. Evans Hall",
        "address": "165 Whitney Avenue",
        "kind": "yale",
        "latitude": 41.3151712,
        "longitude": -72.9204749,
    },
    {
        "name": "Yale Health Center",
        "address": "Lock Street",
        "kind": "yale",
        "latitude": 41.3157314,
        "longitude": -72.9275214,
    },
    {
        "name": "Payne Whitney Gymnasium",
        "address": "70 Tower Parkway",
        "kind": "yale",
        "latitude": 41.3137225,
        "longitude": -72.9310857,
    },
    {
        "name": "Yale University Art Gallery",
        "address": "1111 Chapel Street",
        "kind": "yale",
        "latitude": 41.3084354,
        "longitude": -72.9308795,
    },
    {
        "name": "Yale Center for British Art",
        "address": "1080 Chapel Street",
        "kind": "yale",
        "latitude": 41.3078959,
        "longitude": -72.9308614,
    },
]
