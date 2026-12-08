"""Menu icons and bank shortcuts (run: python -m unittest)."""
import unittest

from lotgd.farm import bank_all
from lotgd.icons import AREAS, SKILLS, nav_icon, skill_icon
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
        self.assertIsNone(nav_icon(nav("mail.php?c=1-2")))


class Skills(unittest.TestCase):
    def test_group_icons(self):
        icons = {skill_icon(f"forest.php?op=fight&skill={c}&l=1&c=1") for c in SKILLS}
        self.assertEqual(len(icons), len(SKILLS))
        self.assertEqual(nav_icon(nav("forest.php?op=fight&skill=TS&l=1&c=1")), SKILLS["TS"])
        self.assertEqual(skill_icon("forest.php?op=fight&skill=ZZ&l=1"), "✨")
        self.assertIsNone(skill_icon("forest.php?op=fight&c=1"))

    def test_groups_get_own_header(self):
        from bs4 import BeautifulSoup
        from lotgd.parser import parse_navs
        a = lambda c, k, n: f"<a href='forest.php?op=fight&skill={c}&l=1' accesskey='{k}' class='nav'>{n}</a>"
        html = ("<table><tr><td class='nav'><span class='navhead'>Special Abilities</span>"
                "<span class='navhelp'><span>Thieving Skills (5 points)</span></span>" + a("TS", "I", "Insult") +
                "<span class='navhelp'><span>Mystical Powers (2 points)</span></span>" + a("MP", "R", "Regeneration") +
                "</td></tr></table>")
        navs = parse_navs(BeautifulSoup(html, "html.parser"))
        self.assertEqual([n.section for n in navs], ["Thieving Skills (5 points)", "Mystical Powers (2 points)"])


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
