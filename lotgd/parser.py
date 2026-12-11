"""Turn a LoTGD page (jade skin) into a Page: body text, navs, forms, stats."""

import re
from dataclasses import dataclass, field
from urllib.parse import urlparse

from bs4 import BeautifulSoup, Comment, NavigableString, Tag
from rich.style import Style
from rich.text import Text

from .colors import style_for
from .qr import find_otpauth, qr_lines

BLOCK_TAGS = {"p", "div", "table", "tr", "center", "h1", "h2", "h3", "h4", "ul", "ol", "li", "hr", "blockquote"}
SKIP_TAGS = {"script", "style", "noscript", "head", "title", "select", "textarea", "option"}
BUTTON_TYPES = {"submit", "image", "button", "reset"}


@dataclass
class Nav:
    section: str
    key: str  # hotkey letter, may be ""
    label: str
    href: str
    inline: bool = False  # a link in the page text (shop items etc.), numbered there


@dataclass
class Field:
    name: str
    kind: str  # text, password, hidden, select, textarea, checkbox, radio
    value: str = ""
    options: list = field(default_factory=list)  # [(value, label)] for select/radio
    label: str = ""


@dataclass
class Form:
    action: str
    method: str
    fields: list
    buttons: list  # [(name, value, label)]


@dataclass
class Page:
    url: str
    title: str
    body: Text
    navs: list
    forms: list
    stats: list  # [(label, value)]; value "" marks a section header
    html: str
    bars: dict = field(default_factory=dict)  # label -> (percent, color) from stat bars
    qr: list = field(default_factory=list)  # QR rows (text) when the page carries an otpauth:// URI
    mail: tuple = None  # (new, old) from the "Ye Olde Mail: N new, M old" link, if shown
    gear: dict = field(default_factory=dict)  # shop table: {"weapon"|"armor": {name: level}}


def _clean(s):
    return re.sub(r"\s+", " ", s or "").strip()


def _ws(s):
    """Collapse whitespace the way a browser does, but keep a single space."""
    return re.sub(r"\s+", " ", s)


def _is_game_link(a):
    """Plain in-text links the game offers (shop items, warrior bios), not popups
    or external sites. LoTGD registers these as allowed navs, so following them is
    the same as clicking them in a browser."""
    href = (a.get("href") or "").strip()
    if not href or a.get("target") or "nav" in (a.get("class") or []):
        return False
    return not re.match(r"(#|[a-z][a-z0-9+.-]*:|//)", href, re.I)


def _is_grid_div(el):
    return any(c.endswith("grid") for c in (el.get("class") or []))


