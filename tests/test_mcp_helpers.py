"""Offline checks for the MCP server's pure helpers (run: python -m unittest)."""
import unittest

from lotgd.mcp_server import pick_heal, status_of


class FakePage:
    def __init__(self, stats, bars=None, mail=None, title="Village"):
        self.stats, self.bars, self.mail, self.title = stats, bars or {}, mail, title


class PickHeal(unittest.TestCase):
    OPTS = {10: 16, 50: 81, 70: 113, 100: None}

    def test_percent_of_missing_hp(self):
        # 65/122, target 75% = 92 HP: needs 27 of 57 missing = 47% -> the 50% potion
        self.assertEqual(pick_heal(65, 122, 75, {10: 16, 50: 81, 100: None}), (50, 81))

    def test_already_there(self):
        self.assertIsNone(pick_heal(120, 122, 75, self.OPTS))

    def test_full_heal(self):
        self.assertEqual(pick_heal(10, 100, 100, self.OPTS), (100, None))

    def test_nothing_reaches(self):
        self.assertIsNone(pick_heal(10, 100, 100, {10: 1}))


class Status(unittest.TestCase):
    def test_parse(self):
        p = FakePage([("Level", "11"), ("Hitpoints", "110 / 122"), ("Gold", "1,234"),
                      ("Bankgold", "3,755"), ("Race", "Dwarf"), ("Race", "Dwarf"),
                      ("Buffs", "Stallion Attack (37 rounds left)")],
                     bars={"Experience": (100, "blue")}, mail=(2, 1))
        s = status_of(p)
        self.assertEqual((s["level"], s["hp"], s["max_hp"], s["gold"], s["bank"]), (11, 110, 122, 1234, 3755))
        self.assertTrue(s["ready_for_master"])
        self.assertEqual(s["mail_new"], 2)
        self.assertIn("37 rounds", s["buffs"])


class FakeNav:
    def __init__(self, label, href="x.php"):
        self.label, self.href = label, href


class FarmAction(unittest.TestCase):
    def page(self, *labels):
        return type("P", (), {"navs": [FakeNav(l) for l in labels]})()

    def test_fight(self):
        from lotgd.mcp_server import farm_action
        kind, nav = farm_action(self.page("Fight", "Run", "Regeneration (1)"))
        self.assertEqual((kind, nav.label), ("fight", "Fight"))

    def test_fairy_decline_and_accept(self):
        from lotgd.mcp_server import farm_action
        p = self.page("Give her a gem", "Don't give her a gem")
        self.assertEqual(farm_action(p)[1].label, "Don't give her a gem")
        self.assertEqual(farm_action(p, "accept")[1].label, "Give her a gem")

    def test_forest_menu(self):
        from lotgd.mcp_server import farm_action
        kind, (look, thrill) = farm_action(self.page("Return to Kinhaven", "Healer's Hut",
                                                     "Look for Something to Kill", "Go Thrillseeking",
                                                     "Take your Stallion to Dark Horse Tavern"))
        self.assertEqual((kind, look.label, thrill.label), ("forest", "Look for Something to Kill", "Go Thrillseeking"))

    def test_unknown_never_picks_pvp_or_shops(self):
        from lotgd.mcp_server import farm_action
        self.assertEqual(farm_action(self.page("Slay Other Players", "MightyE's Weaponry", "Ye Olde Bank"))[0], "unknown")



