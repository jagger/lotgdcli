"""Emoji for the main village areas and fight actions in the terminal menu (LOTGD_ICONS=0 turns them off).

Only emoji that terminals draw two cells wide, so the menu columns stay aligned."""

import os
import re

AREAS = {"bank": "🏦", "inn": "🍺", "forest": "🌲", "armor": "🧥", "weapons": "🏹",
         "stables": "🐴", "pvp": "🤺", "gypsy": "🔮"}


def nav_icon(nav):
    """The emoji for a menu entry, or None. Areas match their plain page link
    (`bank.php?c=...`); fight actions match their op= in the link."""
    if os.environ.get("LOTGD_ICONS", "1") == "0":
        return None
    href = nav.href
    if re.search(r"op=fight&skill=", href):
        return "✨"
    if re.search(r"op=fight&auto=", href):
        return "⏩"
    if re.search(r"op=fight\b", href):
        return "👊"
    if re.search(r"op=run\b", href):
        return "🏃"
    if "gem" in nav.label.lower():
        return "💎"
    m = re.match(r"^([a-z]+)\.php\?c=[^&]*$", href)
    return AREAS.get(m[1]) if m else None
