"""Farm loops shared by the terminal client (:farm) and the MCP server (lotgd_farm*).

Two loops, both driven only by page content and menu hrefs:
  forest   Look for Something to Kill / Go Thrillseeking, Fight, heal, fairy, bank.
  graveyard  (dead characters) Look for Something to Torment, Fight, restore soul.
They never run from a fight on purpose, buy gear, chat, mail or attack players.
"""

import math
import re

MAX_REQUESTS_DEFAULT = 120


def _num(text):
    m = re.search(r"-?\d[\d,]*", text or "")
    return int(m[0].replace(",", "")) if m else None


def stat_dict(page):
    """The page's stats as {label: value}; the first of a repeated label wins."""
    out = {}
    for label, value in page.stats:
        out.setdefault(label, value)
    return out


def status_of(page):
    """Character status from a page's stats sidebar, as plain data (no request)."""
    st = stat_dict(page)
    hp = re.match(r"\s*(\d[\d,]*)\s*/\s*(\d[\d,]*)", st.get("Hitpoints", ""))
    xp = next((b for k, b in page.bars.items() if re.match(r"exp", k, re.I)), None)
    soul = re.match(r"\s*(\d[\d,]*)(?:\s*/\s*(\d[\d,]*))?", st.get("Soulpoints", ""))
    out = {"page": page.title, "name": st.get("Name"), "level": _num(st.get("Level")),
           "hp": int(hp[1].replace(",", "")) if hp else None,
           "max_hp": int(hp[2].replace(",", "")) if hp else None,
           "xp": _num(st.get("Experience")), "xp_pct_to_next": xp[0] if xp else None,
           "ready_for_master": bool(xp and xp[1] == "blue"),
           "turns": _num(st.get("Turns")), "pvp_fights": _num(st.get("PvP")),
           "gold": _num(st.get("Gold")), "bank": _num(st.get("Bankgold")), "gems": _num(st.get("Gems")),
           "favor": _num(st.get("Favor")), "spirits": st.get("Spirits"),
           "soul": int(soul[1].replace(",", "")) if soul else None,
           "max_soul": int(soul[2].replace(",", "")) if soul and soul[2] else None,
           "torments": _num(st.get("Torments")),
           "weapon": st.get("Weapon"), "armor": st.get("Armor"), "buffs": st.get("Buffs")}
    if page.mail:
        out["mail_new"] = page.mail[0]
    return {k: v for k, v in out.items() if v is not None}


def heal_cost(level, missing_hp):
    """Gold for a full heal: stock LoTGD charges log(level) * (missing HP + 10)."""
    return max(0, round(math.log(max(level, 1)) * (max(missing_hp, 0) + 10)))


def heal_reserve(level, max_hp, missing_frac=0.75):
    """Gold to keep on hand so one full heal is always affordable, even from
    `missing_frac` of max HP gone (a fight can end that low; fights stop under 25% HP)."""
    if not level or not max_hp:
        return None
    return heal_cost(level, math.ceil(max_hp * missing_frac))


def nav_by(page, pattern, label=False):
    """First menu entry whose href (or label) matches the regex, or None."""
    return next((n for n in page.navs if re.search(pattern, n.label if label else n.href, re.I)), None)


def _label(nav):
    return re.sub(r"^\(.\)\s*", "", nav.label).strip()


def lowest_skill(page):
    """The cheapest special ability offered in a fight (href op=fight&skill=XX&l=N), or None."""
    best = None
    for n in page.navs:
        m = re.search(r"op=fight&skill=\w+&l=(\d+)", n.href)
        if m and (best is None or int(m[1]) < best[0]):
            best = (int(m[1]), n)
    return best[1] if best else None


def bank_trip(c, keep, req):
    """Deposit gold above `keep` from a forest page and come back to the forest menu.

    Returns (amount deposited, error or None). Only visits village, bank and forest."""
    page = c.page
    gold = status_of(page).get("gold") or 0
    n = gold - max(keep, 0)
    if n <= 0:
        return 0, None
    back = nav_by(page, r"^village\.php")
    if not back:
        return 0, "no village link to bank from"
    page = req(c.get, back.href)
    go = nav_by(page, r"^bank\.php(\?c=|$)")
    if not go:
        return 0, "no bank link in the village"
    page = req(c.get, go.href)
    step = nav_by(page, r"bank\.php\?op=deposit")
    if not step:
        return 0, "bank has no deposit option"
    page = req(c.get, step.href)
    form = next((f for f in page.forms if "bank.php" in (f.action or "")), None)
    field = next((x for x in (form.fields if form else []) if x.kind == "text"), None)
    if not field:
        return 0, "bank deposit form not found"
    page = req(c.submit, form, {field.name: str(n)}, form.buttons[0])
    back = nav_by(page, r"^village\.php")
    if not back:
        return n, "deposited but no way back to the village"
    page = req(c.get, back.href)
    forest = nav_by(page, r"^forest\.php")
    if not forest:
        return n, "deposited but no forest link in the village"
    req(c.get, forest.href)
    return n, None


