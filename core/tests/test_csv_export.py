from core import csv_export as c


def test_formula_looking_text_is_defused_and_numbers_are_left_alone():
    for bad in ('=1+1', '+SUM(A1)', '-2+3', '@cmd', '\tx', '\rx'):
        assert c.safe_cell(bad).startswith("'"), bad
    assert c.safe_cell('Kofi') == 'Kofi' and c.safe_cell(None) == '' and c.safe_cell(-5) == -5 and c.safe_cell(0.5) == 0.5


def test_csv_has_bom_header_and_quotes_commas_and_newlines():
    text = c.to_csv(['A', 'B'], [['x, y', 'line1\nline2'], ['=HYPERLINK("http://x")', 3]])
    assert text.startswith('﻿') and text.splitlines()[0] == '﻿A,B'
    assert '"x, y"' in text and "'=HYPERLINK" in text and text.rstrip().endswith(',3')
