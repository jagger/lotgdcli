"""The skin picker must not swallow the Preferences form (run: python -m unittest)."""
import unittest

from lotgd.parser import parse

PREFS = """<html><head><title>Preferences</title></head><body><table><tr><td class='headrow'>
<form action='prefs.php?op=save' method='POST'><table>
<tr><td>Email</td><td><input name='email' value='a@b.c'></td></tr>
<tr><td>Skin</td><td><select name='template'><option value='x'>X</option></select></td></tr>
<tr><td><input type='submit' value='Save'></td></tr></table></form>
</td></tr></table></body></html>"""

SKIN_ONLY = PREFS.replace("<input name='email' value='a@b.c'>", "")


class PrefsFormTest(unittest.TestCase):
    def test_prefs_form_survives(self):
        forms = parse(PREFS).forms
        self.assertEqual(len(forms), 1)
        self.assertEqual([f.name for f in forms[0].fields], ["email"])

    def test_standalone_skin_picker_is_dropped(self):
        self.assertEqual(parse(SKIN_ONLY).forms, [])


if __name__ == "__main__":
    unittest.main()
