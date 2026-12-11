"""Interactive loop: show a page, read a key, follow a nav or fill a form."""

import getpass
import json
import os
import re
import sys
import termios
import time
import tempfile
import tty
from itertools import zip_longest
from urllib.parse import urlparse

import requests
from rich import box
from rich.console import Console, Group
from rich.markup import escape
from rich.padding import Padding
from rich.panel import Panel
from rich.rule import Rule
from rich.table import Table
from rich.text import Text

from .farm import Farm, status_of, bank_all, farm_action, grave_action
from .flirt import charm_of, flirt_number, flirt_styles
from .icons import nav_icon, skill_icon
from .sidebar import header, stat_lines, stat_summary
from .paths import CACHE_DIR, RAW_DIR

HELP = """\
  <key>      follow the nav with that hotkey (no Enter needed)
  #<n>       follow nav or in-text link number n (e.g. shop items)
  :f[<n>]    fill and submit form n (default 1)
  :all       on the bank deposit/withdraw page: move everything (:da deposit all, :wa withdraw all)
  :farm      pick options, then auto-fight in the forest or torment in the graveyard (Ctrl-C stops)
  :farm 30 thrill fairy=accept keep=400 over=600 heal=50 skill=40   (skip the questions)
  :mail      open your mail (Ye Olde Mail); :back returns to the game
  PgDn PgUp  scroll long page text (space, arrow keys too)
  :r         reload the current page
  :motd      show the message of the day
  :raw       save the current page's HTML under ~/.lotgdcli/cache/raw
  :login     log in again (e.g. after a timeout)
  :q         quit
  ?          this help"""

FARM_FILE = CACHE_DIR / "farm-options.json"
FARM_DEFAULTS = {
    "forest": {"n": 20, "mode": "look", "fairy": "auto", "keep_gems": 1, "heal_below_pct": 60,
               "bank_keep": None, "bank_over": None, "skill_below_pct": 0},
    "graveyard": {"n": 10, "restore_below_pct": 35},
}
MIN_INTERVAL = 1.5  # seconds between requests while farming
PANE_MIN_WIDTH = 100  # narrower terminals keep the stacked layout
NAV_WIDTH = 28  # menu pane
NAV_WIDTH_2COL = 22  # each menu column when a long menu flows into two
STAT_WIDTH = 30  # stats pane
MAIL_HINT = "✉ mail · #n follows a link · :back returns to the game"


