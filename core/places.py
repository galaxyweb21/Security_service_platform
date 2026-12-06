"""
Towns and cities drawn on the dashboard map. Pure Python (no Django).

Built in so place names do not depend on any map provider or network. Positions
are approximate (about +/-0.05 degrees, enough for a label), not survey data.

tier 1: regional capitals and the largest cities (shown from the start)
tier 2: other notable towns (shown once the map is zoomed in)
"""

# (name, lat, lon, tier)
PLACES = [
    # --- tier 1
    ('Accra', 5.6037, -0.1870, 1), ('Kumasi', 6.6885, -1.6244, 1), ('Tamale', 9.4075, -0.8533, 1),
    ('Sekondi-Takoradi', 4.9016, -1.7831, 1), ('Cape Coast', 5.1053, -1.2466, 1), ('Ho', 6.6008, 0.4713, 1),
    ('Koforidua', 6.0941, -0.2591, 1), ('Sunyani', 7.3349, -2.3123, 1), ('Bolgatanga', 10.7856, -0.8514, 1),
    ('Wa', 10.0601, -2.5099, 1), ('Techiman', 7.5859, -1.9387, 1), ('Dambai', 8.0667, 0.1833, 1),
    ('Damongo', 9.0833, -1.8167, 1), ('Nalerigu', 10.5278, -0.3667, 1), ('Goaso', 6.8000, -2.5167, 1),
    ('Sefwi Wiawso', 6.2000, -2.4833, 1), ('Tema', 5.6698, -0.0166, 1),
    # --- tier 2
    ('Obuasi', 6.2000, -1.6667, 2), ('Tarkwa', 5.3000, -1.9833, 2), ('Axim', 4.8667, -2.2333, 2),
    ('Half Assini', 5.0500, -2.8833, 2), ('Elmina', 5.0833, -1.3500, 2), ('Saltpond', 5.2000, -1.0667, 2),
    ('Winneba', 5.3500, -0.6167, 2), ('Kasoa', 5.5340, -0.4170, 2), ('Swedru', 5.5333, -0.7000, 2),
    ('Nsawam', 5.8000, -0.3500, 2), ('Akosombo', 6.2833, 0.0500, 2), ('Ada Foah', 5.7833, 0.6333, 2),
    ('Sogakope', 6.0000, 0.6000, 2), ('Keta', 5.9167, 0.9833, 2), ('Aflao', 6.1167, 1.1833, 2),
    ('Hohoe', 7.1519, 0.4736, 2), ('Kpando', 6.9833, 0.2833, 2), ('Nkawkaw', 6.5500, -0.7667, 2),
    ('Konongo', 6.6167, -1.2167, 2), ('Mampong', 7.0667, -1.4000, 2), ('Ejura', 7.3833, -1.3667, 2),
    ('Assin Fosu', 5.7000, -1.2833, 2), ('Dunkwa', 5.9667, -1.7833, 2), ('Bibiani', 6.4667, -2.3333, 2),
    ('Berekum', 7.4500, -2.5833, 2), ('Dormaa Ahenkro', 7.2667, -2.8833, 2), ('Wenchi', 7.7333, -2.1000, 2),
    ('Atebubu', 7.7500, -0.9833, 2), ('Kintampo', 8.0594, -1.7306, 2), ('Kete Krachi', 7.8000, -0.0333, 2),
    ('Yeji', 8.2167, -0.6500, 2), ('Salaga', 8.5500, -0.5167, 2), ('Bimbilla', 8.8500, 0.0500, 2),
    ('Yendi', 9.4427, -0.0099, 2), ('Savelugu', 9.6167, -0.8167, 2), ('Bole', 9.0333, -2.4833, 2),
    ('Sawla', 9.2833, -2.4000, 2), ('Walewale', 10.3500, -0.8000, 2), ('Navrongo', 10.8946, -1.0924, 2),
    ('Bawku', 11.0594, -0.2417, 2), ('Tumu', 10.8833, -1.9833, 2), ('Jirapa', 10.5333, -2.7000, 2),
    ('Lawra', 10.6500, -2.9000, 2),
]

# Where tier-2 labels start to appear, as a Leaflet zoom level.
TIER2_MIN_ZOOM = 7.75


def as_config():
    """JSON-ready list for the dashboard."""
    return [{'name': n, 'lat': lat, 'lon': lon, 'tier': tier} for n, lat, lon, tier in PLACES]