class _Renderer:
    def __init__(self, navs=None):
        self.text = Text()
        self.form_no = 0
        self.navs = navs  # in-text links get appended here and numbered #n
        self.consumed = set()  # grid-row divs already drawn as part of an earlier row's run

    def newline(self):
        if self.text.plain and not self.text.plain.endswith("\n"):
            self.text.append("\n")

    def render(self, node, style=None):
        for child in node.children:
            if isinstance(child, Comment):
                continue
            if isinstance(child, NavigableString):
                s = _ws(str(child))
                if self.text.plain.endswith(("\n", " ")) or not self.text.plain:
                    s = s.lstrip()
                if s:
                    self.text.append(s, style=style)
                continue
            if not isinstance(child, Tag) or child.name in SKIP_TAGS:
                continue
            self.tag(child, style)

    def bar(self, el, style):
        """FightBar: an outer div of fixed px width holding a colored inner div."""
        inner = el.find("div", recursive=False)
        ow = re.search(r"width:\s*(\d+)px", el.get("style", ""))
        iw = re.search(r"width:\s*(\d+)px", inner.get("style", "")) if inner else None
        if not (ow and iw) or int(ow[1]) == 0:
            return False
        filled = round(10 * min(int(iw[1]), int(ow[1])) / int(ow[1]))
        color = re.search(r"background-color:\s*([^;]+)", inner.get("style", ""))
        try:
            fill_style = Style.parse(color[1].strip()) if color else None
        except Exception:
            fill_style = None
        self.text.append("█" * filled, style=fill_style or "bright_green")
        self.text.append("░" * (10 - filled) + " ", style="dim")
        return True

    def grid(self, table, style):
        """Data tables (rankings, shop lists): align the cells in columns. Layout
        tables (anything holding another table) are left to the flowing renderer."""
        if table.find("table"):
            return False
        rows = []
        for tr in table.find_all("tr"):
            cells = tr.find_all(["td", "th"], recursive=False)
            if cells:
                rows.append(cells)
        if not rows or max(len(r) for r in rows) < 2:
            return False
        self.emit_grid(rows, style)
        return True

    def div_grid(self, el, style):
        """Modules lay rows out as <div class="x-grid"><span>..</span>..</div> siblings
        (the curio shop). Take the whole run of grid rows at once and align it."""
        if el in self.consumed:
            return True
        run = [el]
        for sib in el.next_siblings:
            if isinstance(sib, Tag):
                if sib.name == "div" and _is_grid_div(sib):
                    run.append(sib)
                else:
                    break
            elif isinstance(sib, NavigableString) and not isinstance(sib, Comment) and sib.strip():
                break
        rows = [d.find_all(True, recursive=False) for d in run]
        if max(len(r) for r in rows) < 2:
            return False
        self.consumed.update(run)
        self.emit_grid(rows, style)
        return True

    def emit_grid(self, rows, style):
        grid = []
        for cells in rows:
            line = []
            for td in cells:
                sub = _Renderer(self.navs)
                sub.form_no = self.form_no
                if td.name in ("td", "th"):
                    sub.render(td, style_for(td.get("class")) or style)
                else:  # a div-grid cell is the span/link itself
                    sub.tag(td, style)
                self.form_no = sub.form_no
                flat = Text()
                for part in sub.text.split("\n", allow_blank=True):
                    if part.plain.strip():
                        if flat.plain:
                            flat.append(" ")
                        flat.append_text(part)
                flat.rstrip()
                try:
                    span = int(td.get("colspan", 1))
                except ValueError:
                    span = 1
                line.append((flat, span))
            grid.append(line)
        widths = {}
        for line in grid:
            col = 0
            for flat, span in line:
                if span == 1:
                    widths[col] = max(widths.get(col, 0), flat.cell_len)
                col += span
        num = re.compile(r"[\d,.\-+%/]+")
        numeric = {}
        for line in grid[1:]:
            col = 0
            for flat, span in line:
                if span == 1:
                    ok = bool(num.fullmatch(flat.plain.strip())) or not flat.plain.strip()
                    numeric[col] = numeric.get(col, True) and ok
                col += span
        self.newline()
        for ri, line in enumerate(grid):
            out = Text()
            col = 0
            for i, (flat, span) in enumerate(line):
                last = i == len(line) - 1
                pad = widths.get(col, 0) - flat.cell_len if span == 1 else 0
                right = span == 1 and len(grid) > 1 and numeric.get(col) and (
                    ri == 0 or bool(num.fullmatch(flat.plain.strip())))
                if right and pad > 0:
                    out.append(" " * pad)
                out.append_text(flat)
                if not last:
                    out.append(" " * (0 if right else max(pad, 0)) + "  ")
                col += span
            out.rstrip()
            self.text.append_text(out)
            self.text.append("\n")

    def tag(self, el, style):
        name = el.name
        st = style_for(el.get("class")) or style
        if name == "font" and el.get("color"):
            st = el["color"] if re.fullmatch(r"#[0-9a-fA-F]{6}", el["color"]) else st
        if name in ("b", "strong"):
            st = f"{st} bold" if st else "bold"
        elif name in ("i", "em"):
            st = f"{st} italic" if st else "italic"
        elif name == "u":
            st = f"{st} underline" if st else "underline"

        if name == "br":
            self.text.append("\n")
            return
        if name == "img":
            return
        if name == "a" and self.navs is not None and _is_game_link(el):
            label = _clean(el.get_text())
            hot = re.match(r"^\[([A-Za-z0-9])\]\s*(.*)$", label)
            if hot:
                # a link that carries its own [1]/[H] hotkey: a menu entry, not a numbered in-text link
                name = hot[2] or _row_label(el) or f"option {hot[1]}"
                self.navs.append(Nav("", hot[1], name, el["href"].strip()))
            elif label:
                self.navs.append(Nav("", "", label, el["href"].strip(), inline=True))
                self.text.append(f"[#{len(self.navs)}] ", style="bright_cyan")
        if name == "div" and self.bar(el, st):
            return
        if name == "div" and _is_grid_div(el) and self.div_grid(el, st):
            return
        if name == "form":
            self.form_no += 1
            self.newline()
            self.text.append(f"[form {self.form_no}] ", style="dim cyan")
            self.render(el, st)
            self.newline()
            return
        if name == "input":
            kind = (el.get("type") or "text").lower()
            if kind in BUTTON_TYPES:
                self.text.append(f"<{el.get('value') or el.get('alt') or kind}> ", style="dim cyan")
            elif kind != "hidden":
                self.text.append(f"[{el.get('name', '?')}] ", style="dim cyan")
            return
        if name in ("select", "textarea"):
            self.text.append(f"[{el.get('name', '?')}] ", style="dim cyan")
            return
        if name in ("td", "th"):
            self.render(el, st)
            if not self.text.plain.endswith(("\n", " ")):
                self.text.append("  ")
            return

        if name == "table" and self.grid(el, st):
            return

        block = name in BLOCK_TAGS
        if block:
            self.newline()
        if name == "hr":
            self.text.append("─" * 40 + "\n", style="dim")
            return
        if name == "li":
            self.text.append("• ")
        self.render(el, st)
        if block:
            self.newline()


