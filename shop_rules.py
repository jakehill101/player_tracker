"""When a shop item is on sale.

Kept free of Discord imports so it can be tested on its own.
Uses the From and Until columns of the Shop sheet. Both days are included,
and dates are UK time. Blank means no limit.
"""
from datetime import datetime

from adventure_rules import today_uk

DISCORD_FIELD_LIMIT = 25  # Discord rejects an embed with more fields than this


def parse_shop_date(value):
    """A date written like 2027-01-06. None if blank, ValueError if unreadable.

    Only one format is read, because 06/01/2027 is January in a UK sheet and June in a US one.
    """
    text = str(value or "").strip()
    if not text:
        return None
    try:
        return datetime.strptime(text, "%Y-%m-%d").date()
    except ValueError:
        raise ValueError(f"Can't read the date '{text}'. Use YYYY-MM-DD, like 2027-01-06.") from None


def on_sale(item, today=None) -> bool:
    """True if today falls inside the item's dates. An unreadable date hides the item."""
    today = today or today_uk()
    try:
        start = parse_shop_date(item.get("available_from"))
        end = parse_shop_date(item.get("available_until"))
    except ValueError as error:
        print(f"Shop item '{item.get('name')}' hidden: {error}")
        return False
    return not ((start and today < start) or (end and today > end))


def items_on_sale(items, today=None):
    today = today or today_uk()
    return [item for item in items if on_sale(item, today)]


def until_text(item) -> str:
    """'Until 6 January' for a dated item, otherwise an empty string."""
    end = parse_shop_date(item.get("available_until"))
    return f"Until {end.day} {end:%B}" if end else ""


def pages(items, size=DISCORD_FIELD_LIMIT):
    """Split items into groups that each fit in one Discord embed."""
    return [items[i:i + size] for i in range(0, len(items), size)]
