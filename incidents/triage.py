"""
Incident triage: suggest a type, severity and region from a free-text report,
and spot likely duplicate reports. Pure Python (no Django) so it is unit-tested
on its own.

What this is
------------
A transparent rule engine. Every suggestion lists the exact words that caused it,
so a dispatcher can see *why* and overrule it. It handles English and Ghanaian
Pidgin, plus a small starter lexicon for Twi, Ewe and Hausa.

What this is not
----------------
* Not a replacement for a dispatcher: output is always `needs_human_review`.
* Not trained on real Ghanaian reports. The local-language terms below are a
  STARTER LIST that must be reviewed and extended by native speakers and
  validated against real (consented, anonymised) report data before it is
  relied on. Anything the engine cannot recognise yields no suggestion; it
  never guesses.
* Nothing about individuals: it reads an incident description only.

The upgrade path is a trained multilingual classifier behind the same
`triage()` interface; `TRIAGE_VERSION` is recorded so oversight can tell which
engine produced a suggestion.
"""

import re

TRIAGE_VERSION = 'rules-1'

LOW, MEDIUM, HIGH, CRITICAL = 'LOW', 'MEDIUM', 'HIGH', 'CRITICAL'
_SEVERITY_ORDER = (LOW, MEDIUM, HIGH, CRITICAL)

# ----------------------------------------------------------------------
# Lexicon: phrase -> weight, per incident type (types match Incident.INCIDENT_TYPES)
# ----------------------------------------------------------------------

TYPE_TERMS = {
    'CRIME': {
        'armed robbery': 4, 'armed robbers': 4, 'robbery': 3, 'robbers': 3, 'robbed': 3,
        'thief': 2, 'thieves': 2, 'theft': 2, 'burglary': 3, 'break in': 2, 'broke into': 2,
        'assault': 3, 'attacked': 2, 'stabbed': 3, 'stabbing': 3, 'shooting': 3, 'shot': 2,
        'gunshots': 3, 'kidnap': 4, 'kidnapped': 4, 'kidnapping': 4, 'murder': 4, 'rape': 4,
        'snatched': 2, 'mugged': 3, 'hostage': 4,
        'dem rob': 3, 'dem don thief': 3, 'dem don shoot': 3, 'thief dey': 3,
        'barawo': 2,                                   # Hausa: thief (starter)
    },
    'FIRE': {
        'on fire': 4, 'caught fire': 4, 'fire': 3, 'burning': 3, 'flames': 3, 'smoke': 2,
        'gas leak': 2, 'explosion': 3, 'exploded': 3, 'blaze': 3,
        'fire dey': 4, 'fire dey burn': 4,
        'ogya': 3,                                     # Twi: fire (starter)
        'dzo': 3,                                      # Ewe: fire (starter)
        'wuta': 3, 'gobara': 3,                        # Hausa: fire (starter)
    },
    'ACCIDENT': {
        'accident': 3, 'crash': 3, 'crashed': 3, 'collision': 3, 'collided': 3, 'ran over': 3,
        'knocked down': 3, 'overturned': 3, 'head on': 2, 'hit and run': 4, 'pile up': 3,
        'okada': 1, 'trotro': 1, 'pedestrian': 1, 'motorbike': 1,
        'accident dey': 4,
    },
    'MEDICAL': {
        'unconscious': 3, 'not breathing': 4, 'heart attack': 4, 'collapsed': 3, 'seizure': 3,
        'bleeding': 3, 'snake bite': 3, 'ambulance': 3, 'fainted': 2, 'poisoned': 3,
        'poisoning': 3, 'drowning': 4, 'in labour': 3, 'stroke': 3, 'choking': 3,
        'blood dey': 3,
    },
    'SUSPICIOUS': {
        'suspicious': 3, 'unattended bag': 4, 'unattended package': 4, 'abandoned bag': 4,
        'unknown vehicle': 2, 'loitering': 2, 'strange men': 2, 'strange man': 2,
        'drone': 2, 'unusual': 1, 'following': 1,
    },
}