def render_text(el, navs=None):
    r = _Renderer(navs)
    r.render(el)
    t = r.text
    # squeeze runs of blank lines
    plain = t.plain
    out = Text()
    blank = 0
    for line in t.split("\n", allow_blank=True):
        if line.plain.strip():
            blank = 0
            line.rstrip()
            out.append_text(line)
            out.append("\n")
        elif out.plain and blank == 0:
            blank = 1
            out.append("\n")
    out.rstrip()
    return out


def _row_label(el):
    """Name for a bare "[1]" link in a row (table row or div grid): the row's other
    cells, first and last (item name and price)."""
    row = el.parent
    if row is not None and row.name in ("td", "th"):
        row = row.find_parent("tr")
    if row is None:
        return ""
    cells = [c for c in row.find_all(True, recursive=False) if c is not el and el not in c.descendants]
    if len(cells) > 8:
        return ""
    texts = [t for t in (_clean(c.get_text()) for c in cells) if t]
    if not texts:
        return ""
    name = texts[0] if len(texts) == 1 else f"{texts[0]} – {texts[-1]}"
    return name if len(name) <= 60 else name[:57] + "..."


def parse_navs(soup):
    navs = []
    for cell in soup.select("td.nav"):
        if not cell.select_one("a.nav"):
            continue
        section = ""
        for el in cell.find_all(["span", "a"]):
            classes = el.get("class") or []
            if el.name == "span" and "navhead" in classes:
                section = _clean(el.get_text()).strip("—- ")
            elif el.name == "span" and "navhelp" in classes and re.search(r"\(\d+ points?\)", el.get_text()):
                # a specialty's title ("Thieving Skills (5 points)") heads its own abilities,
                # so a multiclassed character's groups don't run together
                section = _clean(el.get_text()).strip("—- ")
            elif el.name == "a" and "nav" in classes and el.get("href"):
                key = el.get("accesskey") or ""
                if isinstance(key, list):  # bs4 treats accesskey as multi-valued
                    key = key[0] if key else ""
                if not key:
                    hi = el.select_one("span.navhi")
                    key = _clean(hi.get_text()) if hi else ""
                navs.append(Nav(section, key[:1], _clean(el.get_text()), el["href"]))
    return navs


