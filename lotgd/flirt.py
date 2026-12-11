"""Color the Rusty Flagon's flirt menu (modules/lovers, only shown to unmarried characters)
by what each option does to your charm.

Server rule, per option N (wink 2, kiss hand 4, peck 7, lap 11, backside 14, upstairs 18):
success when eRand(charm, N) >= N, i.e. certain once charm >= N, else 1 in (N - charm + 1).
A success gains +1 charm only while charm is below the option's cap (4/7/11/14/18/25).
A miss costs a point for lap (charm 1-9), backside (1-12) and upstairs (any); marriage needs
charm 22 and a refusal costs all your turns for the day."""

import re

# flirt=N -> (N, cap, charm range where a miss costs 1 point as (lo, hi) inclusive or None)
OPTIONS = {
    1: (2, 4, None), 2: (4, 7, None), 3: (7, 11, None),
    4: (11, 14, (1, 9)), 5: (14, 18, (1, 12)), 6: (18, 25, (1, 10**6)),
}
MARRY = 22
BEST, GOOD, FLAT, BAD = "bold green3", "yellow", "grey58", "red"


def _outcome(n, charm):
    need, cap, miss = OPTIONS[n]
    p = 1.0 if charm >= need else 1 / (need - charm + 1)
    gain = 1 if charm < cap else 0
    loss = 1 if miss and miss[0] <= charm <= miss[1] else 0
    return p, p * gain - (1 - p) * loss


def flirt_number(href):
    m = re.search(r"module=lovers&op=flirt&flirt=(\d)", href or "")
    return int(m[1]) if m else None


def flirt_styles(charm):
    """{flirt number: (style, note)} for the current charm."""
    ev = {n: _outcome(n, charm) for n in OPTIONS}
    top = max(e for _, e in ev.values())
    out = {}
    for n, (p, e) in ev.items():
        note = f"{p:.0%}" + (" +1" if charm < OPTIONS[n][1] else "")
        if n == 6 and p == 1:
            note += " -2 turns"
        if e > 0 and e == top:
            style = BEST
        elif e > 0:
            style = GOOD
        elif e < 0:
            style = BAD
        else:
            style = FLAT
        out[n] = (style, note)
    out[7] = (BEST, "ready") if charm >= MARRY else (BAD, f"needs {MARRY}")
    return out


def charm_of(stats):
    for label, value in stats:
        if label.lower() == "charm":
            m = re.search(r"-?\d+", value or "")
            return int(m[0]) if m else None
    return None