# Baseline severity per type; cues below can raise it.
TYPE_BASELINE = {'FIRE': HIGH, 'MEDICAL': HIGH, 'ACCIDENT': MEDIUM, 'CRIME': MEDIUM, 'SUSPICIOUS': LOW}

CRITICAL_CUES = frozenset({
    'armed', 'gun', 'guns', 'gunshots', 'shooting', 'trapped', 'not breathing', 'explosion',
    'exploded', 'kidnap', 'kidnapped', 'hostage', 'bomb', 'dying', 'dead', 'died', 'murder',
    'drowning', 'heart attack', 'mass casualty', 'spreading', 'person don die', 'dem don shoot',
})
HIGH_CUES = frozenset({
    'injured', 'bleeding', 'stabbed', 'caught fire', 'on fire', 'burning', 'flames', 'unconscious',
    'collapsed', 'robbery', 'robbers', 'hit and run', 'overturned', 'gas leak', 'fire dey',
    'seizure', 'snake bite', 'in labour', 'poisoned', 'children',
})
DEESCALATORS = frozenset({'minor', 'small', 'slight', 'false alarm', 'no injuries', 'no one hurt'})

NEGATORS = frozenset({'no', 'not', 'without', 'never', 'nothing'})

# City / town -> region code (codes match core.regions.REGION_NAMES). Not exhaustive.
PLACES = {
    'accra': 'GA', 'tema': 'GA', 'madina': 'GA', 'kaneshie': 'GA', 'osu': 'GA', 'makola': 'GA',
    'achimota': 'GA', 'kasoa': 'CR', 'cape coast': 'CR', 'winneba': 'CR', 'elmina': 'CR',
    'kumasi': 'AS', 'obuasi': 'AS', 'ejisu': 'AS', 'takoradi': 'WR', 'tarkwa': 'WR',
    'sekondi': 'WR', 'koforidua': 'ER', 'nsawam': 'ER', 'akosombo': 'ER', 'tamale': 'NR',
    'yendi': 'NR', 'bolgatanga': 'UE', 'bawku': 'UE', 'wa': None, 'sunyani': 'BA',
    'berekum': 'BA', 'techiman': 'BO', 'kintampo': 'BO', 'goaso': 'AH', 'damongo': 'SA',
    'bole': 'SA', 'nalerigu': 'NE', 'walewale': 'NE', 'dambai': 'OT', 'sefwi wiawso': 'WE',
    'bibiani': 'WE', 'ho': None, 'hohoe': 'VR', 'keta': 'VR', 'aflao': 'VR',
}
# 'wa' and 'ho' are real towns but also ordinary words; they are deliberately not matched.

STOPWORDS = frozenset(
    'a an the and or of in on at to is are was were be been it its this that there here '
    'with for from by near at again please help pls now just very has have had dey don'.split()
)


# ----------------------------------------------------------------------
# Text helpers
# ----------------------------------------------------------------------

def tokenize(text):
    """Lower-case word tokens; punctuation is dropped, letters like 'ɔ' and 'ɛ' are kept."""
    return re.findall(r"[\w']+", (text or '').lower())


_GUNFIRE = re.compile(r'\b(open(?:ed|ing)?\s+fire|gunfire)\b')


def _normalise_gunfire(text):
    """'opened fire' / 'gunfire' describe shooting, not a blaze; avoid scoring FIRE."""
    return _GUNFIRE.sub('gunshots', (text or '').lower())


def _find(tokens, phrase_tokens):
    """Yield start indexes where phrase_tokens occurs in tokens."""
    n = len(phrase_tokens)
    for i in range(len(tokens) - n + 1):
        if tokens[i:i + n] == phrase_tokens:
            yield i


def _hits(tokens, phrases):
    """
    Phrases found in `tokens`, as {phrase: count}. A hit directly preceded by a
    negator ("no fire", "not burning") is ignored.
    """
    found = {}
    for phrase in phrases:
        ptoks = phrase.split()
        for i in _find(tokens, ptoks):
            if i > 0 and tokens[i - 1] in NEGATORS and phrase != 'not breathing':
                continue
            found[phrase] = found.get(phrase, 0) + 1
    return found


