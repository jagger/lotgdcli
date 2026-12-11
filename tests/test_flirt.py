"""Flirt menu colors by charm (run: python -m unittest)."""
import unittest

from lotgd.flirt import BAD, BEST, FLAT, GOOD, charm_of, flirt_number, flirt_styles


def best(charm):
    return [n for n, (s, _) in flirt_styles(charm).items() if s == BEST and n != 7]


class Flirt(unittest.TestCase):
    def test_href(self):
        self.assertEqual(flirt_number("runmodule.php?module=lovers&op=flirt&flirt=3&c=1-2"), 3)
        self.assertIsNone(flirt_number("village.php"))

    def test_one_sweet_spot_per_charm(self):
        # option N is a sure +1 while N <= charm < cap, and those ranges tile 2..24
        for charm, want in [(2, 1), (3, 1), (4, 2), (6, 2), (7, 3), (10, 3), (11, 4), (13, 4),
                            (14, 5), (17, 5), (18, 6), (24, 6)]:
            self.assertEqual(best(charm), [want], charm)

    def test_low_charm_winks(self):
        self.assertEqual(best(0), [1])
        self.assertEqual(flirt_styles(1)[1][1], "50% +1")

    def test_risky_and_flat(self):
        st = flirt_styles(5)
        self.assertEqual(st[1][0], FLAT)   # wink: sure but past its cap
        self.assertEqual(st[4][0], BAD)    # lap: 1 in 7 and a miss costs charm
        self.assertEqual(st[3][0], GOOD)   # peck: free miss, 1 in 3
        self.assertEqual(st[6][0], BAD)

    def test_marry(self):
        self.assertEqual(flirt_styles(21)[7][0], BAD)
        self.assertEqual(flirt_styles(22)[7][0], BEST)

    def test_charm_of(self):
        self.assertEqual(charm_of([("Gold", "5"), ("Charm", "13")]), 13)
        self.assertIsNone(charm_of([("Gold", "5")]))


if __name__ == "__main__":
    unittest.main()
