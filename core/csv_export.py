"""CSV for spreadsheets. Pure Python. Cells that a spreadsheet could run as a formula are defused (CSV injection)."""

import csv
import io

_DANGEROUS = ('=', '+', '-', '@', '\t', '\r', '\n')


def safe_cell(value):
    """Text that starts like a formula gets a leading apostrophe so Excel and Sheets show it as text. Numbers are left alone."""
    if value is None:
        return ''
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return value
    text = str(value)
    return "'" + text if text.startswith(_DANGEROUS) else text


def to_csv(headers, rows):
    """Returns text with a byte-order mark so Excel opens accented names correctly."""
    out = io.StringIO()
    w = csv.writer(out, lineterminator='\r\n')
    w.writerow([safe_cell(h) for h in headers])
    for row in rows:
        w.writerow([safe_cell(c) for c in row])
    return '﻿' + out.getvalue()
