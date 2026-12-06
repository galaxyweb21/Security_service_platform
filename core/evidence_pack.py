"""
Evidence pack for one incident: a ZIP of plain files plus a manifest of SHA-256 fingerprints. Pure Python (no Django).

What the manifest gives you
  * Any change to any file inside the ZIP (or a file added or removed) is detected by `verify_pack`.
  * The pack carries one `seal` (a hash over all the file fingerprints and the pack's details). The platform writes that seal
    into the tamper-evident audit trail when the pack is exported, so a pack can later be checked against the audit trail:
    editing the manifest to match edited files changes the seal, and the seal will not match the audit record.

What it does not give you: proof of who created the underlying data, or that the data was true. It proves the pack is
what the platform produced at the time.
"""

import csv
import hashlib
import io
import json
import zipfile

FORMAT = 1
MANIFEST = 'manifest.json'
_FORMULA_START = ('=', '+', '-', '@', '\t', '\r')


def safe_cell(value):
    """Spreadsheet programs run text that starts with = + - @ as a formula; make such text inert."""
    if value is None:
        return ''
    text = str(value)
    return "'" + text if text.startswith(_FORMULA_START) else text


def csv_bytes(header, rows):
    out = io.StringIO(newline='')
    w = csv.writer(out, lineterminator='\r\n')
    w.writerow(header)
    for row in rows:
        w.writerow([safe_cell(c) for c in row])
    return ('﻿' + out.getvalue()).encode('utf-8')      # BOM so Excel reads UTF-8 correctly


def json_bytes(obj):
    return (json.dumps(obj, indent=2, sort_keys=True, ensure_ascii=False, default=str) + '\n').encode('utf-8')


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def seal_of(files_meta, details):
    """files_meta: [{'name','sha256','bytes'}]. Order independent."""
    canon = json.dumps({'details': details, 'files': sorted(files_meta, key=lambda f: f['name'])},
                       sort_keys=True, separators=(',', ':'), ensure_ascii=False)
    return sha256(canon.encode('utf-8'))


def timeline(events):
    """events: (datetime, source, text). Returns rows sorted by time: [iso, source, text]."""
    rows = sorted((e for e in events if e[0] is not None), key=lambda e: e[0])
    return [[when.isoformat(), source, text] for when, source, text in rows]


VERIFY_TEXT = """HOW TO CHECK THIS PACK
1. Do not open or edit the files first; copy the ZIP somewhere safe.
2. On a computer with this platform's code:  python manage.py verify_evidence_pack <this file.zip>
   Add  --expect-seal <seal>  with the seal recorded in the audit trail (action EvidenceExport).
3. "INTACT" means every file is exactly as exported. Any other result means the pack was changed.
This pack holds no video or images. Camera sightings list only where, when and what kind of detection.
Personal records linked to the incident are NOT copied here; ask an authorised officer to look them up on the platform.
"""


def build_pack(files, details):
    """files: {name: bytes}. Returns (zip_bytes, seal, manifest_dict)."""
    files = dict(files)
    files['README_VERIFY.txt'] = VERIFY_TEXT.encode('utf-8')
    meta = [{'name': n, 'sha256': sha256(b), 'bytes': len(b)} for n, b in sorted(files.items())]
    seal = seal_of(meta, details)
    manifest = {'format': FORMAT, 'details': details, 'files': meta, 'seal': seal}
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, 'w', zipfile.ZIP_DEFLATED) as z:
        for name, data in sorted(files.items()):
            info = zipfile.ZipInfo(name, date_time=(2026, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            z.writestr(info, data)
        z.writestr(zipfile.ZipInfo(MANIFEST, date_time=(2026, 1, 1, 0, 0, 0)), json_bytes(manifest))
    return buf.getvalue(), seal, manifest


def verify_pack(data, expect_seal=None):
    """Returns {'intact': bool, 'seal': str|None, 'problems': [...], 'checked': n}."""
    problems = []
    try:
        z = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile:
        return {'intact': False, 'seal': None, 'problems': ['Not a valid ZIP file.'], 'checked': 0}
    with z:
        names = set(z.namelist())
        if MANIFEST not in names:
            return {'intact': False, 'seal': None, 'problems': ['manifest.json is missing.'], 'checked': 0}
        try:
            manifest = json.loads(z.read(MANIFEST).decode('utf-8'))
            listed = manifest['files']
            details, claimed = manifest['details'], manifest['seal']
        except (ValueError, KeyError, TypeError):
            return {'intact': False, 'seal': None, 'problems': ['manifest.json is damaged.'], 'checked': 0}
        checked = 0
        for f in listed:
            n = f.get('name')
            if n not in names:
                problems.append('Missing file: %s' % n)
                continue
            body = z.read(n)
            checked += 1
            if sha256(body) != f.get('sha256') or len(body) != f.get('bytes'):
                problems.append('Changed file: %s' % n)
        for n in sorted(names - {f.get('name') for f in listed} - {MANIFEST}):
            problems.append('Extra file not in the manifest: %s' % n)
        real = seal_of(listed, details)
        if real != claimed:
            problems.append('The manifest does not match its own seal.')
        if expect_seal and real != expect_seal:
            problems.append('The seal does not match the one recorded in the audit trail.')
    return {'intact': not problems, 'seal': real, 'problems': problems, 'checked': checked}
