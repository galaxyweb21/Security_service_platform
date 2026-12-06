"""
Ghana's 16 regions: display names and approximate centroids (lat, lon).

Single source of truth for the dashboard map, the seed data and API output.
Codes match identities.models.Person.REGION_CHOICES.
"""

REGION_NAMES = {
    'GA': 'Greater Accra',
    'AS': 'Ashanti',
    'WR': 'Western',
    'ER': 'Eastern',
    'NR': 'Northern',
    'VR': 'Volta',
    'CR': 'Central',
    'UE': 'Upper East',
    'UW': 'Upper West',
    'BA': 'Bono',
    'AH': 'Ahafo',
    'BO': 'Bono East',
    'OT': 'Oti',
    'NE': 'North East',
    'SA': 'Savannah',
    'WE': 'Western North',
}

REGION_CENTROIDS = {
    'GA': (5.6037, -0.1870), 'AS': (6.6885, -1.6244),
    'WR': (5.5000, -2.5000), 'ER': (6.0833, -0.2500),
    'NR': (9.4000, -0.8500), 'VR': (6.6000, 0.4500),
    'CR': (5.5000, -1.0000), 'UE': (10.7500, -0.7500),
    'UW': (10.5000, -2.5000), 'BA': (7.3333, -2.3333),
    'AH': (7.0833, -2.4833), 'BO': (7.5833, -1.6667),
    'OT': (7.9000, 0.3000), 'NE': (10.3500, -0.5000),
    'SA': (9.0833, -1.8167), 'WE': (6.3000, -2.8000),
}


def region_name(code):
    """Human-readable region name, falling back to the code itself."""
    return REGION_NAMES.get(code, code)
