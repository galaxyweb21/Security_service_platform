import io
import json
import zipfile
from datetime import datetime

from core import evidence_pack as ep


def sample():
    files = {'incident.json': ep.json_bytes({'id': 5}), 'timeline.csv': ep.csv_bytes(['time', 'what'], [['t', 'x']])}
    return ep.build_pack(files, {'incident': 5, 'exported_by': 'police_demo', 'exported_at': '2026-12-05T10:00:00'})


def rewrite(data, change):
    src = zipfile.ZipFile(io.BytesIO(data))
    out = io.BytesIO()
    with zipfile.ZipFile(out, 'w') as z:
        items = {n: src.read(n) for n in src.namelist()}
        change(items)
        for n, b in items.items():
            z.writestr(n, b)
    return out.getvalue()


def test_fresh_pack_verifies_and_seal_matches():
    data, seal, _ = sample()
    r = ep.verify_pack(data, expect_seal=seal)
    assert r['intact'] and r['seal'] == seal and r['checked'] == 3


def test_changed_file_is_detected():
    data, _, _ = sample()
    bad = rewrite(data, lambda i: i.__setitem__('timeline.csv', b'edited'))
    r = ep.verify_pack(bad)
    assert not r['intact'] and any('Changed file: timeline.csv' in p for p in r['problems'])


def test_added_and_removed_files_are_detected():
    data, _, _ = sample()
    assert any('Extra file' in p for p in ep.verify_pack(rewrite(data, lambda i: i.__setitem__('extra.txt', b'x')))['problems'])
    assert any('Missing file' in p for p in ep.verify_pack(rewrite(data, lambda i: i.pop('incident.json')))['problems'])


def test_edited_files_and_matching_manifest_still_fail_against_the_audit_seal():
    data, seal, _ = sample()

    def forge(items):
        items['timeline.csv'] = b'forged'
        m = json.loads(items['manifest.json'])
        for f in m['files']:
            if f['name'] == 'timeline.csv':
                f['sha256'], f['bytes'] = ep.sha256(b'forged'), 6
        m['seal'] = ep.seal_of(m['files'], m['details'])
        items['manifest.json'] = ep.json_bytes(m)
    r = ep.verify_pack(rewrite(data, forge), expect_seal=seal)
    assert not r['intact'] and any('audit trail' in p for p in r['problems'])
    assert ep.verify_pack(rewrite(data, forge))['intact']      # consistent on its own: that is why the audit seal matters


def test_garbage_input():
    assert not ep.verify_pack(b'not a zip')['intact']


def test_csv_formula_cells_are_neutralised():
    body = ep.csv_bytes(['a'], [['=HYPERLINK("http://x")'], ['+1'], ['normal'], [None]]).decode('utf-8-sig')
    assert "'=HYPERLINK" in body and "'+1" in body and 'normal' in body


def test_timeline_sorted_and_skips_missing_times():
    rows = ep.timeline([(datetime(2026, 1, 2), 'b', 'second'), (None, 'x', 'skip'), (datetime(2026, 1, 1), 'a', 'first')])
    assert [r[2] for r in rows] == ['first', 'second']


def test_pack_is_repeatable():
    a, b = sample(), sample()
    assert a[1] == b[1] and a[0] == b[0]
