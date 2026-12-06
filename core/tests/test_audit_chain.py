"""
Pure-Python tests for audit sealing (no Django needed):

    python -m pytest core/tests/test_audit_chain.py
"""

import copy

from core.audit_chain import GENESIS, dumps_block, loads_blocks, make_block, verify_chain


def make_entries(n, start=1):
    return [{'id': i, 'actor_id': i % 3, 'action': 3, 'object_repr': f'PersonLookup[{i}]',
             'changes_text': f'user=u{i} | found=True'} for i in range(start, start + n)]


class Store:
    """A fake audit table plus the seal chain built over it."""

    def __init__(self, entries, key=None, sizes=(4, 3, 5)):
        self.rows = {e['id']: e for e in copy.deepcopy(entries)}
        self.key = key
        self.blocks = []
        ordered = [self.rows[i] for i in sorted(self.rows)]
        pos, prev = 0, GENESIS
        for index, size in enumerate(sizes):
            chunk = ordered[pos:pos + size]
            if not chunk:
                break
            block = make_block(index, prev, chunk, '2026-11-29T12:00:00Z', key)
            self.blocks.append(block)
            prev, pos = block['hash'], pos + size

    def fetch(self, first, last):
        return [self.rows[i] for i in sorted(self.rows) if first <= i <= last]

    def verify(self, **kw):
        return verify_chain(self.blocks, self.fetch, key=kw.pop('key', self.key), **kw)


def test_untouched_history_verifies():
    assert Store(make_entries(12)).verify() == []


def test_edited_entry_is_detected():
    s = Store(make_entries(12))
    s.rows[6]['changes_text'] = 'user=someone_else | found=False'
    problems = s.verify()
    assert len(problems) == 1 and 'block 1' in problems[0]


def test_deleted_entry_is_detected():
    s = Store(make_entries(12))
    del s.rows[2]
    problems = s.verify()
    assert any('block 0' in p and 'deleted or inserted' in p for p in problems)


def test_inserted_entry_inside_a_sealed_range_is_detected():
    entries = make_entries(12)
    s = Store(entries)
    s.rows[3] = {'id': 3, 'actor_id': 9, 'action': 3, 'object_repr': 'forged', 'changes_text': ''}
    assert s.verify()          # replaced content in block 0


def test_entries_after_the_latest_seal_are_not_a_problem():
    s = Store(make_entries(12), sizes=(4, 3))          # ids 1-7 sealed
    s.rows[10] = {'id': 10, 'actor_id': 1, 'action': 3, 'object_repr': 'new', 'changes_text': ''}
    assert s.verify() == []


def test_removed_middle_seal_breaks_the_chain():
    s = Store(make_entries(12))
    del s.blocks[1]
    assert any('chain broken' in p or 'out of sequence' in p for p in s.verify())


def test_altered_seal_record_is_detected():
    s = Store(make_entries(12))
    s.blocks[0]['count'] = 99
    assert s.verify()


def test_reordered_seals_are_detected():
    s = Store(make_entries(12))
    s.blocks[0], s.blocks[1] = s.blocks[1], s.blocks[0]
    assert s.verify()


def test_truncated_seal_file_is_only_caught_by_an_external_hash():
    s = Store(make_entries(12))
    external = s.blocks[-1]['hash']
    s.blocks.pop()
    assert s.verify() == []                                    # internally consistent...
    assert s.verify(expected_last_hash=external)               # ...but the recorded hash exposes it


def test_keyed_chain_cannot_be_rebuilt_without_the_key():
    entries = make_entries(12)
    honest = Store(entries, key='s3cret')
    assert honest.verify() == []

    # An attacker edits a row and re-seals everything with no key / the wrong key.
    attacker = Store(entries, key='guess')
    attacker.rows[6]['changes_text'] = 'edited'
    attacker.blocks = Store(list(attacker.rows.values()), key='guess').blocks
    assert verify_chain(attacker.blocks, attacker.fetch, key='s3cret')


def test_keyed_blocks_need_the_key_to_verify():
    s = Store(make_entries(12), key='s3cret')
    assert any('no key was supplied' in p for p in verify_chain(s.blocks, s.fetch, key=None))


def test_empty_block_cannot_be_sealed():
    try:
        make_block(0, GENESIS, [], 'now')
    except ValueError:
        return
    raise AssertionError('expected ValueError')


def test_seal_file_round_trip_and_bad_lines_are_reported():
    s = Store(make_entries(12))
    lines = [dumps_block(b) for b in s.blocks] + ['{not json', '']
    blocks, errors = loads_blocks(lines)
    assert blocks == s.blocks
    assert errors == ['Seal file line 4 is not valid JSON.']
