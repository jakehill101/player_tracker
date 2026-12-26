"""Who can see an adventure or a choice, and when.

Kept free of Discord imports so it can be tested on its own.

In adventures.yaml:
  players: ["279996223983976448"]   on an adventure or on one choice. Only those
                                     Discord user IDs (or display names) get it.
  available_from: 2026-12-25         on an adventure. Hidden before this date.
  available_until: 2027-01-06        on an adventure. Hidden after this date.
  needs_item: "Some item"           on one choice. Only shown to a player who
                                     has that item. Use it to carry a choice over
                                     from an earlier adventure: give a token item
                                     there, ask for it here, and take it away again
                                     with `penalties: items:` on the ending.
Dates are UK time.
"""
import re
import uuid
from datetime import date, datetime

try:
    from zoneinfo import ZoneInfo
    _UK = ZoneInfo("Europe/London")
except Exception:  # Python 3.8, or no tz database on the machine
    _UK = None


def today_uk() -> date:
    return datetime.now(_UK).date() if _UK else date.today()


def _as_date(value):
    if value is None or value == "":
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    try:
        return date.fromisoformat(str(value).strip())
    except ValueError:
        return None


def is_restricted(item) -> bool:
    """True if this adventure or choice is not open to everyone."""
    item = item or {}
    return bool(item.get("players")) or bool(item.get("needs_item"))


def has_item(choice, inventory) -> bool:
    """True if the choice asks for no item, or the player holds the item it asks for."""
    wanted = (choice or {}).get("needs_item")
    if not wanted:
        return True
    if not inventory:
        return False
    held = {str(i).strip().lower() for i in inventory}
    return str(wanted).strip().lower() in held


def allowed_for(item, user_id, display_name="") -> bool:
    """True if this player may see the adventure or choice."""
    players = (item or {}).get("players")
    if not players:
        return True
    if isinstance(players, (str, int)):
        players = [players]
    wanted = {str(p).strip().lower() for p in players}
    return (str(user_id).strip().lower() in wanted
            or (bool(display_name) and str(display_name).strip().lower() in wanted))


def is_available(adventure, today=None) -> bool:
    """True if today falls inside the adventure's dates (no dates = always)."""
    today = today or today_uk()
    start = _as_date((adventure or {}).get("available_from"))
    end = _as_date((adventure or {}).get("available_until"))
    if start and today < start:
        return False
    if end and today > end:
        return False
    return True


def visible_choices(node, user_id, display_name="", inventory=None):
    return [c for c in (node or {}).get("choices", [])
            if allowed_for(c, user_id, display_name) and has_item(c, inventory)]


def can_start(adventure, user_id, display_name="", today=None) -> bool:
    return allowed_for(adventure, user_id, display_name) and is_available(adventure, today)


def new_view_token() -> str:
    """A short random token, one per step shown to a player."""
    return uuid.uuid4().hex[:12]


def button_id(view_token: str, idx: int) -> str:
    """Button id that is unique to one step, so steps can't clobber each other."""
    return f"adv_{view_token}_{idx}"


_NUMBER = re.compile(r"^\s*(\d+)\s*[.):-]?\s*")


def _bare(name) -> str:
    """Lower-case name without a leading number such as '3. '."""
    return _NUMBER.sub("", str(name)).strip().lower()


def find_adventure(all_adventures, wanted):
    """Find an adventure id from what a player typed.

    Accepts the id, the full name ('3. The Midwinter Cat'), the name without
    its number ('The Midwinter Cat') or just the number ('3').
    """
    wanted = str(wanted or "").strip().lower()
    if not wanted:
        return None
    for adv_id, adv in (all_adventures or {}).items():
        name = str(adv.get("name", "")).strip().lower()
        if wanted in (adv_id, name):
            return adv_id
    for adv_id, adv in (all_adventures or {}).items():
        name = str(adv.get("name", ""))
        number = _NUMBER.match(name)
        if _bare(wanted) and _bare(wanted) == _bare(name):
            return adv_id
        if wanted.rstrip(".").isdigit() and number and number.group(1) == wanted.rstrip("."):
            return adv_id
    return None


def list_order(all_adventures):
    """Adventure ids for the list: dated ones first, oldest date first."""
    def key(item):
        adv_id, adv = item
        start = _as_date(adv.get("available_from"))
        number = _NUMBER.match(str(adv.get("name", "")))
        return (start is None, start or date.min, int(number.group(1)) if number else 0)
    return [adv_id for adv_id, _ in sorted((all_adventures or {}).items(), key=key)]
