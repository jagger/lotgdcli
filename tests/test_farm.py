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



class TestOutOfTurns(unittest.TestCase):
    def test_stops_without_requests_at_zero_turns(self):
        from lotgd.parser import Text

        class C:
            logged_in = True
            sent = []

            def is_logged_out(self, page):
                return False

            def get(self, href):
                self.sent.append(href)
                return self.page
        c = C()
        navs = [Nav("(L) Look for Something to Kill", "forest.php?op=search"),
                Nav("(T) Go Thrillseeking", "forest.php?op=search&type=thrill")]
        c.page = Page("", "The Forest", None, navs, [], [("Turns", "0"), ("Hitpoints", "10/10"), ("Level", "1")], "")
        c.page.body = Text("")
        f = Farm(c, check=lambda: None).forest(kills=5, bank_over=0)
        self.assertEqual(f.stop, "out of turns")
        self.assertEqual(c.sent, [])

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


class SavedOptions(unittest.TestCase):
    def test_last_options_become_the_defaults(self):
        import tempfile
        from pathlib import Path
        import lotgd.repl as R
        old = R.FARM_FILE
        with tempfile.TemporaryDirectory() as d:
            R.FARM_FILE = Path(d) / "farm-options.json"
            try:
                self.assertEqual(R.Repl.load_farm_options("forest")["mode"], "look")
                R.Repl.save_farm_options("forest", {"n": 7, "mode": "thrill", "bank_keep": 400, "junk": 1})
                got = R.Repl.load_farm_options("forest")
                self.assertEqual((got["n"], got["mode"], got["bank_keep"], got["fairy"]), (7, "thrill", 400, "auto"))
                self.assertNotIn("junk", got)
                self.assertEqual(R.Repl.load_farm_options("graveyard")["n"], 10)  # kinds are separate
                R.FARM_FILE.write_text("not json")
                self.assertEqual(R.Repl.load_farm_options("forest")["mode"], "look")
            finally:
                R.FARM_FILE = old


class ReplOptions(unittest.TestCase):
    def test_prompts_use_defaults_and_validate(self):
        from lotgd.repl import Repl
        answers = iter(["", "x", "thrill", "accept", "", "400", "", ""])
        r = Repl.__new__(Repl)
        r.con = type("C", (), {"print": lambda *a, **k: None, "input": lambda s, p: next(answers)})()
        from lotgd.repl import FARM_DEFAULTS
        o = r.farm_options("forest", dict(FARM_DEFAULTS["forest"]))
        self.assertEqual((o["n"], o["mode"], o["fairy"], o["bank_keep"]), (20, "thrill", "accept", 400))


class FightBorder(unittest.TestCase):
    def test_red_only_after_damage_in_this_fight(self):
        from unittest import mock
        from lotgd import repl
        r = repl.Repl.__new__(repl.Repl)
        r.farming, r.fight_hp, r.fight_hurt = True, None, False
        fight, other = object(), object()

        def run(page, hp, fighting):
            with mock.patch.object(repl, "farm_action", return_value=("fight" if fighting else "forest", None)), \
                 mock.patch.object(repl, "grave_action", return_value=("none", None)), \
                 mock.patch.object(repl, "status_of", return_value={"hp": hp, "max_hp": 100}):
                return r.border_colour(page)

        self.assertEqual(run(fight, 90, True), "green")   # started 10 under max: still flawless
        self.assertEqual(run(fight, 90, True), "green")   # redraw of the same page
        self.assertEqual(run(fight, 80, True), "red")     # took a hit
        self.assertEqual(run(fight, 85, True), "red")     # regen doesn't undo it
        self.assertEqual(run(other, 85, False), "green")  # fight over
        self.assertEqual(run(fight, 85, True), "green")   # next fight starts clean


class HotkeyLinks(unittest.TestCase):
    HTML = """<html><body><table><tr><td class="nav"><a class="nav" href="village.php?c=1-2"><span class="navhi">V</span> Return</a></td>
    <td><p>Shop</p>
    <div class="row"><a href="runmodule.php?module=shop&op=confirm&slot=1">[1]</a><span>Box of Dog</span><span>leaky</span><span>750 gold</span></div>
    <div class="row"><a href="runmodule.php?module=shop&op=confirm&slot=2">[2]</a><span>Pint of Ether</span><span>foul</span><span>900 gold</span></div>
    <p><a href="runmodule.php?module=shop&op=hat">[H] Upgrade Your Hat</a> and <a href="bio.php?char=4">Some Player</a></p>
    </td></tr></table></body></html>"""

    def test_bracket_links_are_menu_hotkeys_other_links_stay_numbered(self):
        from lotgd.parser import parse
        p = parse(self.HTML, "https://x.test/runmodule.php")
        by_key = {n.key: n for n in p.navs if n.key}
        self.assertEqual(by_key["1"].label, "Box of Dog – 750 gold")
        self.assertEqual(by_key["H"].label, "Upgrade Your Hat")
        self.assertFalse(by_key["1"].inline)
        player = next(n for n in p.navs if "bio.php" in n.href)
        self.assertTrue(player.inline and player.key == "")
        self.assertNotIn("[#", p.body.plain.split("Upgrade")[0].split("Shop")[-1])  # no [#n] tag on hotkey links