class Repl:
    def __init__(self, client, user=None, password=None, login=None):
        self.c = client
        self.user = user
        self.password = password
        self.want_login = (user is not None or bool(password)) if login is None else login
        self.con = Console(highlight=False)
        self.prev = None  # the page before the current one, for "that key was on the last page" hints
        self.notes = []  # messages to print under the next page, since show() clears the screen
        self.game = None  # the game page to go back to while the mail popup is open
        self.shown = None  # the page on screen, and how far its text is scrolled
        self.scroll = 0
        self.page_rows = 0  # rows of page text the last frame showed
        self.more = ""  # scroll position hint for the command bar

    # ---- rendering -------------------------------------------------------
    def note(self, markup):
        """A message for the command bar. The screen is redrawn to show it, so it
        never prints below the prompt and scrolls the top of the screen away."""
        self.notes.append(markup)

    border = "green"
    farming = False

    fight_hp = None  # HP last seen in the current fight (None = not in a fight)
    fight_hurt = False

    def border_colour(self, page):
        """Green normally; red once you've taken damage in the current fight (a flawless
        victory earns an extra turn, so red means this fight won't give one). HP at the
        start of the fight doesn't count. Back to green when the fight ends."""
        in_fight = farm_action(page)[0] == "fight" or grave_action(page)[0] == "fight"
        if not (self.farming and in_fight):
            self.fight_hp, self.fight_hurt = None, False
            return "green"
        hp = status_of(page).get("hp")
        if hp is not None:
            if self.fight_hp is not None and hp < self.fight_hp:
                self.fight_hurt = True
            self.fight_hp = hp
        return "red" if self.fight_hurt else "green"

    def show(self, page, reserve=0):
        con = self.con
        if page is not self.shown:
            self.scroll = 0  # a new page starts at its top
            self.shown = page
        self.border = self.border_colour(page)
        con.clear()  # each page starts at the top, so the menu doesn't jump around (no-op when piped)
        if con.is_terminal and con.width >= PANE_MIN_WIDTH:
            self.show_panes(page, reserve)
            self.notes = []
            return
        con.rule(Text(page.title or "LoTGD", style="bold"), style=self.border)
        con.print(page.body)
        for row in page.qr:
            con.print(Text(row, no_wrap=True), overflow="crop")
        con.print()
        self.show_navs(page)
        stats = stat_summary(page, self.c.gear_level)
        if stats:
            con.rule(style=self.border)
            for line in stats:
                con.print(line)
        if self.game is not None:
            con.rule(style=self.border)
            con.print(Text(MAIL_HINT, style="dim cyan"))
        for note in self.notes:
            con.print(note)
        self.notes = []

    def bar_lines(self, page, width):
        """The command bar: form/mail hints and messages, with help on the right."""
        left = [Text(h.strip(), style="dim cyan") for h in (self.form_hint(page), self.farm_hint(page),
                MAIL_HINT if self.game is not None else "") if h.strip()]
        left += [n if isinstance(n, Text) else Text.from_markup(str(n)) for n in self.notes]
        right = Text("? help · :q quit", style="dim")
        if self.more:
            right = Text.assemble((self.more + " · ", "bright_cyan"), right)
        first = left[0] if left else Text()
        if first.cell_len + right.cell_len + 2 <= width:
            return [Text.assemble(first, " " * (width - first.cell_len - right.cell_len), right)] + left[1:]
        return left + [Text.assemble(" " * max(0, width - right.cell_len), right)]

    def show_panes(self, page, reserve=0):
        """Menu on the left, page text in the middle, stats on the right, and a
        command bar at the bottom. The frame is exactly one screen tall, so the
        prompt lands on the last row and nothing scrolls off the top: long page
        text scrolls inside its pane instead (PgUp/PgDn, space). `reserve` leaves
        that many more rows free below it for a form's prompts."""
        con = self.con
        width, height = con.width, con.height - reserve
        stats = stat_lines(page, self.c.gear_level, STAT_WIDTH)
        self.more = ""
        bar = self.bar_lines(page, width - 4)
        avail = max(3, height - 1 - 2 - 1 - len(bar))  # prompt, top/bottom border, rule
        navs, navw = self.nav_column(page, avail)
        # panel border 2, each column padded 1+1, a separator between columns
        ncols = 1 + bool(navs) + bool(stats)
        bodyw = (width - 2 - (navw + 2 if navs else 0) - (STAT_WIDTH + 2 if stats else 0)
                 - (ncols - 1) - 2)

        body = list(page.body.wrap(con, bodyw, overflow="fold"))
        if page.qr:  # TOTP enrollment: the QR scrolls with the page text
            body += [Text("")] + [Text(row, no_wrap=True) for row in page.qr]
        last = max(0, len(body) - avail)
        self.scroll = max(0, min(self.scroll, last))
        self.page_rows = avail
        shown = body[self.scroll:self.scroll + avail]
        if last:
            arrows = ("▲" if self.scroll else " ") + ("▼" if self.scroll < last else " ")
            self.more = f"{arrows} lines {self.scroll + 1}–{self.scroll + len(shown)} of {len(body)}, PgUp/PgDn"
            bar = self.bar_lines(page, width - 4)  # now with the scroll hint
        shown += [Text("")] * (avail - len(shown))

        grid = Table(box=box.SQUARE, show_header=False, show_edge=False, expand=True,
                     padding=(0, 1), border_style=self.border)
        cells = []
        if navs:  # popups (mail) have no menu: give the text the room
            grid.add_column(width=navw, no_wrap=True, overflow="ellipsis")
            cells.append(Text("\n").join(navs[:avail]))
        grid.add_column(width=bodyw, no_wrap=True, overflow="crop")
        cells.append(Text("\n").join(shown))
        if stats:  # logged out there are none: give the text the room
            grid.add_column(width=STAT_WIDTH, no_wrap=True, overflow="ellipsis")
            if len(stats) > avail:
                stats = stats[:avail - 1] + [Text("…", style="dim")]
            cells.append(Text("\n").join(stats))
        grid.add_row(*cells)
        title = Text(" " + (page.title or "LoTGD") + " ", style="bold bright_white")
        con.print(Panel(Group(grid, Rule(style=self.border), Padding(Group(*bar), (0, 1))),
                        title=title, title_align="left", border_style=self.border, padding=0,
                        box=box.ROUNDED, height=height - 1))

    def nav_column(self, page, avail):
        """The menu as lines for the left pane. A menu taller than the pane flows
        into two columns. Returns (lines, width)."""
        lines = self.nav_lines(page)
        if not lines:
            return [], 8
        colw = min(max(t.cell_len for t, _ in lines), NAV_WIDTH)
        if len(lines) <= avail:
            return [fit(t, colw) for t, _ in lines], colw
        colw = min(colw, NAV_WIDTH_2COL)
        left, *rest = self.flow(lines, 2)
        right = rest[0] if rest else []
        out = []
        for a, b in zip_longest(left, right, fillvalue=Text("")):
            a = fit(a, colw)
            out.append(Text.assemble(a, " " * (colw - a.cell_len + 2), fit(b, colw)))
        return out, colw * 2 + 2

    def nav_lines(self, page):
        """Menu entries as [(Text, is_header)], with section headers; in-text links are skipped."""
        lines = []
        section = None
        any_icon = any(nav_icon(n) for n in page.navs if not n.inline)
        charm = charm_of(page.stats) if any(flirt_number(n.href) for n in page.navs) else None
        flirt = flirt_styles(charm) if charm is not None else {}
        for i, nav in enumerate(page.navs, 1):
            if nav.inline:  # already numbered in the page text
                continue
            if nav.section != section:
                section = nav.section
                if section:
                    gi = skill_icon(nav.href) if re.search(r"\(\d+ points?\)", section) else None
                    lines.append((header(f"{gi} {section}" if gi else section, NAV_WIDTH), True))
            key = f"[{nav.key.upper()}]" if nav.key else f"[#{i}]"
            label = re.sub(rf"^\[{re.escape(nav.key)}\]\s*", "", nav.label) if nav.key else nav.label
            icon = nav_icon(nav)
            style, note = flirt.get(flirt_number(nav.href), (None, None))
            lines.append((Text.assemble((key.ljust(6), "bright_cyan"), f"{icon} " if icon else "   " if any_icon else "",
                                        (label, style or ""), (f"  {note}", "dim") if note else ""), False))
        return lines

    @staticmethod
    def farm_hint(page):
        if farm_action(page)[0] == "forest":
            return "  :farm  auto-fights in the forest (asks for options)"
        if grave_action(page)[0] == "grave":
            return "  :farm  auto-torments in the graveyard (asks for options)"
        all_ = bank_all(page)
        if all_:
            word = "deposit" if "deposit" in all_[0][1][2].lower() else "withdraw"
            return f"  :all  {word}s all {all_[0][3]} gold in one go (:da / :wa)"
        return ""

    def ask(self, label, default, choices=None, cast=str):
        """Prompt for one option; Enter keeps the default. Re-asks until valid."""
        shown = f" ({'/'.join(choices)})" if choices else ""
        while True:
            raw = self.con.input(f"  {label}{shown} [{default}]: ").strip().lower()
            if not raw:
                return default
            if choices and raw not in choices:
                continue
            try:
                return cast(raw)
            except ValueError:
                pass

    @staticmethod
    def load_farm_options(kind):
        """The last options used for this kind of farm, over the built-in defaults."""
        opts = dict(FARM_DEFAULTS[kind])
        try:
            saved = json.loads(FARM_FILE.read_text(encoding="utf-8")).get(kind, {})
            opts.update({k: v for k, v in saved.items() if k in opts})
        except (OSError, ValueError, AttributeError):
            pass
        return opts

    @staticmethod
    def save_farm_options(kind, opts):
        try:
            try:
                data = json.loads(FARM_FILE.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                data = {}
            data[kind] = {k: v for k, v in opts.items() if k in FARM_DEFAULTS[kind]}
            FARM_FILE.parent.mkdir(parents=True, exist_ok=True)
            FARM_FILE.write_text(json.dumps(data, indent=1), encoding="utf-8")
        except OSError:
            pass  # remembering options is a convenience; never block a farm on it

    def farm_options(self, kind, d=None):
        """Ask for the farm options, like the Android app's dialog; the defaults are what you
        used last time. Returns a dict (Ctrl-C cancels)."""
        con = self.con
        d = d or self.load_farm_options(kind)
        con.print("[bold]Farm options[/] (Enter keeps the value in brackets, which is what you used last; Ctrl-C cancels)")
        auto = lambda v: "auto" if v is None else v
        num_or_auto = lambda t: t if t == "auto" else int(t)
        if kind == "graveyard":
            n = self.ask("Torments to win", d["n"], cast=int)
            pct = self.ask("Restore soul below % of max (0 = never restore, costs favor)", d["restore_below_pct"], cast=int)
            return {"n": n, "restore_below_pct": pct}
        n = self.ask("Kills to win", d["n"], cast=int)
        mode = self.ask("Search: look, thrill (Thrillseeking), or mix", d["mode"], ("look", "thrill", "mix"))
        fairy = self.ask("Gem fairy: accept gems, decline, or auto (accept while gems > keep)", d["fairy"],
                         ("accept", "decline", "auto"))
        kg = self.ask("  keep this many gems when auto", d["keep_gems"], cast=int) if fairy == "auto" else d["keep_gems"]
        heal = self.ask("Heal when HP is below %", d["heal_below_pct"], cast=int)
        con.print("  [dim]Healing costs log(level) x (missing HP + 10); 'auto' keeps enough gold for one full heal.[/]")
        keep = self.ask("Gold to keep on hand for heals (a number, or auto)", auto(d["bank_keep"]), cast=num_or_auto)
        over = self.ask("Bank gold once you hold more than (a number, auto, or 0 = never bank)", auto(d["bank_over"]),
                        cast=num_or_auto)
        skill = self.ask("Use your cheapest special ability in fights below HP % (0 = never)", d["skill_below_pct"], cast=int)
        return {"n": n, "mode": mode, "fairy": fairy, "keep_gems": kg, "heal_below_pct": heal,
                "bank_keep": None if keep == "auto" else keep, "bank_over": None if over == "auto" else over,
                "skill_below_pct": skill}

    def farm(self, args):
        """:farm: ask for the options, then run the loop. :farm <options> runs at once, e.g.
        :farm 30 thrill fairy=accept keep=400 over=600 heal=50 skill=40 (graveyard: :farm 8 restore=0)."""
        page = self.c.page
        kind = "forest" if farm_action(page)[0] in ("forest", "fight", "fairy") else (
            "graveyard" if grave_action(page)[0] in ("grave", "fight") else None)
        if not kind:
            self.note("[yellow]:farm works from the forest menu or the graveyard menu.[/]")
            return None
        opts = {}
        if args:
            opts = self.load_farm_options(kind)  # what you used last, with the options you typed on top
            keys = {"keep": "bank_keep", "over": "bank_over", "heal": "heal_below_pct", "skill": "skill_below_pct",
                    "gems": "keep_gems", "restore": "restore_below_pct"}
            for a in args:
                k, _, v = a.partition("=")
                if a.isdigit():
                    opts["n"] = int(a)
                elif a in ("look", "thrill", "mix"):
                    opts["mode"] = a
                elif k == "fairy" and v in ("auto", "accept", "decline"):
                    opts["fairy"] = v
                elif k in keys and (v.isdigit() or (v == "auto" and k in ("keep", "over"))):
                    opts[keys[k]] = None if v == "auto" else int(v)
                else:
                    self.note(f"[yellow]:farm: don't understand {escape(a)!r}.[/]")
                    return None
        else:
            try:
                opts = self.farm_options(kind)
            except (EOFError, KeyboardInterrupt):
                self.note("[yellow]Farm cancelled.[/]")
                return None
        self.save_farm_options(kind, opts)
        n = opts.pop("n")
        last = [0.0]

        def req(fn, *a):
            wait = last[0] + MIN_INTERVAL - time.monotonic()
            if wait > 0:
                time.sleep(wait)
            try:
                return fn(*a)
            finally:
                last[0] = time.monotonic()

        def progress(f):
            # redraw the normal game screen after every request, with the farm status in the command bar
            self.note(f"[bold green]FARMING[/] {escape(f.line())} · Ctrl-C stops")
            self.show(self.c.page)

        self.farming = True
        f = Farm(self.c, req=req, max_requests=max(60, n * 25), progress=progress)
        try:
            if kind == "forest":
                f.forest(kills=n, **opts)
            else:
                f.graveyard(torments=n, **opts)
        except KeyboardInterrupt:
            f.stop = "stopped by you"
        except requests.RequestException as e:
            f.stop = f"network error: {e}"
        self.farming = False
        self.note(escape(f.summary()))
        return self.c.page

    @staticmethod
    def form_hint(page):
        if not page.forms:
            return ""
        typable = next((i for i, f in enumerate(page.forms, 1)
                        if any(fl.kind in ("text", "textarea") for fl in f.fields)), None)
        hint = f"  form {typable}: just start typing to fill it in" if typable else "  "
        others = [str(i) for i in range(1, len(page.forms) + 1) if i != typable]
        if others:
            hint += ("  ·  " if typable else "") + "buttons: " + ", ".join(f":f{i}" for i in others)
        return hint

    def show_navs(self, page):
        lines = self.nav_lines(page)
        if lines:
            gap = 3
            colw = min(max(t.cell_len for t, _ in lines), 36)
            ncols = max(1, (self.con.width + gap) // (colw + gap))
            columns = self.flow(lines, ncols)
            grid = Table.grid(padding=(0, gap))
            for _ in columns:
                grid.add_column(width=colw, no_wrap=True, overflow="ellipsis")
            for row in zip_longest(*columns, fillvalue=Text("")):
                grid.add_row(*row)
            self.con.print(grid)
        if page.forms:
            self.con.print(Text(self.form_hint(page), style="dim cyan"))

    @staticmethod
    def flow(lines, ncols):
        """Split lines column-major into at most ncols columns of roughly
        equal height, never leaving a section header at a column's bottom."""
        height = -(-len(lines) // ncols)
        while True:
            cols, cur = [], []
            for text, is_header in lines:
                # start a new column when full, or when a header would be orphaned
                if cur and (len(cur) >= height or (is_header and len(cur) >= height - 1)):
                    cols.append(cur)
                    cur = []
                cur.append(text)
            cols.append(cur)
            if len(cols) <= ncols:
                return cols
            height += 1

    # ---- actions ---------------------------------------------------------
    def follow(self, cmd):
        page = self.c.page
        if cmd.startswith("#") and cmd[1:].isdigit():
            n = int(cmd[1:])
            if 1 <= n <= len(page.navs):
                return self.c.get(page.navs[n - 1].href)
            self.note(f"[yellow]No #{n} on this page.[/]")
            return None
        if len(cmd) == 1:
            for nav in page.navs:
                if nav.key and nav.key.lower() == cmd.lower():
                    return self.c.get(nav.href)
        # fall back to a unique label prefix match (menu navs only: a stray key
        # shouldn't buy the shop item whose name happens to start with it)
        hits = [n for n in page.navs if not n.inline and n.label.lower().startswith(cmd.lower())]
        if len(hits) == 1:
            return self.c.get(hits[0].href)
        typable = next((i for i, f in enumerate(page.forms, 1)
                        if any(fl.kind in ("text", "textarea") for fl in f.fields)), None)
        if len(cmd) == 1 and cmd.isprintable() and not cmd.isspace() and typable:
            # not a hotkey: treat it as the start of typing into the page's text box
            return self.fill(typable, first=cmd)
        self.unknown_key(cmd)
        return None

    def unknown_key(self, cmd):
        was = None
        if self.prev and len(cmd) == 1:
            was = next((n for n in self.prev.navs if n.key and n.key.lower() == cmd.lower()), None)
        if was:
            self.note(f"[yellow]No \\[{cmd.upper()}] here any more: \\[{cmd.upper()}] {escape(was.label)} was on "
                      f"the previous page (e.g. the fight is over).[/]")
        else:
            self.note(f"[yellow]No \\[{escape(cmd.upper() if len(cmd) == 1 else cmd)}] on this page. ? for help.[/]")

    def fill(self, n, first=None):
        forms = self.c.page.forms
        if not 1 <= n <= len(forms):
            self.note(f"[yellow]No form {n} on this page.[/]")
            return None
        form = forms[n - 1]
        try:
            return self._fill(form, first)
        except (KeyboardInterrupt, EOFError):
            self.con.print()
            self.note("[yellow]Cancelled, nothing was sent.[/]")
            return None

    def _fill(self, form, first):
        values = {}
        if self.con.is_terminal and self.shown is not None:
            # redraw the page shorter so the prompts fit under it without
            # scrolling the top of the frame off the screen
            self.show(self.shown, reserve=prompt_rows(form))
        if not any(f.kind != "hidden" for f in form.fields):
            # a bare button (e.g. "give alms"): pressing it can cost gold, so ask
            label = form.buttons[0][2]
            if self.con.input(f"[bold green]Press \\[{escape(label)}]?[/] \\[y/N] ").strip().lower() != "y":
                self.note("[yellow]Cancelled, nothing was sent.[/]")
                return None
        for f in form.fields:
            if f.kind == "hidden":
                values[f.name] = f.value
                continue
            prompt = (f.label or f.name).rstrip(" :")
            if f.kind in ("select", "radio"):
                for i, (val, lab) in enumerate(f.options, 1):
                    mark = "*" if val == f.value else " "
                    self.con.print(f"   {mark}{i}. {lab}")
                ans = self.con.input(f"[bold green]{escape(prompt)}[/] [dim](number, enter keeps *)[/] ").strip()
                values[f.name] = f.options[int(ans) - 1][0] if ans.isdigit() and 0 < int(ans) <= len(f.options) else f.value
            elif f.kind == "checkbox":
                ans = self.con.input(f"[bold green]{escape(prompt)}[/] [dim](y/n, enter keeps {'y' if f.value else 'n'})[/] ").strip().lower()
                on = (ans == "y") if ans else bool(f.value)
                if on:
                    v = f.options[0][0]
                    if f.name.endswith("[]"):  # one box per row, all named msg[] (mail inbox)
                        values.setdefault(f.name, []).append(v)
                    else:
                        values[f.name] = v
            elif f.kind == "textarea":
                # one line of input; `n is LoTGD's line break. A prefilled textarea
                # (a reply's quoted original) keeps its text under what you type.
                quoted = f.value.strip()
                hint = " (`n = new line" + (", the quoted message stays below)" if quoted else ")")
                self.con.print(Text(hint, style="dim"))
                ans = prefilled_input(field_prompt(prompt), first or "")
                first = None
                values[f.name] = ans.replace("`n", "\n") + f.value if ans else f.value
            elif f.kind == "password":
                values[f.name] = getpass.getpass(field_prompt(prompt).replace("\001", "").replace("\002", ""))
            else:
                ans = prefilled_input(field_prompt(prompt, f.value), first or "")
                first = None
                values[f.name] = ans if ans else f.value
        button = form.buttons[0]
        if len(form.buttons) > 1:
            for i, (_, _, lab) in enumerate(form.buttons, 1):
                self.con.print(f"   {i}. {escape(lab)}")
            ans = self.con.input(f"[bold green]Press which button?[/] [dim](enter = {escape(button[2])})[/] ").strip()
            if ans.isdigit() and 0 < int(ans) <= len(form.buttons):
                button = form.buttons[int(ans) - 1]
        return self.c.submit(form, values, button)

    def bank_all_cmd(self, cmd, page):
        """:all / :da / :wa: deposit all gold on hand or withdraw the whole balance from a bank form page."""
        want = {":da": "deposit", ":deposit": "deposit", ":wa": "withdraw", ":withdraw": "withdraw"}.get(cmd)
        for i, button, field, n in bank_all(page):
            if want is None or want in button[2].lower():
                values = {f.name: f.value for f in page.forms[i - 1].fields if f.kind == "hidden"}
                values[field] = str(n)
                return self.c.submit(page.forms[i - 1], values, button)
        self.note("[yellow]Nothing to move here: open the bank's deposit or withdraw page first "
                  "(and have gold on hand or in the bank).[/]")
        return None

    def login(self):
        if not self.user:
            self.user = self.con.input("Character name: ").strip()
        if not self.password:
            self.password = getpass.getpass("Password: ")
        start = time.monotonic()
        with self.con.status("Logging in...") as status:
            page = self.c.login(self.user, self.password,
                                progress=lambda msg: status.update(escape(msg)))
        took = time.monotonic() - start
        if not self.c.logged_in:
            self.password = None
            self.notes.append(f"[bold red]Login failed[/] [dim]({took:.1f}s). Check the name and password.[/]")
        else:
            self.notes.append(f"[dim]Logged in as {escape(self.user)} ({took:.1f}s).[/]")
        return page

    # ---- input -----------------------------------------------------------
    def read_command(self):
        """One keypress picks a nav; ':', '#' or '?' starts a typed command."""
        if not sys.stdin.isatty():
            return self.con.input("[bold green]> [/]").strip()
        termios.tcflush(sys.stdin.fileno(), termios.TCIFLUSH)
        self.con.print("[bold green]> [/]", end="")
        key = getch()
        if key in ("\x03", "\x04"):  # ctrl-c / ctrl-d
            raise KeyboardInterrupt
        if key.startswith("\x1b"):  # PgUp/PgDn/arrows arrive as escape sequences
            return SCROLL_KEYS.get(key[1:], "")
        if key == " " and self.more:
            return ":down"
        if key in (":", "#"):
            return (key + self.con.input(key)).strip()
        if key in ("\r", "\n", " "):
            self.con.print()
            return ""
        self.con.print(key)
        return key

    # ---- main loop -------------------------------------------------------
    def run(self):
        try:
            page = self.login() if self.want_login else self.c.home()
        except (EOFError, KeyboardInterrupt):
            self.con.print()
            return 1
        except requests.RequestException as e:
            self.con.print(f"[bold red]Couldn't connect to {escape(self.c.base)}:[/] {escape(str(e))}")
            return 1
        while True:
            if self.c.logged_in and self.c.is_logged_out(page):
                self.c.logged_in = False
                self.note("[yellow]You've been logged out (session expired?). Type :login to log back in.[/]")
            self.show(page)
            try:
                cmd = self.read_command()
            except (EOFError, KeyboardInterrupt):
                self.con.print()
                return
            if not cmd:
                continue
            new = None
            if cmd.startswith(":"):
                cmd = cmd.lower()  # :RAW, :Quit... (a command's own arguments are digits/words, all lowercase)
            try:
                if cmd in (":q", ":quit"):
                    return
                elif cmd in SCROLL_KEYS.values():
                    rows = max(1, self.page_rows - 2) if cmd in (":down", ":up") else 1
                    self.scroll += rows if cmd.endswith("down") else -rows
                    continue
                elif cmd == "?":
                    self.con.print(HELP)
                elif cmd == ":r":
                    new = self.c.get(page.url)
                elif cmd == ":motd":
                    motd = self.c.s.get(self.c.base + "motd.php", timeout=30)
                    from .parser import parse
                    self.con.print(parse(motd.text).body)
                elif cmd == ":raw":
                    RAW_DIR.mkdir(parents=True, exist_ok=True)
                    fd, path = tempfile.mkstemp(prefix="lotgd-", suffix=".html", dir=RAW_DIR)
                    with os.fdopen(fd, "w", encoding="utf-8") as fh:
                        fh.write(page.html)
                    self.note(f"Saved {escape(path)}")
                elif cmd == ":login":
                    self.game = None
                    new = self.login()
                elif cmd in (":mail", ":m") and self.game is None:
                    if not self.c.logged_in:
                        self.note("[yellow]Log in first (:login) to read your mail.[/]")
                    else:
                        new = self.c.mail()
                        self.game = page
                elif cmd in (":back", ":b", ":mail", ":m") and self.game is not None:
                    # back to the game page as it was: no request, and its links still work
                    new, self.game = self.game, None
                    self.c.page = new
                elif cmd in (":all", ":da", ":wa", ":deposit", ":withdraw"):
                    new = self.bank_all_cmd(cmd, page)
                elif cmd == ":farm" or cmd.startswith(":farm "):
                    new = self.farm(cmd.split()[1:])
                elif cmd == ":f" or (cmd.startswith(":f") and cmd[2:].strip().isdigit()):
                    new = self.fill(int(cmd[2:]) if cmd[2:].strip() else 1)  # ":f2" or ":f 2"
                else:
                    new = self.follow(cmd)
            except Exception as e:  # network hiccups shouldn't kill the session
                self.note(f"[red]Error: {escape(str(e))}[/]")
            if new is not None:
                if self.game is not None and self.c.is_logged_out(new):
                    self.game = None  # mail redirected to the login page: the session timed out
                if urlparse(new.url).path.endswith("badnav.php") and cmd != ":login":
                    self.con.print("[bold yellow]The server didn't accept that action (it re-showed an earlier "
                                   "page). Nothing new happened: no gold spent, no turn used.[/]")
                    self.con.input("[dim](enter to continue)[/]")
                self.prev, page = page, new
            elif cmd in ("?", ":motd"):
                self.con.input("[dim](enter to continue)[/]")
            # anything else that changed nothing (unknown key, error, cancelled) left a
            # note: the redraw shows it in the command bar, in place


SCROLL_KEYS = {"[6~": ":down", "[5~": ":up", "[B": ":line-down", "[A": ":line-up",
               "OB": ":line-down", "OA": ":line-up"}


def getch():
    """One keypress in raw mode: a character, or a whole escape sequence such as
    "\\x1b[6~" (PgDn). Reads the fd directly so no bytes hide in Python's buffer."""
    import select
    fd = sys.stdin.fileno()
    old = termios.tcgetattr(fd)
    try:
        tty.setraw(fd)
        b = os.read(fd, 1)
        if b == b"\x1b":
            while len(b) < 8 and select.select([fd], [], [], 0.05)[0]:
                b += os.read(fd, 1)
                if b[-1:].isalpha() or b.endswith(b"~"):
                    break
        elif b and b[0] >= 0xC0:  # rest of a UTF-8 character
            need = 1 if b[0] < 0xE0 else 2 if b[0] < 0xF0 else 3
            b += os.read(fd, need)
        return b.decode(errors="replace")
    finally:
        termios.tcsetattr(fd, termios.TCSADRAIN, old)


def field_prompt(label, default=""):
    """A readline-safe input() prompt styled like the "> " command prompt.
    \001/\002 tell readline the colour codes take no width, so editing keeps its place."""
    if len(default) > 30:
        default = default[:29] + "…"
    hint = f" \001\x1b[2m\002[{default}]\001\x1b[0m\002" if default else ""
    return f"\001\x1b[1;32m\002{label}\001\x1b[0m\002{hint} > "


def prefilled_input(prompt, text=""):
    """input() with `text` already typed in (and editable), via readline."""
    try:
        import readline
    except ImportError:
        prompt = prompt.replace("\001", "").replace("\002", "")
        return text + input(prompt + text)
    if not text:
        return input(prompt)
    readline.set_startup_hook(lambda: readline.insert_text(text))
    try:
        return input(prompt)
    finally:
        readline.set_startup_hook()


def prompt_rows(form):
    """Screen rows _fill's prompts take for this form, beyond the usual prompt row."""
    rows = 0
    for f in form.fields:
        if f.kind == "hidden":
            continue
        rows += 1 + (len(f.options) if f.kind in ("select", "radio") else 0) + (f.kind == "textarea")
    if not any(f.kind != "hidden" for f in form.fields):
        rows += 1  # "Press [Give alms]? [y/N]"
    if len(form.buttons) > 1:
        rows += len(form.buttons) + 1
    return max(0, rows - 1)


def fit(t, w):
    """t cut to w cells with an ellipsis, if it's wider."""
    if t.cell_len <= w:
        return t
    t = t.copy()
    t.truncate(w, overflow="ellipsis")
    return t
