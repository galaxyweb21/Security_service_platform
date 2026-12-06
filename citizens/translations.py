"""
Translations for the citizen portal. Pure Python (no Django).

STATUS: DRAFT. These were written without a native-speaker review and MUST be
checked by fluent speakers (ideally a translator who knows public-safety wording)
before they are shown to the public. Anything missing here falls back to English,
so a gap is never an error, just English text.

How it works: the English text is the key. Add a language by adding a dict below
and listing it in LANGUAGES. Phone numbers (112, 191, 192, 193) are never translated.
"""

DEFAULT_LANGUAGE = 'en'

# code -> name written in that language
LANGUAGES = {
    'en': 'English',
    'tw': 'Twi',
    'ha': 'Hausa',
    'ee': 'Eʋegbe',
}

# Languages shown unless CITIZEN_LANGUAGES says otherwise. Eʋegbe has the thinnest
# coverage, so it is opt-in until it has been reviewed.
DEFAULT_ENABLED = ('en', 'tw', 'ha')

TRANSLATIONS = {
    'tw': {
        'Ghana Security Platform': 'Ghana Banbɔ Nhyehyɛe',
        'Choose how you want to use the platform.': 'Yi sɛnea wopɛ sɛ wode di dwuma.',
        'For citizens': 'Ma ɔmanfoɔ',
        'Staff sign in': 'Adwumayɛfoɔ nkɔmu',
        'For police and agency staff': 'Ma polisifoɔ ne adwumayɛfoɔ',
        'In an emergency call first:': 'Sɛ ɔhaw kɛse bi aba a, di kan frɛ:',
        '(112 any · 191 police · 192 fire · 193 ambulance)': '(112 biara · 191 polisifo · 192 ogya · 193 ambulansi)',
        'Report': 'Bɔ amanneɛ',
        'My reports': "M'amanneɛbɔ",
        'Sign out': 'Fi mu',
        'Sign in': 'Kɔ mu',
        'Register': 'Kyerɛw wo din',
        'Report an incident': 'Bɔ asɛm a asi ho amanneɛ',
        'Is someone in danger right now?': 'Obi wɔ asiane mu seesei ara anaa?',
        'Call 112 first. This service is for reports, not a replacement for calling.':
            'Frɛ 112 kane. Eyi ma wobɔ amanneɛ, ɛnsi frɛ ananmu.',
        'Register with Ghana Card or ECOWAS card': 'Kyerɛw wo din de Ghana Card anaa ECOWAS kaad',
        'See my reports': "Hwɛ m'amanneɛbɔ",
        'How it works': 'Sɛnea ɛyɛ adwuma',
        'Full name': 'Din a edi mu',
        'Mobile number': 'Wo fon nɔma',
        'Card': 'Kaad',
        'Card number': 'Kaad no nɔma',
        'Password': 'Nsɛmfua kokoam',
        'Repeat password': 'San twa wo nsɛmfua kokoam',
        'Confirm your number': 'Si wo nɔma no so mu',
        'Confirm': 'Si so mu',
        'Code': 'Kood',
        'Send a new code': 'Soma kood foforo',
        'What is happening?': 'Deɛ ɛrekɔ so ne dɛn?',
        'Where is it?': 'Ɛwɔ he?',
        'Use my location': 'Fa me beae',
        'Region': 'Mantam',
        'Send report': 'Soma amanneɛ no',
        'Send another report': 'Soma amanneɛ foforo',
        'Report received': 'Yɛanya amanneɛ no',
        'You have not sent any reports yet.': 'Wonsomaa amanneɛ biara da.',
        'Fire': 'Ogya',
        'Medical emergency': 'Ayaresa ɔhaw',
        'Road accident': 'Kwan so akwanhyia',
        'Crime': 'Bɔne',
        'Suspicious activity': 'Nneɛma a ɛyɛ hoahoa',
    },
    'ha': {
        'Ghana Security Platform': 'Dandalin Tsaron Ghana',
        'Choose how you want to use the platform.': 'Zaɓi yadda kake so ka yi amfani da dandalin.',
        'For citizens': 'Ga ’yan ƙasa',
        'Staff sign in': 'Shigar ma’aikata',
        'For police and agency staff': 'Ga ’yan sanda da ma’aikatan hukuma',
        'In an emergency call first:': 'Idan gaggawa ce, fara kira:',
        '(112 any · 191 police · 192 fire · 193 ambulance)': '(112 kowane · 191 ’yan sanda · 192 kashe gobara · 193 motar asibiti)',
        'Report': 'Kai rahoto',
        'My reports': 'Rahotanni na',
        'Sign out': 'Fita',
        'Sign in': 'Shiga',
        'Register': 'Yi rajista',
        'Report an incident': 'Kai rahoton abin da ya faru',
        'Is someone in danger right now?': 'Akwai wanda ke cikin haɗari yanzu?',
        'Call 112 first. This service is for reports, not a replacement for calling.':
            'Kira 112 da farko. Wannan sabis na rahotanni ne, ba maye gurbin kira ba ne.',
        'Register with Ghana Card or ECOWAS card': 'Yi rajista da Katin Ghana ko katin ECOWAS',
        'See my reports': 'Duba rahotanni na',
        'How it works': 'Yadda yake aiki',
        'Full name': 'Cikakken suna',
        'Mobile number': 'Lambar wayar hannu',
        'Card': 'Kati',
        'Card number': 'Lambar katin',
        'Password': 'Kalmar sirri',
        'Repeat password': 'Sake rubuta kalmar sirri',
        'Confirm your number': 'Tabbatar da lambarka',
        'Confirm': 'Tabbatar',
        'Code': 'Lamba',
        'Send a new code': 'Aika sabuwar lamba',
        'What is happening?': 'Me ke faruwa?',
        'Where is it?': 'A ina yake?',
        'Use my location': 'Yi amfani da wurina',
        'Region': 'Yanki',
        'Send report': 'Aika rahoto',
        'Send another report': 'Aika wani rahoto',
        'Report received': 'An karɓi rahoton',
        'You have not sent any reports yet.': 'Ba ka aika da wani rahoto ba tukuna.',
        'Fire': 'Gobara',
        'Medical emergency': 'Gaggawar lafiya',
        'Road accident': 'Hatsarin mota',
        'Crime': 'Laifi',
        'Suspicious activity': 'Abin da ake zargi',
    },
    'ee': {
        'In an emergency call first:': 'Ne hiahiã le asi me la, yɔ gbã:',
        'Report': 'Gblɔ nya',
        'My reports': 'Nye nyatakakawo',
        'Sign out': 'Do go',
        'Sign in': 'Ge ɖe eme',
        'Register': 'Ŋlɔ ŋkɔ',
        'Report an incident': 'Gblɔ nusi dzɔ',
        'Is someone in danger right now?': 'Ame aɖe le afɔku me fifia?',
        'Full name': 'Ŋkɔ blibo',
        'Card number': 'Kaad ƒe xexlẽdzesi',
        'Confirm': 'Ɖe eŋu',
        'What is happening?': 'Nukae le dzɔdzɔm?',
        'Where is it?': 'Afi kae?',
        'Send report': 'Ɖo nyatakakaa',
        'Report received': 'Mexɔ nyatakakaa',
        'Fire': 'Dzo',
    },
}


def enabled_languages(setting=''):
    """Language codes to offer. `setting` is a comma separated list such as 'en,tw,ha,ee'."""
    wanted = [c.strip().lower() for c in str(setting or '').split(',') if c.strip()]
    codes = [c for c in wanted if c in LANGUAGES] or list(DEFAULT_ENABLED)
    if DEFAULT_LANGUAGE not in codes:
        codes.insert(0, DEFAULT_LANGUAGE)
    return codes


def normalise(code, enabled):
    code = (code or '').strip().lower()
    return code if code in enabled else DEFAULT_LANGUAGE


def translate(text, lang):
    """The text in `lang`, or the English text when there is no translation."""
    if lang == DEFAULT_LANGUAGE or text is None:
        return text
    return TRANSLATIONS.get(lang, {}).get(str(text), text)