def farm_action(page, fairy="decline"):
    """What the forest-farm loop should do on this page, as (kind, nav).

    kinds: "fairy" (decline/accept the gem fairy), "fight" (press Fight),
    "forest" (nav is a (look, thrill) pair of navs), "unknown" (stop and tell the user).
    Only these forest actions are ever chosen: no PvP, chat, mail or shopping.
    """
    labels = {_label(n).lower(): n for n in page.navs}
    gem = labels.get("give her a gem" if fairy == "accept" else "don't give her a gem")
    if gem:
        return "fairy", gem
    if "fight" in labels and "run" in labels:
        return "fight", labels["fight"]
    look = next((n for k, n in labels.items() if k.startswith("look for something to kill")), None)
    thrill = next((n for k, n in labels.items() if "thrillseeking" in k), None)
    if look and thrill:
        return "forest", (look, thrill)
    return "unknown", None


def grave_action(page):
    """What the graveyard loop should do on this page, as (kind, nav).

    kinds: "fight" (in a torment fight: press Torment, never Flee, which costs favor),
    "grave" (the graveyard menu: nav is the Look-for-something-to-torment link),
    "back" (a result page: nav returns to the graveyard menu), "unknown". Matched on hrefs (graveyard.php?op=...), which don't change with the skin."""
    fight = nav_by(page, r"graveyard\.php\?op=fight\b")
    if fight and nav_by(page, r"graveyard\.php\?op=run\b"):
        return "fight", fight
    search = nav_by(page, r"graveyard\.php\?op=search\b")
    if search:
        return "grave", search
    if nav_by(page, r"graveyard\.php\?op=enter\b") and nav_by(page, r"^list\.php|shades\.php"):
        return "empty", None  # the graveyard menu with no torment link: none left today
    back = nav_by(page, r"^graveyard\.php(\?c=[\d-]+)?$")
    if back:
        return "back", back  # a fight-result page: its way back to the graveyard menu
    return "unknown", None