def _raise_to(current, level):
    return level if _SEVERITY_ORDER.index(level) > _SEVERITY_ORDER.index(current) else current


def _lower_one(level):
    i = _SEVERITY_ORDER.index(level)
    return _SEVERITY_ORDER[max(0, i - 1)]


# ----------------------------------------------------------------------
# Public API
# ----------------------------------------------------------------------

def detect_region(text):
    """Region code for the first known place named in the text, else None."""
    tokens = tokenize(text)
    best = None
    for place, code in PLACES.items():
        if code is None:
            continue
        for i in _find(tokens, place.split()):
            if best is None or i < best[0]:
                best = (i, code, place)
    return (best[1], best[2]) if best else (None, None)


def triage(text):
    """
    Suggest how to classify a free-text report.

    Returns a dict:
        incident_type   one of CRIME/FIRE/ACCIDENT/MEDICAL/SUSPICIOUS, or None
        severity        LOW/MEDIUM/HIGH/CRITICAL, or None when nothing was recognised
        region          region code or None, with region_hint (the place named)
        confidence      'high' | 'medium' | 'low' | 'none'
        type_scores     {type: score} for every type that scored
        matched_terms   the words behind the suggestion (explainability)
        needs_human_review   always True
        engine          TRIAGE_VERSION
    """
    tokens = tokenize(_normalise_gunfire(text))
    region, place = detect_region(text)

    type_scores, matched = {}, {}
    for incident_type, terms in TYPE_TERMS.items():
        hits = _hits(tokens, terms)
        if hits:
            type_scores[incident_type] = sum(terms[p] * c for p, c in hits.items())
            matched[incident_type] = sorted(hits)

    result = {
        'incident_type': None, 'severity': None, 'region': region, 'region_hint': place,
        'confidence': 'none', 'type_scores': type_scores, 'matched_terms': [],
        'severity_reasons': [], 'needs_human_review': True, 'engine': TRIAGE_VERSION,
    }
    if not type_scores:
        return result

    ranked = sorted(type_scores.items(), key=lambda kv: (-kv[1], kv[0]))
    best_type, best = ranked[0]
    second = ranked[1][1] if len(ranked) > 1 else 0

    if best >= 4 and best >= 2 * second:
        confidence = 'high'
    elif best >= 3 and best > second:
        confidence = 'medium'
    else:
        confidence = 'low'

    severity = TYPE_BASELINE[best_type]
    reasons = [f'{best_type.lower()} reports start at {severity}']
    critical = _hits(tokens, CRITICAL_CUES)
    high = _hits(tokens, HIGH_CUES)
    if critical:
        severity = _raise_to(severity, CRITICAL)
        reasons.append('life-threat words: ' + ', '.join(sorted(critical)))
    elif high:
        severity = _raise_to(severity, HIGH)
        reasons.append('serious-harm words: ' + ', '.join(sorted(high)))
    calm = _hits(tokens, DEESCALATORS)
    if calm and not critical:
        severity = _lower_one(severity)
        reasons.append('lowered by: ' + ', '.join(sorted(calm)))

    result.update(
        incident_type=best_type, severity=severity, confidence=confidence,
        matched_terms=matched[best_type], severity_reasons=reasons,
    )
    return result


def _content_tokens(text):
    return {t for t in tokenize(text) if t not in STOPWORDS and len(t) > 2}


def jaccard(a, b):
    """Jaccard similarity of two token sets (0..1)."""
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


def find_duplicates(text, candidates, threshold=0.5, limit=3):
    """
    Existing reports that look like the same event.

    `candidates` is an iterable of dicts with at least `id` and `description`
    (the caller restricts them to the same region and a recent time window).
    Returns the best matches, most similar first.
    """
    query = _content_tokens(text)
    scored = []
    for c in candidates:
        score = jaccard(query, _content_tokens(c.get('description', '')))
        if score >= threshold:
            scored.append({**{k: v for k, v in c.items() if k != 'description'},
                           'similarity': round(score, 2)})
    scored.sort(key=lambda c: -c['similarity'])
    return scored[:limit]
