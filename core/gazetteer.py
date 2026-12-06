"""
Place names for the dashboard map (pure Python, no Django).

ORIENTATION ONLY. Coordinates are approximate (typically within a couple of
kilometres of the town centre) and were entered by hand. Nothing operational
uses them: dispatch measures from incident and station coordinates, never from
this list. Replace or extend it with an official gazetteer when one is available.

rank 1: regional capitals (always shown)
rank 2: other cities and large towns (shown from the opening zoom)
rank 3: smaller towns (shown when zoomed in)
"""

# (name, region code, lat, lon, rank)
PLACES = [
    # --- regional capitals
    ('Accra', 'GA', 5.6037, -0.1870, 1),
    ('Kumasi', 'AS', 6.6885, -1.6244, 1),
    ('Sekondi-Takoradi', 'WR', 4.9160, -1.7350, 1),
    ('Koforidua', 'ER', 6.0941, -0.2593, 1),
    ('Tamale', 'NR', 9.4075, -0.8534, 1),
    ('Ho', 'VR', 6.6008, 0.4713, 1),
    ('Cape Coast', 'CR', 5.1053, -1.2466, 1),
    ('Bolgatanga', 'UE', 10.7856, -0.8514, 1),
    ('Wa', 'UW', 10.0601, -2.5099, 1),
    ('Sunyani', 'BA', 7.3349, -2.3123, 1),
    ('Goaso', 'AH', 6.8014, -2.5185, 1),
    ('Techiman', 'BO', 7.5876, -1.9330, 1),
    ('Dambai', 'OT', 8.0667, 0.1833, 1),
    ('Nalerigu', 'NE', 10.5239, -0.3689, 1),
    ('Damongo', 'SA', 9.0833, -1.8167, 1),
    ('Sefwi Wiawso', 'WE', 6.2056, -2.4858, 1),
    # --- cities and large towns
    ('Tema', 'GA', 5.6698, 0.0166, 2),
    ('Obuasi', 'AS', 6.2000, -1.6667, 2),
    ('Tarkwa', 'WR', 5.3000, -1.9833, 2),
    ('Kasoa', 'CR', 5.5349, -0.4167, 2),
    ('Hohoe', 'VR', 7.1500, 0.4700, 2),
    ('Keta', 'VR', 5.9167, 0.9833, 2),
    ('Aflao', 'VR', 6.1167, 1.1833, 2),
    ('Yendi', 'NR', 9.4333, -0.0167, 2),
    ('Bawku', 'UE', 11.0600, -0.2400, 2),
    ('Navrongo', 'UE', 10.8956, -1.0920, 2),
    ('Nkawkaw', 'ER', 6.5500, -0.7667, 2),
    ('Nsawam', 'ER', 5.8000, -0.3500, 2),
    ('Winneba', 'CR', 5.3500, -0.6300, 2),
    ('Agona Swedru', 'CR', 5.5333, -0.7000, 2),
    ('Konongo', 'AS', 6.6167, -1.2167, 2),
    ('Ejisu', 'AS', 6.7333, -1.4667, 2),
    ('Berekum', 'BA', 7.4500, -2.5833, 2),
    ('Dormaa Ahenkro', 'BA', 7.2833, -2.8833, 2),
    ('Kintampo', 'BO', 8.0560, -1.7311, 2),
    ('Wenchi', 'BA', 7.7333, -2.1000, 2),
    ('Akim Oda', 'ER', 5.9272, -0.9867, 2),
    ('Elmina', 'CR', 5.0833, -1.3500, 2),
    ('Axim', 'WR', 4.8667, -2.2333, 2),
    ('Bibiani', 'WE', 6.4667, -2.3333, 2),
    # --- smaller towns
    ('Half Assini', 'WR', 5.0500, -2.8833, 3),
    ('Elubo', 'WR', 5.2833, -2.7667, 3),
    ('Prestea', 'WR', 5.4333, -2.1500, 3),
    ('Enchi', 'WE', 5.8167, -2.8167, 3),
    ('Saltpond', 'CR', 5.2000, -1.0667, 3),
    ('Mankessim', 'CR', 5.2667, -1.0167, 3),
    ('Asamankese', 'ER', 5.8667, -0.6667, 3),
    ('Akosombo', 'ER', 6.2833, 0.0500, 3),
    ('Ada Foah', 'GA', 5.7833, 0.6333, 3),
    ('Sogakope', 'VR', 6.0000, 0.6000, 3),
    ('Akatsi', 'VR', 6.1167, 0.8000, 3),
    ('Kpando', 'VR', 7.0000, 0.3000, 3),
    ('Nkwanta', 'OT', 8.2667, 0.5167, 3),
    ('Kete Krachi', 'OT', 7.8000, -0.0333, 3),
    ('Bekwai', 'AS', 6.4500, -1.5833, 3),
    ('Offinso', 'AS', 6.9000, -1.6500, 3),
    ('Mampong', 'AS', 7.0624, -1.4010, 3),
    ('Atebubu', 'BO', 7.7500, -0.9833, 3),
    ('Nkoranza', 'BO', 7.5667, -1.7000, 3),
    ('Salaga', 'SA', 8.5500, -0.5167, 3),
    ('Bole', 'SA', 9.0333, -2.4833, 3),
    ('Sawla', 'SA', 9.2833, -2.4167, 3),
    ('Bimbilla', 'NR', 8.8500, 0.0667, 3),
    ('Tolon', 'NR', 9.4333, -1.0667, 3),
    ('Savelugu', 'NR', 9.6244, -0.8267, 3),
    ('Walewale', 'NE', 10.3500, -0.8000, 3),
    ('Gambaga', 'NE', 10.5333, -0.4333, 3),
    ('Chereponi', 'NE', 10.1333, 0.2167, 3),
    ('Sandema', 'UE', 10.7167, -1.2833, 3),
    ('Zebilla', 'UE', 10.9333, -0.4500, 3),
    ('Tumu', 'UW', 10.8833, -1.9833, 3),
    ('Jirapa', 'UW', 10.5333, -2.7000, 3),
    ('Lawra', 'UW', 10.6500, -2.9000, 3),
    ('Nandom', 'UW', 10.8500, -2.7667, 3),
]

# Water bodies / landmarks drawn as italic labels (no dot): (name, lat, lon)
LANDMARKS = [
    ('Lake Volta', 7.30, 0.00),
    ('Gulf of Guinea', 4.45, -0.90),
]


def as_config():
    """Compact form for the dashboard: [name, region, lat, lon, rank]."""
    return {'places': [list(p) for p in PLACES], 'landmarks': [list(x) for x in LANDMARKS]}
