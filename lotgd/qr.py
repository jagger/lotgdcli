"""Render an otpauth:// enrollment URI as a terminal QR code (drawn locally: the
secret never goes to a QR web service)."""
import re

import segno

OTPAUTH = re.compile(r"otpauth://\S+")


def find_otpauth(text):
    m = OTPAUTH.search(text or "")
    return m.group(0) if m else None


_DEFAULTS = {"algorithm": "SHA1", "digits": "6", "period": "30"}


def compact_uri(uri):
    """Drop parameters that equal every authenticator's default (SHA1, 6 digits, 30s):
    a shorter URI is a smaller QR, which matters in a terminal. Others are kept."""
    base, _, query = uri.partition("?")
    kept = [kv for kv in query.split("&") if kv.partition("=")[::2][0:2] != ("algorithm", "SHA1")
            and not any(kv == f"{k}={v}" for k, v in _DEFAULTS.items())]
    return base + ("?" + "&".join(kept) if kept else "")


def qr_lines(uri, border=2):
    """Two QR rows per text line using half blocks. Light modules are filled and dark
    ones are blank, the way `qrencode -t UTF8` does it for a dark terminal, so the
    code scans as dark-on-light there."""
    matrix = [list(row) for row in segno.make(compact_uri(uri), error="l").matrix_iter(border=border)]
    if len(matrix) % 2:
        matrix.append([0] * len(matrix[0]))  # pad with a light row
    glyph = {(0, 0): "█", (0, 1): "▀", (1, 0): "▄", (1, 1): " "}  # (top dark, bottom dark)
    return ["".join(glyph[(top, bot)] for top, bot in zip(matrix[y], matrix[y + 1]))
            for y in range(0, len(matrix), 2)]