def parse_forms(root):
    forms = []
    for f in root.find_all("form"):
        fields, buttons, radios = [], [], {}
        for el in f.find_all(["input", "select", "textarea", "button"]):
            name = el.get("name")
            if el.name == "button":  # <button> defaults to type=submit; its label is its text
                if (el.get("type") or "submit").lower() == "submit":
                    buttons.append((name, el.get("value", ""), _clean(el.get_text()) or el.get("value") or "Submit"))
            elif el.name == "input":
                kind = (el.get("type") or "text").lower()
                if kind in BUTTON_TYPES:
                    if kind in ("submit", "image"):
                        buttons.append((name, el.get("value", ""), el.get("value") or el.get("alt") or "Submit"))
                    continue
                if not name:
                    continue
                if kind == "radio":
                    fld = radios.get(name)
                    if not fld:
                        fld = radios[name] = Field(name, "radio")
                        fields.append(fld)
                    lbl = _clean(el.next_sibling) if isinstance(el.next_sibling, NavigableString) else ""
                    fld.options.append((el.get("value", "on"), lbl or el.get("value", "on")))
                    if el.has_attr("checked"):
                        fld.value = el.get("value", "on")
                elif kind == "checkbox":
                    tr = el.find_parent("tr")
                    row = _clean(tr.get_text(" ")) if tr and tr.find_parent("form") is f else ""
                    fields.append(Field(name, "checkbox", el.get("value", "on") if el.has_attr("checked") else "",
                                        [(el.get("value", "on"), "on")], row[:60]))
                else:
                    fields.append(Field(name, kind if kind in ("hidden", "password") else "text", el.get("value", "")))
            elif el.name == "select" and name:
                opts = [(o.get("value", _clean(o.get_text())), _clean(o.get_text())) for o in el.find_all("option")]
                sel = el.find("option", selected=True)
                val = sel.get("value", _clean(sel.get_text())) if sel else (opts[0][0] if opts else "")
                fields.append(Field(name, "select", val, opts))
            elif el.name == "textarea" and name:
                fields.append(Field(name, "textarea", el.get_text()))
        for fld in fields:
            lab = root.find("label", attrs={"for": fld.name})
            if lab:
                fld.label = _clean(lab.get_text())
        forms.append(Form(f.get("action") or "", (f.get("method") or "get").lower(), fields, buttons or [(None, "", "Submit")]))
    return forms


def parse_bar(cell):
    """Read a stat bar (expbar/healthbar modules): a nested table whose first
    td has width='<pct>%'. expbar colors it blue once you can face your master."""
    td = cell.select_one("table td[width]")
    m = re.fullmatch(r"\s*(\d+)%\s*", td.get("width", "")) if td else None
    return (int(m[1]), (td.get("bgcolor") or "").lower()) if m else None


def parse_stats(cell, bars=None):
    stats = []
    if not cell:
        return stats
    # jade's statstart/stathead/statrow templates: a table.charinfo whose rows are
    # either one td.charhead (section title) or two td.charinfo (label, value).
    # Values like Hitpoints can hold a nested health-bar table, so only walk the
    # charinfo table's own rows.
    for table in cell.find_all("table", class_="charinfo"):
        rows = table.find_all("tr", recursive=False) or [
            tr for tr in table.find_all("tr") if tr.find_parent("table") is table]
        pending = None  # statbuff: "Buffs:" header row followed by a colspan value row
        for tr in rows:
            tds = tr.find_all("td", recursive=False)
            if not tds:
                continue
            first = tds[0]
            if "charhead" in (first.get("class") or []):
                pending = _clean(first.get_text()).rstrip(":")
                stats.append((pending, ""))
            elif len(tds) == 1:
                txt = _clean(first.get_text(" "))
                if pending and txt and stats and stats[-1] == (pending, ""):
                    stats[-1] = (pending, txt)
                pending = None
            else:
                label, value = _clean(first.get_text()).rstrip(":"), _clean(tds[1].get_text(" "))
                if label:
                    stats.append((label, value))
                    bar = parse_bar(tds[1])
                    if bar and bars is not None:
                        bars[label] = bar
                pending = None
    if stats:
        return stats
    for tr in cell.find_all("tr"):
        tds = tr.find_all("td", recursive=False)
        if len(tds) >= 2:
            label, value = _clean(tds[0].get_text()).rstrip(":"), _clean(tds[1].get_text(" "))
            if label:
                stats.append((label, value))
    if not stats:
        txt = _clean(cell.get_text(" "))
        if txt:
            stats.append((txt, ""))
    return stats


def _num(s):
    m = re.search(r"\d[\d,]*", s or "")
    return int(m[0].replace(",", "")) if m else None


SHOPS = ("weapons.php", "armor.php")  # where cost <= gold + trade-in decides what you can buy


