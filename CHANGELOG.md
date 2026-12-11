# Changelog

All notable changes to lotgdcli. Format follows [Keep a Changelog](https://keepachangelog.com/),
versions follow [SemVer](https://semver.org/).

## [Unreleased]

- **Flirt menu is color-coded by charm:** the Rusty Flagon's flirt options (unmarried characters) show green = the best pick (a sure +1 charm), yellow = a free gamble, grey = no gain, red = a miss costs charm or turns, with the odds beside each option.

## [1.2.0] - 2026-12-07

- **Ability groups are titled and iconned:** each specialty's abilities sit under their own header ("Thieving Skills (5 points)") with a group icon (MP 🧙, DA 🦇, TS 🥷, LT 🌿, BM 🔥, CL 🙏, other ✨), so a multiclassed character's abilities don't run together.
- **More menu icons:** train 🥋, hall of fame 🏆, news 📰, warriors list 📜, clan 🏰, account 👤, prefs 🔧, healer 🧪, graveyard 🪦, dwellings 🏠, backpack 🎒, beggar's lane 🥣.

- **Farm UI turns red when hurt:** while `:farm` runs, the frame border switches from green to red once you have taken damage in the current fight (no flawless-victory bonus turn), and back to green when the fight ends. HP at the start of the fight does not count.
- **Farm stops at 0 turns:** the forest farm (terminal and MCP) ends with "out of turns" at the forest menu instead of retrying and spamming the server. A fight in progress still finishes.

## [1.1.0] - 2026-12-07

- **Emoji icons in the menu:** bank 🏦, inn 🍺, forest 🌲, armor 🧥, weapons 🏹, stables 🐴, PvP 🤺, gypsy 🔮, anything "gem" 💎, and fight actions: fight 👊, run 🏃, special ability ✨, auto-fight ⏩. `LOTGD_ICONS=0` turns them off.
- **Bank shortcuts:** on the bank's deposit or withdraw page, `:all` (or `:da` / `:wa`) deposits all gold on hand or withdraws the whole balance in one step; a hint shows in the command bar.

## [1.0.1] - 2026-12-06

- **Servers are saved per character:** `~/.lotgdcli/credentials` now holds a `server=` line with each character, so the URL is set once (`lotgd --save-login --url https://your.server/`) and `lotgd -u Name` / `lotgd --login` connect to it. Plain `lotgd` browses the default character's server. Files without `server=` keep working through `--url` / `LOTGD_URL`.
- **Multiple servers:** the same character name can be saved on different servers; `--url` (CLI) or the new `server` argument of `lotgd_login` (MCP) picks one. The MCP server starts a fresh session when you log in on another server after logging out.

## [1.0.0] - 2026-12-06

- **No built-in server:** the built-in default server is gone. Pass `--url` or set `LOTGD_URL` (CLI and MCP server).

- **Bracketed links are menu entries:** a link whose text starts with its own hotkey (`[1] Upgrade Your Hat`, `[H] Return to ...`, a shop's `[3]` item rows) is now a side-menu entry you press by key, not a numbered in-text link (`[#2]`). A bare `[1]` is named from its row (`Box of Dog – 750 gold`). The menu no longer shows `[V]   [V] Return to ...` twice. Other links in the page text stay `#n`.
- **`:farm` remembers your options:** the last forest and graveyard options (stored in `~/.lotgdcli/cache/farm-options.json`) are the defaults in the prompts, and the base for `:farm 30 thrill`-style shortcuts, which are saved too.
- **`:farm` shows the game as it runs:** the normal screen (fight text, menu, stats) is redrawn after every request, with a `FARMING` status (count, requests, current action) in the command bar. Ctrl-C still stops it.
- **Gold kept for heals is now computed:** healing costs `log(level) x (missing HP + 10)`, so the forest farm's `bank_keep` defaults to auto: the price of a full heal from 75% of max HP gone, and `bank_over` to twice that (min 100). Replaces the fixed 300/150, which was too little at higher levels. Set either to a number to override (`bank_over=0` = never bank). The summary reports the amount kept.
- **`:farm` asks for its options:** with no arguments it prompts for kills, Look/Thrillseek/Mix, gem fairy (accept/decline/auto + gems to keep), heal threshold, gold to keep, bank threshold and special-ability threshold (graveyard: torments and restore threshold). `:farm 30 thrill fairy=accept keep=400 over=600 heal=50 skill=40 gems=2` skips the questions.
- **`:farm` in the terminal client:** from the forest menu, `:farm [n] [look|thrill|mix] [fairy=auto|accept|decline] [skill=50]` runs the forest loop (same as `lotgd_farm`); from the graveyard menu, `:farm [n]` runs torments. Ctrl-C stops it; a hint shows in the command bar on those menus.
- **Graveyard farm:** new `lotgd_farm_graveyard(torments, restore_below_pct, restore, max_requests)` MCP tool and the graveyard mode of `:farm`. Looks for something to torment and fights to the end, restores soul (costs favor) before a torment when soul is under `restore_below_pct` (default 35) of max, never flees, and stops when no torments are left. Matched on `graveyard.php?op=` hrefs; offline tests in `tests/test_farm.py`.
- `lotgd_farm(skill_below_pct=0)`: in a fight below this HP%, use the cheapest special ability instead of Fight (parity with the Android app; off by default).
- The farm loops now live in `lotgd/farm.py`, shared by the MCP server and the REPL.
- **`lotgd_farm` bank loop fix:** with `bank_keep` above `bank_over` (e.g. 400 vs 300) and gold between them, the bank trip deposited nothing, sent no request and the loop spun forever at full CPU, hanging the MCP server. It now banks only when gold exceeds both, and never loops on an empty trip.

- **`lotgd_farm` heal check:** if the full heal didn't raise HP (the Complete Healing button shows no price, so a poor character could not tell), it returns to the forest and stops instead of counting a heal and ending up stuck at the healer.

- **`lotgd_farm` banks:** new `bank_over` (default 300; 0 = off) and `bank_keep` (default 150). Between fights it deposits gold above `bank_keep` once gold on hand passes `bank_over`, and banks the rest when the run ends, since dying loses all gold on hand. Only visits village, bank and forest. The summary now reports `banked`. Covered by offline tests of the bank trip.

### Added
- **Skill:** documents `lotgd_farm`.
- **`lotgd_farm`:** `fairy="auto"` accepts the gem fairy only while gems > `keep_gems` (default 1).
- **MCP `lotgd_farm(kills, mode, fairy, heal_below_pct, max_requests)`:** runs the forest loop (Look, Thrill or a mix, Fight until the fight ends, heal when hurt, decline or accept the gem fairy) inside the server and returns a short summary instead of every page. Same rate limit and daily cap; stops on anything unrecognised, low HP mid-fight or death; never runs, shops, banks, chats or attacks.
- **MCP `lotgd_status`:** character status as JSON (level, XP and % to next, HP, gold, bank, gems,
  turns, PvP, favor, buffs with rounds left, requests used today). Reads the current page, so it
  sends no request.
- **MCP `lotgd_bank(action, amount, keep)`:** deposit or withdraw in one call (navigates to the
  bank, fills the form, returns to the village). `amount` omitted or `"all"` moves everything;
  `keep` leaves gold on hand. Replaces the `values=` vs `fields=` pitfall.
- **MCP `lotgd_heal(target_pct)`:** buys the cheapest potion that reaches the target HP percentage
  (percent potions heal that share of the *missing* HP), and sends nothing if HP is already high
  enough or the price exceeds your gold.
- **MCP `lotgd_submit(expect=...)`** refuses to post unless the form's target contains the given
  text, and forms are now listed with where they post to, so shifting form numbers can't send
  chat text to the wrong form.
- `tests/test_mcp_helpers.py` (`python -m unittest discover -s tests`).

### Fixed
- **READY-for-master label:** only the blue bar counts now. The expbar module floors the *remaining*
  percent, so the bar reads 100% while you are up to ~1% of the level span short (e.g. 36,411 of
  36,421 XP); the master then refuses and burns the day's challenge. Affects the sidebar, the
  `lotgd_status` XP line and `ready_for_master`.
- **MCP `lotgd_reload`** after a form submit no longer re-requests the POST URL and gets a badnav
  page; it explains that and sends nothing.
- **Several saved characters:** `lotgd --save-login -u Name` now adds or updates that character in
  `~/.lotgdcli/credentials` instead of replacing the file. The first one saved stays the default
  (`user=` line); others live in `[Name]` sections. `lotgd -u Name` picks up that character's
  saved password. Existing single-character files keep working unchanged.
- **`lotgd_login(character="Name")`** in the MCP server logs in as any saved character (only the
  name goes through the tool, never a password). Omit it for the default. An unknown name lists
  the saved characters, and logging in as someone else while logged in asks you to log out first.

### Changed
- **MCP request cap is now per day:** `LOTGD_MAX_REQUESTS` (default raised from 300 to 2000)
  counts requests per local calendar day across all `lotgd-mcp` processes, stored in
  `~/.lotgdcli/cache/requests.json`, instead of per server process. Results end with
  `[requests today: n/cap]`.

## [0.5.0] - 2026-11-03

### Changed
- **Stats grouped by category:** the stats pane follows the server's own sections (Character
  Info, Personal Info, Currency, Equipment Info, ...) with headers, HP and XP bars, short stats
  packed two or three to a row, and duplicate entries (Race) dropped. Unread mail sits on top.
  Narrow terminals get one line per category.
- **Prettier frame:** rounded border, matching section headers in the menu and stats, a
  one-line command bar with help on the right, and a mail popup that uses the full width.

### Added
- **Scroll long pages** inside the text pane with PgDn/PgUp (or Space, ↓, ↑). The command bar
  shows the position. A menu longer than the screen flows into two columns.

### Fixed
- **The screen no longer scrolls on an invalid key.** Messages ("No [X] on this page", errors,
  "cancelled") used to print under the prompt, pushing the top of the screen off. They now
  show in the command bar and the screen is redrawn in place. Pages taller than the screen
  no longer push the title off either.
- **Typing into a form no longer scrolls the screen either:** the page is redrawn just short
  enough that the form's prompts fit underneath it.

## [0.4.0] - 2026-11-03

### Changed
- **Three-pane screen** on terminals 100+ columns wide: the menu runs down the left, the page
  text sits in the middle, stats run down the right, and a command bar (form hints, mail hint,
  messages) is pinned above the prompt on the bottom row. On pages taller than the screen the
  menu and stats stay next to the prompt. Narrower terminals and piped output keep the old
  stacked layout.

### Fixed
- **MCP: no false "server rejected that action" warning** when a choice isn't on the page or
  `lotgd_look` re-shows a badnav page. Nothing was sent, so there's nothing to warn about.
- **MCP: logging out on purpose** ("Quit to the fields", the inn's room) now says "Logged out"
  instead of "probably a session timeout".

## [0.3.0] - 2026-11-03

### Breaking
Everything lotgdcli stores moved to `~/.lotgdcli` (`LOTGD_HOME` overrides it). Anything that
relied on the old paths needs updating, hence 0.3.0.
- **Credentials moved to `~/.lotgdcli/credentials`**, kept owner-only (folder 700, file 600,
  tightened with a warning if loosened). An existing `~/.config/lotgdcli/credentials` is
  *moved* there on first use and the old file is deleted, so scripts or an older lotgdcli
  install reading the old path won't find it. `LOTGD_CREDENTIALS` still overrides the path.
- **Saved files live in `~/.lotgdcli/cache/`:** learned gear levels (moved from
  `~/.cache/lotgdcli`, migrated automatically), `:raw` page dumps (were temp files), and the
  default `--debug` directory. `--debug` with no DIR no longer writes to `./debug`; pass
  `--debug debug` for the old behavior.

### Changed
- **Login shows progress:** a spinner says what's happening (connecting, sending the login,
  each redirect the server answers with), and the next page notes how long the login took.
  Failed logins say so with the time, too.

### Added
- **`lotgd --save-login`** prompts for character name and password (not echoed) and saves them
  owner-only, so the password never lands in shell history.

## [0.2.0] - 2026-11-03

### Added
- **MCP server and agent skill** (`lotgd-mcp`, extra `[mcp]`): login/look/choose/submit/reload
  tools for agentic play, rate-limited and capped per session. Credentials come from env or
  the credentials file, never from tool args. `skills/lotgd/SKILL.md` covers the game loop and
  ground rules for a shared server.
- **Mail:** `:mail` opens Ye Olde Mail, and `:back` returns to the game page without a request.
  The status bar shows the unread count. MCP: `lotgd_mail(open|close)`.
- **Gear colors:** the Weapon and Armor in the status bar are colored by level
  (gray/green/blue/orange, teal = the shop's best). Levels are learned from shop tables and
  cached per server.
- **Type straight into forms:** a key that isn't a menu hotkey starts filling the page's text
  form, so a bank deposit is `D`, `500`, Enter.
- **Shop links:** weapon and armor items in the page text are numbered `[#n]` and can be bought
  with `#n`. Items you can't afford show `(need N more)`, counting your trade-in.
- `lotgd --login` logs in with `LOTGD_USER`/`LOTGD_PASSWORD` or
  `~/.config/lotgdcli/credentials`. `-u` uses the file's password for that character.
- Form buttons show their real text instead of a generic "Submit".
- Typing `` `n `` in a textarea inserts a newline. Replies keep the quoted original below.

### Changed
- The screen clears between pages, so the UI no longer jumps around. Keys that don't change
  the page leave their message visible.
- Form prompts replace the `> ` line instead of printing below it.
- `:f 2` works with a space.

### Fixed
- **Stray keys can't spend gold:** button-only forms (like Beggar's Lane alms) need
  `:f<n>` plus a y/N confirm. Keys typed while a page loads are discarded, and a key from the
  previous page gets "the page has moved on".
- badnav.php replays are flagged in the REPL and MCP, so a replayed "you hand the beggar
  31 gold" isn't mistaken for a second payment.
- The session stays on https after the server's post-login redirect to http://.
- Hitpoints with thousands separators ("1,250 / 1,500") parse.
- Color classes match case-insensitively.
- Shops with no trade-in line still get shortfall notes.
- The server's PHP debug dump is stripped from page text.
- Ctrl-C at a form prompt cancels the form instead of quitting.
- Startup connection errors print a message instead of a traceback.
- Debug logs, page dumps, `:raw` and the credentials file use UTF-8 explicitly.
- MCP: a bare `"4"` picks entry #4 when 4 isn't a hotkey. `lotgd_submit` accepts
  numbers and booleans and matches options case-insensitively.

## [0.1.0] - 2026-10-28

### Added
- First release: terminal client for LoTGD 2.0.x +nb servers, with colored page text, nav
  columns, a stat bar and single-key input.

[Unreleased]: https://github.com/jagger/lotgdcli/compare/v0.5.0...HEAD
[0.5.0]: https://github.com/jagger/lotgdcli/compare/v0.4.0...v0.5.0
[0.4.0]: https://github.com/jagger/lotgdcli/compare/v0.3.0...v0.4.0
[0.3.0]: https://github.com/jagger/lotgdcli/compare/v0.2.0...v0.3.0
[0.2.0]: https://github.com/jagger/lotgdcli/compare/v0.1.0...v0.2.0
[0.1.0]: https://github.com/jagger/lotgdcli/releases/tag/v0.1.0
