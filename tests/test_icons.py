"""Menu icons and bank shortcuts (run: python -m unittest)."""
import unittest

from lotgd.farm import bank_all
from lotgd.icons import AREAS, nav_icon
from lotgd.parser import Form, Field, Nav, Page


def nav(href, label="x"):
    return Nav("", "", label, href)


class Icons(unittest.TestCase):
    def test_areas_unique(self):
        icons = [nav_icon(nav(f"{a}.php?c=1-2")) for a in AREAS]
        self.assertTrue(all(icons))
        self.assertEqual(len(icons), len(set(icons)))

    def test_fight_actions(self):
        fight = {nav_icon(nav(h)) for h in ("forest.php?op=fight&c=1", "forest.php?op=run&c=1",
                                            "forest.php?op=fight&skill=MP&l=1&c=1")}
        self.assertEqual(len(fight), 3)
        self.assertFalse(fight & set(AREAS.values()))
        self.assertIsNone(nav_icon(nav("news.php?c=1-2")))


class BankAll(unittest.TestCase):
    def page(self, label, gold="1,200", bank="3,400"):
        form = Form("bank.php?op=depositfinish", "post", [Field("amount", "text", "")], [(None, "x", label)])
        p = Page.__new__(Page)
        p.forms, p.stats = [form], [("Gold", gold), ("Bankgold", bank)]
        return p

    def test_deposit_and_withdraw(self):
        self.assertEqual(bank_all(self.page("Deposit"))[0][2:], ("amount", 1200))
        self.assertEqual(bank_all(self.page("Withdraw"))[0][2:], ("amount", 3400))

    def test_nothing_to_move(self):
        self.assertEqual(bank_all(self.page("Deposit", gold="0")), [])


if __name__ == "__main__":
    unittest.main()