def annotate_shop(main, stats, soup, url=""):
    """Weapon/armor shops grey out items costing more than gold on hand plus the
    trade-in for your current gear. Note how much more gold each one needs."""
    gold = next((_num(v) for l, v in stats if l.lower() == "gold"), None)
    # weapons: "I'll give you 2093 trade-in value"; armor: "she'll give you 120 for them"
    m = re.search(r"give you\s+([\d,]+)", main.get_text(" "))
    if gold is None:
        return
    if m:
        tradein = _num(m[1])
    elif urlparse(url).path.rsplit("/", 1)[-1] in SHOPS:
        tradein = 0  # nothing to trade in
    else:
        return  # some other table with a Cost column: its buying rule may differ
    budget = gold + tradein
    for head in main.select("tr.trhead"):
        cells = head.find_all("td", recursive=False)
        if not cells or _clean(cells[-1].get_text()).lower() != "cost":
            continue
        for tr in head.find_next_siblings("tr"):
            tds = tr.find_all("td", recursive=False)
            cost = _num(tds[-1].get_text()) if len(tds) == len(cells) else None
            if cost is None or cost <= budget:
                continue
            note = soup.new_tag("span", attrs={"class": "colLtRed"})
            note.string = f" (need {cost - budget:,} more)"
            tds[-1].append(note)


GEAR_COLUMNS = {"damage": "weapon", "defense": "armor"}


def read_gear(main):
    """The weapon/armor shop tables list each item's level (Damage or Defense,
    1..15 per dragon kill tier). Return {"weapon"|"armor": {name: level}}."""
    gear = {}
    for head in main.select("tr.trhead"):
        cols = [_clean(td.get_text()).lower() for td in head.find_all("td", recursive=False)]
        kind = next((GEAR_COLUMNS[c] for c in cols if c in GEAR_COLUMNS), None)
        if not kind or "name" not in cols:
            continue
        ni, vi = cols.index("name"), next(i for i, c in enumerate(cols) if c in GEAR_COLUMNS)
        for tr in head.find_next_siblings("tr"):
            tds = tr.find_all("td", recursive=False)
            if len(tds) != len(cols):
                continue
            name, level = _clean(tds[ni].get_text()), _num(tds[vi].get_text())
            if name and level:
                gear.setdefault(kind, {})[name] = level
    return gear


def read_mail_count(soup):
    """(new, old) from the header's "Ye Olde Mail: N new, M old" popup link."""
    a = soup.find("a", href=re.compile(r"^mail\.php"))
    m = re.search(r"(\d+)\D+?(\d+)", a.get_text(" ")) if a else None
    return (int(m[1]), int(m[2])) if m else None


def parse(html, url=""):
    # LoTGD keeps color <span>s open across raw table output (e.g. fight health
    # bars), so the HTML is misnested. html5lib recovers the way browsers do;
    # html.parser lets a stray </td> close the main content cell mid-fight.
    soup = BeautifulSoup(html, "html5lib")
    title = _clean(soup.title.get_text()) if soup.title else ""

    head = soup.select_one("td.headrow")
    side = head.find("td", attrs={"width": "120"}) if head else None
    if side:
        main = head.find("td", attrs={"width": "100%"})
    else:
        # popups (mail.php) have no sidebar: td.headrow is the content cell itself,
        # and a td[width=100%] in it would be some table inside the content
        main = head
    main = main or soup.body or soup
    for dbg in main.select("div.debug"):  # server-side PHP debug dump + its toggle button
        btn = dbg.find_previous_sibling("button")
        if btn:
            btn.decompose()
        dbg.decompose()
    for sel in main.find_all("select", attrs={"name": "template"}):
        # skin picker; we pin our own skin. On prefs.php it is one row of the big
        # Preferences form, so only drop the whole form when it is a standalone picker.
        form = sel.find_parent("form")
        others = [e for e in form.find_all(["input", "select", "textarea"])
                  if e is not sel and (e.get("type") or "").lower() not in BUTTON_TYPES] if form else []
        if form and not others:
            form.decompose()
        else:
            row = sel.find_parent("tr")
            if row:
                row.decompose()
            else:
                sel.decompose()

    side_cell = side.select_one("td.nav") if side else None
    if side_cell:
        for f in side_cell.find_all("form"):
            f.decompose()

    bars = {}
    stats = parse_stats(side_cell, bars)
    gear = read_gear(main)  # before annotate_shop adds its notes to the cost column
    annotate_shop(main, stats, soup, url)
    navs = parse_navs(soup)
    body = render_text(main, navs)  # appends in-text links to navs
    return Page(
        url=url,
        title=title,
        body=body,
        navs=navs,
        forms=parse_forms(main),
        stats=stats,
        html=html,
        bars=bars,
        mail=read_mail_count(soup),
        qr=(lambda u: qr_lines(u) if u else [])(find_otpauth(body.plain)),
        gear=gear,
    )
