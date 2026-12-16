"""Who can see an adventure or a choice, and when.

Kept free of Discord imports so it can be tested on its own.

In adventures.yaml:
  players: ["279996223983976448"]   on an adventure or on one choice. Only those
                                     Discord user IDs (or display names) get it.
  available_from: 2026-12-25         on an adventure. Hidden before this date.
  available_until: 2027-01-06        on an adventure. Hidden after this date.
Dates are UK time.
"""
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
    """True if this adventure or choice has a players list."""
    return bool((item or {}).get("players"))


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


def visible_choices(node, user_id, display_name=""):
    return [c for c in (node or {}).get("choices", []) if allowed_for(c, user_id, display_name)]


def can_start(adventure, user_id, display_name="", today=None) -> bool:
    return allowed_for(adventure, user_id, display_name) and is_available(adventure, today)
