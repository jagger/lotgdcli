"""Emoji for the main village areas and fight actions in the terminal menu (LOTGD_ICONS=0 turns them off).

Only emoji that terminals draw two cells wide, so the menu columns stay aligned."""

import os
import re

AREAS = {"bank": "🏦", "inn": "🍺", "forest": "🌲", "armor": "🧥", "weapons": "🏹",
         "stables": "🐴", "pvp": "🤺", "gypsy": "🔮", "train": "🥋", "hof": "🏆",
         "news": "📰", "list": "📜", "clan": "🏰", "account": "👤", "prefs": "🔧",
         "healer": "🧪", "graveyard": "🪦"}
MODULES = {"dwellings": "🏠", "backpack": "🎒", "beggarslane": "🥣"}

# special ability groups, by the skill= code in the fight link (default ✨)
SKILLS = {"MP": "🧙", "DA": "🦇", "TS": "🥷", "LT": "🌿", "BM": "🔥", "CL": "🙏"}
DEFAULT_SKILL = "✨"


def skill_icon(href):
    """The emoji for a special ability's group, or None if the link isn't one."""
    if os.environ.get("LOTGD_ICONS", "1") == "0":
        return None
    m = re.search(r"op=fight&skill=(\w+)", href)
    return SKILLS.get(m[1], DEFAULT_SKILL) if m else None


def nav_icon(nav):
    """The emoji for a menu entry, or None. Areas match their plain page link
    (`bank.php?c=...`); fight actions match their op= in the link."""
    if os.environ.get("LOTGD_ICONS", "1") == "0":
        return None
    href = nav.href
    if re.search(r"op=fight&skill=", href):
        return skill_icon(href)
    if re.search(r"op=fight&auto=", href):
        return "⏩"
    if re.search(r"op=fight\b", href):
        return "👊"
    if re.search(r"op=run\b", href):
        return "🏃"
    if "gem" in nav.label.lower():
        return "💎"
    m = re.search(r"runmodule\.php\?module=(\w+)", href)
    if m:
        return MODULES.get(m[1])
    m = re.match(r"^([a-z]+)\.php\?c=[^&]*$", href)
    return AREAS.get(m[1]) if m else None