class Farm:
    """One farm run. `req(fn, *args)` runs a request (the MCP server passes its rate limiter);
    `check()` returns a stop reason (daily cap...) or None; `progress(farm)` is called after
    each request; `cancelled()` returns True to stop between requests."""

    def __init__(self, c, req=None, check=None, max_requests=MAX_REQUESTS_DEFAULT,
                 progress=None, cancelled=None):
        self.c = c
        self._req = req or (lambda fn, *a: fn(*a))
        self.check = check or (lambda: None)
        self.max_requests = max_requests
        self.progress = progress
        self.cancelled = cancelled or (lambda: False)
        self.start = status_of(c.page)
        self.requests = self.won = self.fairies = self.accepted = 0
        self.heals = self.thrills = self.banked = self.skills = self.restores = 0
        self.stop = "finished"
        self.kind = "forest"
        self.doing = ""  # label of the menu entry being followed, for live display
        self.reserve = None  # gold the forest loop kept back for heals

    # ---- plumbing ---------------------------------------------------------
    def rq(self, fn, *args):
        self.requests += 1
        if fn == getattr(self.c, "get", None) and args:
            nav = next((n for n in (self.c.page.navs if self.c.page else []) if n.href == args[0]), None)
            self.doing = re.sub(r"^\(.\)\s*", "", nav.label).strip() if nav else ""
        page = self._req(fn, *args)
        if self.progress:
            self.progress(self)
        return page

    def get(self, href):
        return self.rq(self.c.get, href)

    def _halt(self, page):
        """A reason to stop before the next action, or None."""
        if self.cancelled():
            return "stopped by you"
        if self.requests >= self.max_requests:
            return "request budget for this call used up"
        reason = self.check()
        if reason:
            return reason
        if not self.c.logged_in or self.c.is_logged_out(page):
            return "logged out"
        return None

    # ---- forest -----------------------------------------------------------
    def forest(self, kills=20, mode="look", fairy="decline", heal_below_pct=60, keep_gems=1,
               bank_over=None, bank_keep=None, skill_below_pct=0):
        self.kind = "forest"
        kills = max(1, min(int(kills), 500))
        mode = mode if mode in ("look", "thrill", "mix") else "look"
        heal_below_pct = min(max(int(heal_below_pct), 10), 95)
        step = 0
        c = self.c

        def limits(st):
            """(bank_over, bank_keep): None means auto, sized so a full heal stays affordable."""
            keep = bank_keep
            if keep is None:
                keep = heal_reserve(st.get("level"), st.get("max_hp"))
                keep = 150 if keep is None else keep
            over = bank_over if bank_over is not None else max(100, 2 * keep)
            return over, keep

        while self.won < kills:
            page = c.page
            st = status_of(page)
            over, keep = limits(st)
            halt = self._halt(page)
            if halt:
                self.stop = halt
                break
            if re.search(r"you have been slain|you are dead", page.body.plain, re.I):
                self.stop = "died"
                break
            hp, mx = st.get("hp"), st.get("max_hp")
            use = fairy
            if fairy == "auto":
                use = "accept" if (st.get("gems") or 0) > keep_gems else "decline"
            kind, nav = farm_action(page, use)
            if kind == "fairy":
                self.fairies += 1
                self.accepted += use == "accept"
                self.get(nav.href)
            elif kind == "fight":
                if hp is not None and mx and hp * 100 < 25 * mx:
                    self.stop = f"HP low mid-fight ({hp}/{mx}); take over"
                    break
                skill = None
                if skill_below_pct and hp is not None and mx and hp * 100 < skill_below_pct * mx:
                    skill = lowest_skill(page)
                    self.skills += skill is not None
                after = self.get((skill or nav).href)
                if re.search(r"you have slain", after.body.plain, re.I):
                    self.won += 1
            elif kind == "forest":
                if st.get("turns") == 0:
                    self.stop = "out of turns"
                    break
                if over > 0 and (st.get("gold") or 0) > max(over, keep):
                    n, err = bank_trip(c, keep, self.rq)
                    self.banked += n
                    if err:
                        self.stop = f"bank trip failed: {err}"
                        break
                    if n:
                        continue
                if hp is not None and mx and hp * 100 < heal_below_pct * mx:
                    go = nav_by(page, r"^healer\.php(\?c=|$)")
                    if not go:
                        self.stop = "hurt but no healer link on this page"
                        break
                    hpage = self.get(go.href)
                    buy = nav_by(hpage, r"healer\.php\?op=buy&pct=100\b")
                    if not buy:
                        self.stop = "no full-heal option"
                        break
                    cost = _num(re.sub(r"^.*?-", "", buy.label)) if "gold" in buy.label else None
                    if cost and st.get("gold") is not None and cost > st["gold"]:
                        self.stop = f"full heal costs {cost}, have {st['gold']}"
                        break
                    after = self.get(buy.href)
                    hp_after = status_of(after).get("hp")
                    if hp_after is None or (hp is not None and hp_after <= hp):
                        # The full-heal button shows no price, so a poor character only finds
                        # out here. Go back to the forest and stop instead of looping.
                        out = nav_by(after, r"^forest\.php")
                        if out:
                            self.get(out.href)
                        self.stop = (f"heal failed at HP {hp}/{mx} with {st.get('gold')} gold "
                                     f"(full heal costs more; raise bank_keep or lower bank_over)")
                        break
                    self.heals += 1
                    continue
                step += 1
                use_thrill = mode == "thrill" or (mode == "mix" and step % 3 == 0)
                self.thrills += use_thrill
                self.get((nav[1] if use_thrill else nav[0]).href)
            else:
                self.stop = f"unrecognised page {page.title!r}; take over"
                break
        over, keep = limits(status_of(c.page))
        self.reserve = keep
        if over > 0 and self.stop in ("finished", "request budget for this call used up", "out of turns") \
                and farm_action(c.page)[0] == "forest" and (status_of(c.page).get("gold") or 0) > keep:
            n, err = bank_trip(c, 0, self.rq)
            self.banked += n
            if err:
                self.stop += f"; final bank failed: {err}"
        return self

    # ---- graveyard --------------------------------------------------------
    def graveyard(self, torments=20, restore_below_pct=35, restore=True):
        """Torment souls while dead. A torment started at low soul is lost and can zero the
        day's torment pool, so soul is restored (costs favor) before opening one when it is
        under restore_below_pct of the highest soul seen. Never runs: fleeing costs favor."""
        self.kind = "graveyard"
        torments = max(1, min(int(torments), 200))
        c = self.c
        st0 = status_of(c.page)
        # max soul isn't shown; stock LoTGD grants level*5+50, and the highest soul seen can only raise it
        top = st0.get("max_soul") or (st0["level"] * 5 + 50 if st0.get("level") else 0) or st0.get("soul") or 0
        while self.won < torments:
            page = c.page
            st = status_of(page)
            halt = self._halt(page)
            if halt:
                self.stop = halt
                break
            soul = st.get("soul")
            top = max(top, st.get("max_soul") or 0, soul or 0)
            kind, nav = grave_action(page)
            if kind == "fight":
                after = self.get(nav.href)
                # the fight is over when the Torment/Flee pair is gone; "You have tormented X!" is a win
                if grave_action(after)[0] != "fight" and re.search(r"you have tormented", after.body.plain, re.I):
                    self.won += 1
            elif kind == "empty":
                self.stop = "no torments left today"
                break
            elif kind == "back":
                self.get(nav.href)
            elif kind == "grave":
                if st.get("torments") == 0:
                    self.stop = "no torments left today"
                    break
                if restore_below_pct and soul is not None and top and soul * 100 < restore_below_pct * top:
                    rs = nav_by(page, r"graveyard\.php\?op=restore\b")
                    if not rs and restore:
                        # the restore link lives in the Mausoleum, one page in
                        enter = nav_by(page, r"graveyard\.php\?op=enter\b")
                        if enter:
                            rs = nav_by(self.get(enter.href), r"graveyard\.php\?op=restore\b")
                    if not restore or not rs:
                        self.stop = f"soul low ({soul}/{top}) and restoring is off or unavailable"
                        break
                    fav = st.get("favor")
                    self.get(rs.href)
                    self.restores += 1
                    if fav is not None and status_of(c.page).get("favor") == fav and \
                            (status_of(c.page).get("soul") or 0) <= soul:
                        self.stop = f"restore soul did nothing (favor {fav}); take over"
                        break
                    continue
                self.get(nav.href)
            else:
                self.stop = f"unrecognised page {page.title!r}; take over"
                break
        return self

    # ---- summary ----------------------------------------------------------
    def summary(self, daily=""):
        c = self.c
        end = status_of(c.page)
        s = self.start

        def d(k):
            return (end.get(k) or 0) - (s.get(k) or 0)
        if self.kind == "graveyard":
            return (f"graveyard farm: {self.stop}. torments won {self.won}, soul restores {self.restores}, "
                    f"requests {self.requests}{daily}.\n"
                    f"favor {s.get('favor')}->{end.get('favor')} ({d('favor'):+}), soul {s.get('soul')}->{end.get('soul')}, "
                    f"torments left {end.get('torments')}, page {end.get('page')!r}.")
        return (f"farm: {self.stop}. kills {self.won}, fairies {self.fairies} ({self.accepted} accepted), "
                f"heals {self.heals}, thrills {self.thrills}, skills {self.skills}, requests {self.requests}{daily}.\n"
                f"gold {s.get('gold')}->{end.get('gold')} ({d('gold'):+}), banked {self.banked}, gems {d('gems'):+}, kept {self.reserve} for heals, "
                f"xp {d('xp'):+} (now {end.get('xp')}), hp {end.get('hp')}/{end.get('max_hp')}, "
                f"turns {end.get('turns')}, page {end.get('page')!r}.")

    def line(self):
        """A one-line live progress string."""
        what = "torments" if self.kind == "graveyard" else "kills"
        extra = f" · {self.doing}" if self.doing else ""
        return f"{what} {self.won} · requests {self.requests}{extra}"


def bank_all(page):
    """On a bank deposit/withdraw form page: [(form_number, button, field_name, amount)], one
    per button that can move everything (gold on hand to deposit, the balance to withdraw)."""
    st = stat_dict(page)
    gold, banked = _num(st.get("Gold")), _num(st.get("Bankgold"))
    out = []
    for i, form in enumerate(page.forms, 1):
        if "bank.php" not in (form.action or ""):
            continue
        field = next((f for f in form.fields if f.kind == "text"), None)
        if not field:
            continue
        for b in form.buttons:
            label = b[2].lower()
            n = gold if "deposit" in label else banked if "withdraw" in label else None
            if n and n > 0:
                out.append((i, b, field.name, n))
    return out
