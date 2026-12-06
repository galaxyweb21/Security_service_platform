"""Deterministic SYNTHETIC registry details (address, contact, enrolment references) for demo persons. No real data."""

import random

STREETS = ['Oxford Street', 'Liberation Road', 'Ring Road', 'Kumasi Road', 'Cape Coast Road', 'Market Lane', 'Church Street',
           'Independence Avenue', 'Palm Close', 'Airport Residential', 'Harbour Road', 'Mango Lane']
DISTRICTS = ['Ablekuma North', 'Kpone Katamanso', 'Asokwa', 'Tema West', 'Sekondi', 'Tamale Central', 'Ho Municipal', 'Cape Coast South',
             'Bolgatanga', 'Wa Municipal', 'Koforidua', 'Sunyani']
JOBS = ['Trader', 'Driver', 'Teacher', 'Mechanic', 'Farmer', 'Nurse', 'Tailor', 'Student', 'Electrician', 'Security guard', 'Fishmonger']
KIN = ['Ama', 'Kofi', 'Esi', 'Yaw', 'Abena', 'Kwame', 'Akua', 'Kojo']


def synthetic_detail(person_id, region_code, centroid):
    """Returns the field values for one RegistryDetail. Same input, same output. Phone numbers use a reserved fake range."""
    rng = random.Random('registry-%s' % person_id)
    lat, lon = centroid
    return {
        'house_address': '%d %s, %s' % (rng.randint(1, 240), rng.choice(STREETS), rng.choice(DISTRICTS)),
        'digital_address': '%s-%03d-%04d' % (region_code, rng.randint(100, 999), rng.randint(1000, 9999)),
        'district': rng.choice(DISTRICTS),
        'latitude': round(lat + rng.uniform(-0.05, 0.05), 5),
        'longitude': round(lon + rng.uniform(-0.05, 0.05), 5),
        'phone': '+233 20 000 %04d' % rng.randint(0, 9999),
        'occupation': rng.choice(JOBS),
        'next_of_kin': '%s (relative), +233 20 000 %04d' % (rng.choice(KIN), rng.randint(0, 9999)),
        'fingerprint_ref': 'SYN-FP-%06d' % rng.randint(0, 999999),
        'photo_ref': 'SYN-PH-%06d' % rng.randint(0, 999999),
        'is_synthetic': True,
    }