class FarmBank(unittest.TestCase):
    """_farm_bank walks forest -> village -> bank -> deposit -> village -> forest."""

    def setUp(self):
        import lotgd.mcp_server as ms
        self.ms = ms
        self._orig = ms._request
        ms._request = lambda fn, *a: fn(*a)  # skip the rate limiter and daily counter

    def tearDown(self):
        self.ms._request = self._orig

    def client(self, gold, skip=None):
        from lotgd.parser import Form, Field, Page
        nav = lambda label, href: FakeNav(label, href)
        deposit_form = Form("bank.php?op=depositfinish", "post", [Field("amount", "text")],
                            [("", "", "Deposit")])
        pages = {
            "forest": ("The Forest", [nav("Return to Kinhaven", "village.php")], []),
            "village": ("Kinhaven Square", [nav("Ye Olde Bank", "bank.php"), nav("Forest", "forest.php")], []),
            "bank": ("Ye Olde Bank", [nav("Deposit", "bank.php?op=deposit")], []),
            "deposit": ("Ye Olde Bank", [], [deposit_form]),
            "done": ("Ye Olde Bank", [nav("Return to Kinhaven", "village.php")], []),
        }
        route = {"forest.php": "forest", "village.php": "village", "bank.php": "bank",
                 "bank.php?op=deposit": "deposit"}
        if skip:
            pages["village"] = ("Kinhaven Square", [n for n in pages["village"][1] if skip not in n.href], [])
        test = self

        class C:
            def __init__(c):
                c.gold, c.sent, c.visited = gold, [], []
                c.page = c.make("forest")

            def make(c, key):
                title, navs, forms = pages[key]
                c.visited.append(key)
                return Page("", title, None, navs, forms, [("Gold", str(c.gold))], "")

            def get(c, href):
                c.page = c.make(route[href])
                return c.page

            def submit(c, form, values, button):
                c.sent.append(dict(values))
                c.gold -= int(values["amount"])
                c.page = c.make("done")
                return c.page
        return C()

    def test_deposits_everything_above_keep_and_returns_to_forest(self):
        c = self.client(500)
        n, err = self.ms._farm_bank(c, 150)
        self.assertEqual((n, err), (350, None))
        self.assertEqual(c.sent, [{"amount": "350"}])
        self.assertEqual(c.gold, 150)
        self.assertEqual(c.visited, ["forest", "village", "bank", "deposit", "done", "village", "forest"])
        self.assertEqual(c.page.title, "The Forest")

    def test_nothing_to_deposit_sends_nothing(self):
        c = self.client(100)
        self.assertEqual(self.ms._farm_bank(c, 150), (0, None))
        self.assertEqual((c.sent, c.visited), ([], ["forest"]))

    def test_missing_bank_link_stops_with_error(self):
        c = self.client(500, skip="bank.php")
        n, err = self.ms._farm_bank(c, 0)
        self.assertEqual(n, 0)
        self.assertIn("no bank link", err)
        self.assertEqual(c.sent, [])


if __name__ == "__main__":
    unittest.main()


class TableRenderTest(unittest.TestCase):
    def test_data_table_columns_align(self):
        from lotgd.parser import render_text
        from bs4 import BeautifulSoup
        html = ("<table><tr><td><b>Rank</b></td><td><b>Name</b></td><td><b>Kills</b></td></tr>"
                "<tr><td>1</td><td>Alexander</td><td>9</td></tr>"
                "<tr><td>12</td><td>Bo</td><td>10</td></tr></table>")
        lines = render_text(BeautifulSoup(html, "html.parser")).plain.split("\n")
        self.assertEqual(len({l.index("Kills") + 4 if "Kills" in l else len(l) for l in lines[:1]}), 1)
        self.assertEqual(lines[1], "   1  Alexander      9")
        self.assertEqual(lines[2], "  12  Bo            10")


class DivGridRenderTest(unittest.TestCase):
    def test_div_grid_rows_align_and_keep_hotkey_links(self):
        from lotgd.parser import parse
        row = lambda k, n, p: (f'<div class="x-grid"><a href="m.php?slot={k}" accesskey="{k}">[{k}]</a>'
                               f'<span>{n}</span><span>{p}</span></div>')
        html = ('<html><body><div class="x-grid"><span></span><span>Item</span><span>Price</span></div>'
                + row(1, "Dog", "750 gold") + row(2, "Eschaton", "523,000 gold") + "</body></html>")
        p = parse(html)
        lines = p.body.plain.split("\n")
        self.assertIn("[1]  Dog       750 gold", lines)
        self.assertIn("[2]  Eschaton  523,000 gold", lines)
        self.assertEqual([n.key for n in p.navs if n.key], ["1", "2"])
