"""Tests for limited-time shop items: dates, paging, the sheet and the /shop and /buy commands."""
import asyncio
from datetime import date
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

import merchant_bot
import shop_rules
from shop_rules import items_on_sale, on_sale, pages, parse_shop_date, until_text
from storage import SHOP_DATE_HEADERS, SHOP_HEADERS, PlayerStorage


class FakeSheet:
    def __init__(self, rows, col_count=10):
        self.rows, self.col_count = [list(r) for r in rows], col_count

    def get_all_records(self):
        head = self.rows[0]
        return [dict(zip(head, r + [''] * (len(head) - len(r)))) for r in self.rows[1:]]

    def update_cell(self, row, col, value):
        assert col <= self.col_count
        line = self.rows[row - 1]
        line.extend([''] * (col - len(line)))
        line[col - 1] = value

    def add_cols(self, n):
        self.col_count += n

    def append_row(self, row):
        self.rows.append(row)


def make_storage(rows, col_count=10):
    storage = PlayerStorage.__new__(PlayerStorage)
    storage.shop_sheet = FakeSheet(rows, col_count)
    return storage


def test_both_days_included():
    item = {'name': 'Tea', 'available_from': '2026-12-24', 'available_until': '2027-01-06'}
    assert [on_sale(item, date(*d)) for d in
            [(2026, 12, 23), (2026, 12, 24), (2027, 1, 6), (2027, 1, 7)]] == [False, True, True, False]


def test_blank_dates_always_on_sale_and_bad_dates_hidden():
    assert on_sale({'name': 'Rope'})
    assert on_sale({'name': 'Rope', 'available_from': '', 'available_until': ''})
    assert not on_sale({'name': 'Typo', 'available_until': '06/01/2027'})
    with pytest.raises(ValueError):
        parse_shop_date('next week')


def test_until_text_and_pages():
    assert until_text({'available_until': '2027-01-06'}) == 'Until 6 January'
    assert until_text({}) == ''
    assert [len(p) for p in pages(list(range(26)))] == [25, 1]


@pytest.mark.parametrize('cols', [5, 10])
def test_old_sheet_gets_date_columns_once(cols):
    storage = make_storage([SHOP_HEADERS, ['Rope', 1, 'gp', 'For climbing', 5]], cols)
    for _ in range(2):
        storage._ensure_shop_date_headers(storage.shop_sheet.rows[0])
    assert storage.shop_sheet.rows[0] == SHOP_HEADERS + SHOP_DATE_HEADERS
    assert len(storage.shop_sheet.rows) == 2
    assert on_sale(storage.get_shop_items()[0])


def test_stock_updates_the_right_row_past_hidden_items():
    storage = make_storage([SHOP_HEADERS + SHOP_DATE_HEADERS,
                            ['Old', 1, 'gp', 'x', 5, '', '2020-01-01'],
                            ['Rope', 1, 'gp', 'x', 5, '', '']])
    assert [i['name'] for i in items_on_sale(storage.get_shop_items())] == ['Rope']
    storage.update_item_stock('Rope', 4)
    assert [r[4] for r in storage.shop_sheet.rows[1:]] == [5, 4]


def interaction():
    return SimpleNamespace(user=SimpleNamespace(id=1, display_name='A'),
                           response=SimpleNamespace(send_message=AsyncMock()),
                           followup=SimpleNamespace(send=AsyncMock()))


def test_shop_and_buy_commands(monkeypatch):
    rows = [[f'Item {n}', 1, 'gp', 'x', 5, '', ''] for n in range(26)]
    rows += [['Early', 1, 'gp', 'x', 5, '2027-01-07', ''], ['Tea', 2, 'gp', 'x', 5, '', '2027-01-06']]
    storage = make_storage([SHOP_HEADERS + SHOP_DATE_HEADERS] + rows)
    storage.get_or_create_player = lambda *_: {'copper': 1000, 'inventory': []}
    bought = []
    storage.update_player = lambda pid, player, **kw: bought.append(kw)
    monkeypatch.setattr(merchant_bot, 'storage', storage)
    monkeypatch.setattr(shop_rules, 'today_uk', lambda: date(2026, 12, 24))

    shop = interaction()
    asyncio.run(merchant_bot.shop.callback(shop))
    first = shop.response.send_message.call_args.kwargs['embed']
    second = shop.followup.send.call_args.kwargs['embed']
    names = [f.name for f in first.fields + second.fields]
    assert len(first.fields) == 25 and len(names) == 27
    assert not any('Early' in n for n in names)
    assert 'Until 6 January' in second.fields[-1].value

    early = interaction()
    asyncio.run(merchant_bot.buy.callback(early, 'Early', 1))
    assert not bought and 'not available' in early.response.send_message.call_args.args[0]

    asyncio.run(merchant_bot.buy.callback(interaction(), 'tea', 1))
    assert bought == [{'inventory': ['Tea'], 'copper': 800}]
    assert storage.shop_sheet.rows[-1][4] == 4


def test_empty_shop(monkeypatch):
    monkeypatch.setattr(merchant_bot, 'storage', make_storage([SHOP_HEADERS]))
    shop = interaction()
    asyncio.run(merchant_bot.shop.callback(shop))
    assert 'empty' in shop.response.send_message.call_args.kwargs['embed'].description


def test_add_item_with_dates(monkeypatch):
    storage = make_storage([SHOP_HEADERS + SHOP_DATE_HEADERS])
    monkeypatch.setattr(merchant_bot, 'storage', storage)
    add = merchant_bot.add_item.callback
    asyncio.run(add(interaction(), 'Tea', 2, 'gp', 'x', 5, '2026-12-24', '2027-01-06'))
    asyncio.run(add(interaction(), 'Bad', 2, 'gp', 'x', 5, 'soon', ''))
    asyncio.run(add(interaction(), 'Backwards', 2, 'gp', 'x', 5, '2027-01-06', '2026-12-24'))
    assert storage.shop_sheet.rows[1:] == [['Tea', 2, 'gp', 'x', 5, '2026-12-24', '2027-01-06']]
