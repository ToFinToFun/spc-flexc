"""Validity dates: day numbers, 1 January 2000 = 1 (checked on an SPC4300)."""

from datetime import date

import pytest

from custom_components.spc_flexc.flexc.users import (
    build_add_user_command,
    spc_date,
    spc_day,
    validity_dates,
)


def test_day_numbers_read_on_the_panel() -> None:
    assert spc_day(date(2026, 12, 1)) == "9832"
    assert spc_day(date(2026, 12, 24)) == "9855"
    assert spc_date("9832") == date(2026, 12, 1)
    assert spc_date("0") is None
    assert spc_date(None) is None


def test_validity_period_needs_both_dates_in_order() -> None:
    assert validity_dates(None, None) == ("0", "0")
    assert validity_dates(date(2026, 12, 1), date(2026, 12, 24)) == ("9832", "9855")
    with pytest.raises(ValueError):
        validity_dates(date(2026, 12, 1), None)
    with pytest.raises(ValueError):
        validity_dates(date(2026, 12, 24), date(2026, 12, 1))


def test_add_user_carries_the_dates() -> None:
    command = build_add_user_command(
        97, "Guest", [1], "00000000", "u", "p", "9832", "9855"
    )
    assert 'START_DATE="9832"' in command
    assert 'END_DATE="9855"' in command


def test_card_options_bits_from_the_web_page() -> None:
    from custom_components.spc_flexc.flexc.users import card_attrib_with, card_flags

    assert card_flags("40") == ["card_blocked"]
    assert card_flags("02") == ["extended_time"]
    assert card_flags("3C") == ["pin_bypass", "priority", "escort", "custodian"]
    assert card_attrib_with("00", {"card_blocked": True}) == "40"
    assert card_attrib_with("42", {"card_blocked": False}) == "02"


def test_card_number_and_language_in_the_record() -> None:
    from custom_components.spc_flexc.flexc.users import apply_user_changes

    record = {"USER_ID": "95", "CARD_NO": "0", "CARD_ATTRIB": "00", "LANGUAGE": "255"}
    updated = apply_user_changes(
        record, card_number="12345", card_options={"pin_bypass": True}, language=7
    )
    assert updated["CARD_NO"] == "12345"
    assert updated["CARD_ATTRIB"] == "04"
    assert updated["LANGUAGE"] == "7"
    with pytest.raises(ValueError):
        apply_user_changes(record, card_number="99999999999")


def test_unknown_cards_newest_first_and_assign_by_index() -> None:
    from custom_components.spc_flexc.flexc.users import (
        parse_unknown_cards,
        unknown_card_number,
    )

    reply = (
        '<FLEXML_REPLY VER="1.0"><REPLY_GET_UNKNOWN_CARDS RESULT="0" CMD_RESULT="OK">'
        '<UNKNOWN_CARD DOOR_ID="3" CARD_NO="111" LAST_PRESENTED="09/11/2026 18:24" />'
        '<UNKNOWN_CARD DOOR_ID="1" CARD_NO="222" LAST_PRESENTED="10/11/2026 17:39" />'
        "</REPLY_GET_UNKNOWN_CARDS></FLEXML_REPLY>"
    )
    cards = parse_unknown_cards(reply)
    assert [c["door_id"] for c in cards] == ["1", "3"]
    assert cards[0]["card_no"] == "222"
    assert cards[0]["index"] == "1"
    assert unknown_card_number(reply, 1) == "222"
    with pytest.raises(ValueError):
        unknown_card_number(reply, 3)


_TWO_CARDS = (
    '<FLEXML_REPLY VER="1.0"><REPLY_GET_UNKNOWN_CARDS RESULT="0" CMD_RESULT="OK">'
    '<UNKNOWN_CARD DOOR_ID="3" CARD_NO="111" LAST_PRESENTED="09/11/2026 18:24" />'
    '<UNKNOWN_CARD DOOR_ID="1" CARD_NO="222" LAST_PRESENTED="10/11/2026 17:39" />'
    "</REPLY_GET_UNKNOWN_CARDS></FLEXML_REPLY>"
)


def _card_coordinator(shown_reply: str, fresh_reply: str):
    import asyncio
    from types import MethodType
    from unittest.mock import AsyncMock, MagicMock

    from custom_components.spc_flexc.coordinator import SpcFlexCCoordinator
    from custom_components.spc_flexc.flexc.users import parse_unknown_cards

    coordinator = MagicMock()
    coordinator._client_operation_lock = asyncio.Lock()
    coordinator.client.async_ensure_connected = AsyncMock()
    coordinator.client.async_send_flexml = AsyncMock(return_value=fresh_reply)
    coordinator.state.unknown_cards = parse_unknown_cards(shown_reply)
    coordinator.async_edit_user = AsyncMock()
    coordinator.async_assign_unknown_card = MethodType(
        SpcFlexCCoordinator.async_assign_unknown_card, coordinator
    )
    return coordinator


@pytest.mark.asyncio
async def test_unknown_card_assigned_when_the_list_is_as_shown() -> None:
    coordinator = _card_coordinator(_TWO_CARDS, _TWO_CARDS)
    await coordinator.async_assign_unknown_card(95, 2)
    coordinator.async_edit_user.assert_awaited_once_with(95, card_number="111")


