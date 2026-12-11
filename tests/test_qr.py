"""TOTP enrollment QR (run: python -m unittest)."""
import unittest

from lotgd.qr import find_otpauth, qr_lines

URI = "otpauth://totp/Game%3AUser?secret=ABCDEFGHIJKLMNOP&issuer=Game&algorithm=SHA1&digits=6&period=30"


class QrTest(unittest.TestCase):
    def test_find_uri(self):
        self.assertEqual(find_otpauth(f"Enrollment URI:\n{URI}\n\nThen enter"), URI)
        self.assertIsNone(find_otpauth("no code here"))

    def test_lines_are_square_ish_and_even_width(self):
        rows = qr_lines(URI)
        self.assertTrue(len({len(r) for r in rows}) == 1)
        self.assertLess(abs(len(rows) * 2 - len(rows[0])), 3)  # 2 modules per row


if __name__ == "__main__":
    unittest.main()
