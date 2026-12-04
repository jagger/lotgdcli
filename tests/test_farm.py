"""Offline checks for the graveyard/forest farm loops (run: python -m unittest tests.test_farm)."""
import unittest

from lotgd.farm import Farm, grave_action
from lotgd.parser import Page


class Nav:
    def __init__(self, label, href):
        self.label, self.href = label, href


class FakeGrave:
    """A graveyard: each torment costs 20 soul and gives 17 favor; two Fight clicks end a fight."""

    def __init__(self, torments=3, soul=100, favor=10):
        self.torments, self.soul, self.favor, self.round = torments, soul, favor, 0
        self.logged_in, self.sent = True, []
        self.page = self.menu()

    def stats(self):
        return [("Level", "10"), ("Soulpoints", str(self.soul)), ("Favor", str(self.favor)), ("Torments", str(self.torments))]

    def make(self, title, navs, body=""):
        from lotgd.parser import Text
        p = Page("", title, None, navs, [], self.stats(), "")
        p.body = Text(body)
        return p

    def menu(self):
        navs = [Nav("Return to the Shades", "shades.php?c=1-2"), Nav("Enter the Mausoleum", "graveyard.php?op=enter")]
        if self.torments > 0:
            navs.insert(0, Nav("Look for Something to Torment", "graveyard.php?op=search"))
        return self.make("The Graveyard", navs)

    def is_logged_out(self, page):
        return False

    def get(self, href):
        self.sent.append(href)
        if "op=search" in href:
            self.torments -= 1
            self.soul -= 20
            self.round = 0
            self.page = self.make("A fight", [Nav("(F) Torment", "graveyard.php?op=fight&c=1-2"), Nav("(R) Flee", "graveyard.php?op=run&c=1-2")])
        elif "op=fight" in href:
            self.round += 1
            if self.round < 2:
                self.page = self.make("A fight", [Nav("(F) Torment", "graveyard.php?op=fight&c=1-2"), Nav("(R) Flee", "graveyard.php?op=run&c=1-2")])
            else:
                self.favor += 17
                self.page = self.make("Victory", [Nav("Return", "graveyard.php")], "You have tormented a ghoul.")
        elif href.endswith("op=enter"):
            self.page = self.make("The Mausoleum", [Nav("Restore Your Soul", "graveyard.php?op=restore"),
                                                    Nav("Return", "graveyard.php?c=1-2")])
        elif href.endswith("op=restore"):
            self.soul, self.favor = 100, self.favor - 7
            self.page = self.menu()
        else:
            self.page = self.menu()
        return self.page


class Graveyard(unittest.TestCase):
    def test_recognises_pages(self):
        c = FakeGrave()
        self.assertEqual(grave_action(c.page)[0], "grave")
        c.get("graveyard.php?op=search")
        self.assertEqual(grave_action(c.page)[0], "fight")

    def test_torments_until_none_left_and_never_runs(self):
        c = FakeGrave(torments=3, soul=100)
        f = Farm(c).graveyard(torments=10, restore_below_pct=0)
        self.assertEqual(f.won, 3)
        self.assertFalse(any("op=run" in h for h in c.sent))
        self.assertEqual(c.favor, 10 + 3 * 17)

    def test_restores_soul_before_a_torment_when_low(self):
        c = FakeGrave(torments=3, soul=40)  # 40 of an estimated max 100
        f = Farm(c).graveyard(torments=1, restore_below_pct=50)
        self.assertEqual(f.restores, 1)
        self.assertEqual(c.sent[:2], ["graveyard.php?op=enter", "graveyard.php?op=restore"])

    def test_low_soul_with_restore_off_stops(self):
        c = FakeGrave(torments=3, soul=10)
        f = Farm(c).graveyard(torments=2, restore_below_pct=35, restore=False)
        self.assertEqual(f.won, 0)
        self.assertNotIn("graveyard.php?op=restore", c.sent)
        self.assertIn("soul low", f.stop)

    def test_request_budget(self):
        c = FakeGrave(torments=9)
        f = Farm(c, max_requests=4).graveyard(torments=9, restore_below_pct=0)
        self.assertEqual(f.stop, "request budget for this call used up")
        self.assertEqual(f.requests, 4)


if __name__ == "__main__":
    unittest.main()


class HealReserve(unittest.TestCase):
    def test_cost_formula_matches_observed_level_13_range(self):
        from lotgd.farm import heal_cost, heal_reserve
        # notes: a full heal at level 13 (135 max HP) cost ~215-290 gold
        self.assertTrue(215 <= heal_cost(13, 75) <= 290)
        self.assertEqual(heal_cost(1, 100), 0)  # log(1) = 0: free at level 1
        self.assertEqual(heal_reserve(13, 135), heal_cost(13, 102))
        self.assertIsNone(heal_reserve(None, 135))

    def test_reserve_grows_with_level(self):
        from lotgd.farm import heal_reserve
        self.assertLess(heal_reserve(5, 60), heal_reserve(10, 100))
        self.assertLess(heal_reserve(10, 100), heal_reserve(15, 150))


class ReplOptions(unittest.TestCase):
    def test_prompts_use_defaults_and_validate(self):
        from lotgd.repl import Repl
        answers = iter(["", "x", "thrill", "accept", "", "400", "", ""])
        r = Repl.__new__(Repl)
        r.con = type("C", (), {"print": lambda *a, **k: None, "input": lambda s, p: next(answers)})()
        o = r.farm_options("forest")
        self.assertEqual((o["n"], o["mode"], o["fairy"], o["bank_keep"]), (20, "thrill", "accept", 400))