@pytest.mark.asyncio
async def test_unknown_card_refused_when_a_new_card_moved_the_list() -> None:
    from custom_components.spc_flexc.coordinator import RefusedValueError

    moved = _TWO_CARDS.replace(
        "</REPLY_GET",
        '<UNKNOWN_CARD DOOR_ID="2" CARD_NO="333" LAST_PRESENTED="11/11/2026 08:00" />'
        "</REPLY_GET",
    )
    coordinator = _card_coordinator(_TWO_CARDS, moved)
    with pytest.raises(RefusedValueError) as err:
        await coordinator.async_assign_unknown_card(95, 1)
    assert err.value.translation_key == "unknown_cards_changed"
    coordinator.async_edit_user.assert_not_awaited()
    # The new list is shown, so the next try picks from what is shown.
    assert coordinator.state.unknown_cards[0]["card_no"] == "333"
    coordinator.async_set_updated_data.assert_called_once()
    await coordinator.async_assign_unknown_card(95, 1)
    coordinator.async_edit_user.assert_awaited_once_with(95, card_number="333")


@pytest.mark.asyncio
async def test_unknown_card_refused_when_nothing_was_shown() -> None:
    from custom_components.spc_flexc.coordinator import RefusedValueError

    coordinator = _card_coordinator(_TWO_CARDS, _TWO_CARDS)
    coordinator.state.unknown_cards = []
    with pytest.raises(RefusedValueError):
        await coordinator.async_assign_unknown_card(95, 1)
    coordinator.async_edit_user.assert_not_awaited()


def test_unknown_cards_sensor_shows_the_time_to_the_second() -> None:
    from types import SimpleNamespace

    from custom_components.spc_flexc.flexc.users import parse_unknown_cards
    from custom_components.spc_flexc.sensor import SpcUnknownCardsSensor

    reply = _TWO_CARDS.replace(
        'LAST_PRESENTED="09/11/2026 18:24"',
        'LAST_PRESENTED="09/11/2026 18:24" LAST_PRESENTED_TS14="18245009112026"',
    )
    sensor = SpcUnknownCardsSensor.__new__(SpcUnknownCardsSensor)
    sensor.coordinator = SimpleNamespace(
        data=SimpleNamespace(doors={}, unknown_cards=parse_unknown_cards(reply))
    )
    cards = sensor.extra_state_attributes["cards"]
    assert {c["last_presented"]: c["last_presented_seconds"] for c in cards}[
        "09/11/2026 18:24"
    ] == "09/11/2026 18:24:50"


_SAME_MINUTE = (
    '<FLEXML_REPLY VER="1.0"><REPLY_GET_UNKNOWN_CARDS RESULT="0" CMD_RESULT="OK">'
    '<UNKNOWN_CARD DOOR_ID="3" CARD_NO="111" LAST_PRESENTED="09/11/2026 18:24"'
    ' LAST_PRESENTED_TS14="18245009112026" />'
    '<UNKNOWN_CARD DOOR_ID="1" CARD_NO="222" LAST_PRESENTED="09/11/2026 18:24"'
    ' LAST_PRESENTED_TS14="18241009112026" />'
    "</REPLY_GET_UNKNOWN_CARDS></FLEXML_REPLY>"
)


@pytest.mark.asyncio
async def test_unknown_card_given_by_its_time_to_the_second() -> None:
    coordinator = _card_coordinator(_SAME_MINUTE, _SAME_MINUTE)
    await coordinator.async_assign_unknown_card(95, 1, "09/11/2026 18:24:10")
    coordinator.async_edit_user.assert_awaited_once_with(95, card_number="222")


@pytest.mark.asyncio
async def test_unknown_card_presented_again_or_mistyped_shows_the_new_list() -> None:
    from custom_components.spc_flexc.coordinator import RefusedValueError

    moved = _SAME_MINUTE.replace("18241009112026", "08000011112026")
    coordinator = _card_coordinator(_SAME_MINUTE, moved)
    for time in ("09/11/2026 18:24:10", "09/11/2026 18:24", "01/01/2026 00:00:00"):
        with pytest.raises(RefusedValueError) as err:
            await coordinator.async_assign_unknown_card(95, 1, time)
        assert err.value.translation_key == "unknown_cards_changed"
    coordinator.async_edit_user.assert_not_awaited()
    assert coordinator.state.unknown_cards[1]["last_presented_seconds"] == (
        "11/11/2026 08:00:00"
    )


@pytest.mark.asyncio
async def test_unknown_card_same_second_refused() -> None:
    from custom_components.spc_flexc.coordinator import RefusedValueError

    same = _SAME_MINUTE.replace("18241009112026", "18245009112026")
    coordinator = _card_coordinator(same, same)
    with pytest.raises(RefusedValueError) as err:
        await coordinator.async_assign_unknown_card(95, 1, "09/11/2026 18:24:50")
    assert err.value.translation_key == "unknown_card_time_ambiguous"
    coordinator.async_edit_user.assert_not_awaited()
