"""Panel users: no secrets in state, read-modify-write EDIT_USER, services."""

import asyncio
from functools import partial
from unittest.mock import AsyncMock, MagicMock

import pytest

from custom_components.spc_flexc.coordinator import SpcFlexCCoordinator
from custom_components.spc_flexc.flexc.users import (
    apply_user_changes,
    build_add_user_command,
    build_delete_user_command,
    build_edit_user_command,
    parse_user_records,
    public_user,
)
from custom_components.spc_flexc.models import SpcState
from custom_components.spc_flexc.sensor import SpcUsersSensor

# Field set of a real SPC4300 (3.14.1) record; values are placeholders.
RECORD = (
    '<USER_CONFIG USER_ID="{id}" GID="0" NAME="{name}" PIN="1A2B3C4D" CARD_NO="{card}" '
    'CARD_ATTRIB="00" USER_ATTRIB="0" START_DATE="0" END_DATE="0" LANGUAGE="7" '
    'USER_PROFILE_1="1" USER_PROFILE_2="2" USER_PROFILE_3="0" USER_PROFILE_4="0" '
    'USER_PROFILE_5="0" WEBPASS_DATA="SECRETWEB" />'
)
REPLY = (
    '<FLEXML_REPLY VER="1.0"><REPLY_GET_USER_CONFIG RESULT="0" CMD_RESULT="OK">'
    + RECORD.format(id=7, name="Guest", card="00012345")
    + RECORD.format(id=8, name="Child", card="")
    + "</REPLY_GET_USER_CONFIG></FLEXML_REPLY>"
)
# PIN and web password stay hidden; card numbers are shown (owner 2026-11-11).
SECRETS = ("1A2B3C4D", "SECRETWEB")


def test_public_user_has_no_secrets() -> None:
    records = parse_user_records(REPLY)
    users = [public_user(record) for record in records]
    assert users[0].name == "Guest"
    assert users[0].profiles == (1, 2)
    assert users[0].has_card is True
    assert users[1].has_card is False
    assert "PIN" not in users[0].raw_fields
    assert users[0].card_number == "12345"
    assert users[1].card_number is None
    assert not any(secret in repr(users) for secret in SECRETS)


def test_edit_user_keeps_secrets_unchanged_and_drops_web_password() -> None:
    record = parse_user_records(REPLY)[0]
    updated = apply_user_changes(record, name="Guest 2", profiles=[3])
    command = build_edit_user_command(updated, "u", "p")
    assert '<CMD_EDIT_USER USER_ID="7"' in command
    assert 'NAME="Guest 2"' in command
    assert 'USER_PROFILE_1="3"' in command and 'USER_PROFILE_2="0"' in command
    assert 'PIN="1A2B3C4D"' in command
    assert 'CARD_NO="00012345"' in command
    assert "WEBPASS_DATA" not in command
    assert record["NAME"] == "Guest"


def test_apply_user_changes_validation() -> None:
    record = parse_user_records(REPLY)[0]
    with pytest.raises(ValueError):
        apply_user_changes(record, name="")
    with pytest.raises(ValueError):
        apply_user_changes(record, name="x" * 17)
    with pytest.raises(ValueError):
        apply_user_changes(record, profiles=[1, 2, 3, 4, 5, 6])
    dates = apply_user_changes(record, start_date="01012027", end_date="31012027")
    assert (dates["START_DATE"], dates["END_DATE"]) == ("01012027", "31012027")


def test_add_and_delete_user_commands() -> None:
    add = build_add_user_command(20, "Guest", [6], "12345639", "u", "p")
    assert '<CMD_ADD_USER USER_ID="20" NAME="Guest" PIN="12345639" CARD_NO="0"' in add
    assert 'LANGUAGE="255"' in add and 'USER_PROFILE_1="6"' in add
    assert "GID" not in add and "WEBPASS_DATA" not in add
    assert '<CMD_DELETE_USER USER_ID="20" />' in build_delete_user_command(20, "u", "p")


def _coordinator() -> MagicMock:
    coordinator = MagicMock(spec=SpcFlexCCoordinator)
    coordinator._client_operation_lock = asyncio.Lock()
    coordinator.client = MagicMock()
    coordinator.client.command_username = "u"
    coordinator.client.command_password = "p"
    coordinator.client.async_ensure_connected = AsyncMock()
    coordinator.state = SpcState()
    coordinator._async_read_users_locked = AsyncMock()
    coordinator._async_save_config_locked = AsyncMock()
    coordinator._pin_keys = {}
    coordinator._store_pin_keys = MagicMock()
    # The panel's PIN check (a login as the user); "right" unless a test says.
    coordinator._async_panel_check_pin_locked = AsyncMock(return_value="right")
    coordinator._async_require_pin_locked = partial(
        SpcFlexCCoordinator._async_require_pin_locked, coordinator
    )
    coordinator._async_check_new_pin_locked = partial(
        SpcFlexCCoordinator._async_check_new_pin_locked, coordinator
    )
    coordinator._check_pin_length = partial(
        SpcFlexCCoordinator._check_pin_length, coordinator
    )
    return coordinator


@pytest.mark.asyncio
async def test_edit_user_reads_record_then_sends_once() -> None:
    coordinator = _coordinator()
    coordinator._async_read_user_record_locked = AsyncMock(
        return_value=parse_user_records(REPLY)[0]
    )
    coordinator.client.async_send_flexml = AsyncMock(
        return_value='<FLEXML_REPLY VER="1.0"><REPLY_EDIT_USER RESULT="0" CMD_RESULT="OK"/></FLEXML_REPLY>'
    )
    await SpcFlexCCoordinator.async_edit_user(coordinator, 7, profiles=[1])
    coordinator._async_read_user_record_locked.assert_awaited_once_with(7)
    coordinator.client.async_send_flexml.assert_awaited_once()
    sent = coordinator.client.async_send_flexml.call_args.args[0]
    assert 'USER_PROFILE_1="1"' in sent and 'USER_PROFILE_2="0"' in sent
    coordinator._async_save_config_locked.assert_awaited_once()
    coordinator._async_read_users_locked.assert_awaited_once_with(force=True)


def test_users_sensor_has_no_secrets() -> None:
    coordinator = MagicMock()
    coordinator.entry.entry_id = "test"
    coordinator.entry.data = {"host": "192.0.2.1"}
    users = {u.user_id: u for u in map(public_user, parse_user_records(REPLY))}
    coordinator.data = SpcState(users=users)
    sensor = SpcUsersSensor(coordinator)
    assert sensor.native_value == 2
    attrs = sensor.extra_state_attributes
    assert attrs["users"][0]["name"] == "Guest"
    assert not any(secret in repr(attrs) for secret in SECRETS)
    # Names and card numbers stay out of Home Assistant's history.
    assert {"users", "pin_managed_numbers"} <= SpcUsersSensor._unrecorded_attributes


@pytest.mark.asyncio
async def test_save_config_is_sent_and_checked() -> None:
    coordinator = _coordinator()
    coordinator.client.async_send_flexml = AsyncMock(
        return_value='<FLEXML_REPLY VER="1.0"><REPLY_SAVE_CONFIG RESULT="0" CMD_RESULT="OK"/></FLEXML_REPLY>'
    )
    await SpcFlexCCoordinator._async_save_config_locked(coordinator)
    assert (
        "<CMD_SAVE_CONFIG />" in coordinator.client.async_send_flexml.call_args.args[0]
    )


@pytest.mark.asyncio
async def test_add_user_saves_config() -> None:
    coordinator = _coordinator()
    coordinator.client.async_send_flexml = AsyncMock(
        return_value='<FLEXML_REPLY VER="1.0"><REPLY_ADD_USER RESULT="0" CMD_RESULT="OK"/></FLEXML_REPLY>'
    )
    await SpcFlexCCoordinator._async_send_panel_command(
        coordinator, "<cmd/>", "ADD_USER", save=True
    )
    coordinator._async_save_config_locked.assert_awaited_once()


def test_recode_pin_uses_the_users_key() -> None:
    from custom_components.spc_flexc.flexc.users import recode_pin

    # Made-up key 5A5A1234: PIN 0000 is stored as the key, 1357 as key ^ 0x54D.
    assert recode_pin("5A5A1234", "0000", "1357") == "5A5A1779"
    assert recode_pin("5A5A1779", "1357", "0000") == "5A5A1234"
    with pytest.raises(ValueError):
        recode_pin("5A5A1234", "12", "1357")


@pytest.mark.asyncio
async def test_set_pin_edits_saves_and_reads_back() -> None:
    coordinator = _coordinator()
    record = parse_user_records(REPLY)[0] | {"PIN": "5A5A1234"}
    coordinator._async_read_user_record_locked = AsyncMock(
        side_effect=[dict(record), record | {"PIN": "5A5A1779"}]
    )
    coordinator.client.async_send_flexml = AsyncMock(
        return_value='<FLEXML_REPLY VER="1.0"><REPLY_EDIT_USER RESULT="0" CMD_RESULT="OK"/></FLEXML_REPLY>'
    )
    await SpcFlexCCoordinator.async_set_pin(coordinator, 7, "1357", "0000")
    sent = coordinator.client.async_send_flexml.call_args.args[0]
    assert 'PIN="5A5A1779"' in sent and "WEBPASS_DATA" not in sent
    coordinator._async_save_config_locked.assert_awaited_once()


@pytest.mark.asyncio
async def test_set_pin_fails_when_read_back_differs() -> None:
    from custom_components.spc_flexc.flexc.flexml import FlexMLError

    coordinator = _coordinator()
    record = parse_user_records(REPLY)[0] | {"PIN": "5A5A1234"}
    coordinator._async_read_user_record_locked = AsyncMock(
        side_effect=[dict(record), dict(record)]
    )
    coordinator.client.async_send_flexml = AsyncMock(
        return_value='<FLEXML_REPLY VER="1.0"><REPLY_EDIT_USER RESULT="0" CMD_RESULT="OK"/></FLEXML_REPLY>'
    )
    with pytest.raises(FlexMLError):
        await SpcFlexCCoordinator.async_set_pin(coordinator, 7, "1357", "0000")


def test_pin_key_and_encode() -> None:
    from custom_components.spc_flexc.flexc.users import encode_pin, pin_key

    assert pin_key("12345639", "0065") == "12345678"
    assert encode_pin("12345678", "0065") == "12345639"


EDIT_OK = '<FLEXML_REPLY VER="1.0"><REPLY_EDIT_USER RESULT="0" CMD_RESULT="OK"/></FLEXML_REPLY>'
EDIT_59 = (
    '<FLEXML_REPLY VER="1.0"><REPLY_EDIT_USER RESULT="59" CMD_RESULT="ERROR"/>'
    "</FLEXML_REPLY>"
)
# User 7 with the made-up key 5A5A1234 and the PIN 1357 stored (5A5A1779).
KEY = "5A5A1234"


def _pin_coordinator(stored: str = "5A5A1779") -> MagicMock:
    coordinator = _coordinator()
    record = parse_user_records(REPLY)[0] | {"PIN": stored}
    coordinator._async_read_user_record_locked = AsyncMock(
        side_effect=[dict(record), record | {"PIN": "5A5A1230"}]
    )
    coordinator.client.async_send_flexml = AsyncMock(return_value=EDIT_OK)
    return coordinator


@pytest.mark.asyncio
async def test_allowing_pin_change_without_current_pin_needs_the_panels_ok() -> None:
    from custom_components.spc_flexc.coordinator import RefusedValueError

    for result, translation_key in (
        ("wrong", "current_pin_wrong"),
        ("not_valid_now", "pin_check_not_valid_now"),
        ("unknown", "pin_check_failed"),
    ):
        coordinator = _pin_coordinator()
        coordinator._async_panel_check_pin_locked = AsyncMock(return_value=result)
        with pytest.raises(RefusedValueError) as err:
            await SpcFlexCCoordinator.async_enable_pin_management(
                coordinator, 7, "1357"
            )
        assert err.value.translation_key == translation_key
        assert err.value.placeholders == {"user_id": "7"}
        assert coordinator._pin_keys == {}
    coordinator = _pin_coordinator()
    await SpcFlexCCoordinator.async_enable_pin_management(coordinator, 7, "1357")
    assert coordinator._pin_keys == {7: {"key": KEY}}
    assert SpcFlexCCoordinator.pin_management(coordinator, 7) is True
    assert SpcFlexCCoordinator.pin_managed_numbers(coordinator) == [7]
    await SpcFlexCCoordinator.async_disable_pin_management(coordinator, 7)
    assert SpcFlexCCoordinator.pin_management(coordinator, 7) is False


@pytest.mark.asyncio
async def test_set_pin_with_the_stored_key_needs_no_current_pin() -> None:
    coordinator = _pin_coordinator()
    coordinator._pin_keys[7] = {"key": KEY}
    await SpcFlexCCoordinator.async_set_pin(coordinator, 7, "0004")
    assert 'PIN="5A5A1230"' in coordinator.client.async_send_flexml.call_args.args[0]
    # The new PIN must log in afterwards.
    assert coordinator._async_panel_check_pin_locked.await_args.args[1] == "0004"


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("result", "translation_key"),
    [
        ("wrong", "current_pin_wrong"),
        ("not_valid_now", "pin_check_not_valid_now"),
        ("unknown", "pin_check_failed"),
    ],
)
async def test_current_pin_must_be_accepted_by_the_panel(
    result: str, translation_key: str
) -> None:
    from custom_components.spc_flexc.coordinator import RefusedValueError

    coordinator = _pin_coordinator()
    coordinator._async_panel_check_pin_locked = AsyncMock(return_value=result)
    with pytest.raises(RefusedValueError) as err:
        await SpcFlexCCoordinator.async_set_pin(coordinator, 7, "0004", "1358")
    assert err.value.translation_key == translation_key
    assert "1358" not in str(err.value) and "0004" not in str(err.value)
    coordinator.client.async_send_flexml.assert_not_awaited()


@pytest.mark.asyncio
async def test_current_pin_accepted_by_the_panel_sets_the_new_pin() -> None:
    coordinator = _pin_coordinator()
    await SpcFlexCCoordinator.async_set_pin(coordinator, 7, "0004", "1357")
    assert 'PIN="5A5A1230"' in coordinator.client.async_send_flexml.call_args.args[0]
    assert coordinator._pin_keys == {}  # nothing stored unless asked


@pytest.mark.asyncio
async def test_set_pin_without_key_or_current_pin_is_refused() -> None:
    from custom_components.spc_flexc.coordinator import RefusedValueError

    coordinator = _pin_coordinator()
    with pytest.raises(RefusedValueError) as err:
        await SpcFlexCCoordinator.async_set_pin(coordinator, 7, "0004")
    assert err.value.translation_key == "current_pin_needed"
    coordinator.client.async_send_flexml.assert_not_awaited()


@pytest.mark.asyncio
async def test_new_pin_refused_at_login_is_reported() -> None:
    from custom_components.spc_flexc.coordinator import RefusedValueError

    coordinator = _pin_coordinator()
    coordinator._pin_keys[7] = {"key": KEY}
    coordinator._async_panel_check_pin_locked = AsyncMock(return_value="wrong")
    with pytest.raises(RefusedValueError) as err:
        await SpcFlexCCoordinator.async_set_pin(coordinator, 7, "0004")
    assert err.value.translation_key == "new_pin_not_accepted"
    coordinator._async_save_config_locked.assert_awaited_once()
    coordinator._async_read_users_locked.assert_awaited_once()


@pytest.mark.asyncio
async def test_new_pin_of_a_user_not_valid_now_is_set_unchecked() -> None:
    coordinator = _pin_coordinator()
    coordinator._pin_keys[7] = {"key": KEY}
    coordinator._async_panel_check_pin_locked = AsyncMock(return_value="not_valid_now")
    await SpcFlexCCoordinator.async_set_pin(coordinator, 7, "0004")
    assert 'PIN="5A5A1230"' in coordinator.client.async_send_flexml.call_args.args[0]


@pytest.mark.asyncio
@pytest.mark.parametrize("pin", ["13579", "1357913"])
async def test_pin_of_another_length_than_the_panel_setting_is_refused(
    pin: str,
) -> None:
    from custom_components.spc_flexc.coordinator import RefusedValueError

    coordinator = _pin_coordinator()
    coordinator.state.intruder_config = {"pin": "4"}
    coordinator._pin_keys[7] = {"key": KEY}
    with pytest.raises(RefusedValueError) as err:
        await SpcFlexCCoordinator.async_set_pin(coordinator, 7, pin)
    assert err.value.translation_key == "pin_length"
    assert err.value.placeholders == {"length": "4"}
    coordinator._async_send_panel_command = AsyncMock()
    with pytest.raises(RefusedValueError):
        await SpcFlexCCoordinator.async_add_user(coordinator, 7, "Guest", [6], pin)
    coordinator.client.async_send_flexml.assert_not_awaited()
    coordinator._async_send_panel_command.assert_not_awaited()


@pytest.mark.asyncio
async def test_pin_length_unknown_is_sent_as_given() -> None:
    from custom_components.spc_flexc.flexc.users import encode_pin

    coordinator = _pin_coordinator()
    coordinator._pin_keys[7] = {"key": KEY}
    coordinator._async_read_user_record_locked = AsyncMock(
        side_effect=[
            parse_user_records(REPLY)[0],
            {"PIN": encode_pin(KEY, "77777"), "NAME": "Guest", "USER_ID": "7"},
        ]
    )
    await SpcFlexCCoordinator.async_set_pin(coordinator, 7, "77777")
    sent = coordinator.client.async_send_flexml.call_args.args[0]
    assert f'PIN="{encode_pin(KEY, "77777")}"' in sent


@pytest.mark.asyncio
async def test_add_user_needs_a_stored_key_and_a_pin_that_logs_in() -> None:
    from custom_components.spc_flexc.coordinator import RefusedValueError

    coordinator = _coordinator()
    with pytest.raises(ValueError):
        await SpcFlexCCoordinator.async_add_user(coordinator, 65, "Guest", [6], "0065")
    coordinator._pin_keys[65] = {"key": "12345678"}
    coordinator._async_send_panel_command = AsyncMock()
    coordinator._async_read_user_record_locked = AsyncMock(
        return_value=parse_user_records(REPLY)[0]
    )
    await SpcFlexCCoordinator.async_add_user(coordinator, 65, "Guest", [6], "0065")
    command = coordinator._async_send_panel_command.call_args.args[0]
    assert 'PIN="12345639"' in command
    assert coordinator._async_send_panel_command.call_args.kwargs == {"save": True}
    coordinator._async_panel_check_pin_locked = AsyncMock(return_value="wrong")
    with pytest.raises(RefusedValueError) as err:
        await SpcFlexCCoordinator.async_add_user(coordinator, 65, "Guest", [6], "0065")
    assert err.value.translation_key == "new_pin_not_accepted"


@pytest.mark.asyncio
async def test_result_59_on_edit_user_is_invalid_pin_and_not_saved() -> None:
    from custom_components.spc_flexc.coordinator import RefusedValueError

    coordinator = _pin_coordinator()
    coordinator._pin_keys[7] = {"key": KEY}
    coordinator.client.async_send_flexml = AsyncMock(return_value=EDIT_59)
    with pytest.raises(RefusedValueError) as err:
        await SpcFlexCCoordinator.async_set_pin(coordinator, 7, "0004")
    assert err.value.translation_key == "invalid_pin"
    coordinator._async_save_config_locked.assert_not_awaited()


@pytest.mark.asyncio
async def test_result_59_on_add_user_is_invalid_pin_other_codes_pass() -> None:
    from custom_components.spc_flexc.coordinator import RefusedValueError
    from custom_components.spc_flexc.flexc.flexml import FlexMLReplyError

    coordinator = _coordinator()
    coordinator._pin_keys[95] = {"key": "12345678"}
    coordinator._async_send_panel_command = AsyncMock(
        side_effect=FlexMLReplyError("REPLY_ADD_USER failed", code="59")
    )
    with pytest.raises(RefusedValueError) as err:
        await SpcFlexCCoordinator.async_add_user(coordinator, 95, "Guest", [6], "0065")
    assert err.value.translation_key == "invalid_pin"
    coordinator._async_send_panel_command = AsyncMock(
        side_effect=FlexMLReplyError("REPLY_ADD_USER failed", code="50")
    )
    with pytest.raises(FlexMLReplyError) as other:
        await SpcFlexCCoordinator.async_add_user(coordinator, 95, "Guest", [6], "0065")
    assert not isinstance(other.value, RefusedValueError)


@pytest.mark.asyncio
async def test_unchecked_keys_stored_before_are_dropped() -> None:
    coordinator = _coordinator()
    coordinator._pin_key_store = MagicMock()
    coordinator._pin_key_store.async_load = AsyncMock(
        return_value={
            "5": {"key": "11111111", "confirmed": False, "pending": False},
            "15": {"key": "22222222", "confirmed": True, "pending": False},
            "16": {"key": "33333333"},
        }
    )
    await SpcFlexCCoordinator.async_restore_pin_keys(coordinator)
    assert coordinator._pin_keys == {15: {"key": "22222222"}, 16: {"key": "33333333"}}
    coordinator._store_pin_keys.assert_called_once()


VERIFY_65 = (
    '<FLEXML_REPLY VER="1.0"><REPLY_VERIFY_USER_ON_PANEL RESULT="65" '
    'CMD_RESULT="ERROR"/></FLEXML_REPLY>'
)
VERIFY_54 = (
    '<FLEXML_REPLY VER="1.0"><REPLY_VERIFY_USER_ON_PANEL RESULT="54" '
    'CMD_RESULT="ERROR"/></FLEXML_REPLY>'
)
VERIFY_OK = (
    '<FLEXML_REPLY VER="1.0"><REPLY_VERIFY_USER_ON_PANEL RESULT="0" '
    'CMD_RESULT="OK"><VERIFY_USER USER_ID="7" ENGINEER="0"/>'
    "</REPLY_VERIFY_USER_ON_PANEL></FLEXML_REPLY>"
)
VERIFY_17 = (
    '<FLEXML_REPLY VER="1.0"><REPLY_VERIFY_USER_ON_PANEL RESULT="17" '
    'CMD_RESULT="ERROR"/></FLEXML_REPLY>'
)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("reply", "start", "end", "expected"),
    [
        (VERIFY_65, "0", "0", "right"),  # profile without FlexC right
        (VERIFY_OK, "0", "0", "right"),  # profile with FlexC right
        (VERIFY_54, "0", "0", "wrong"),
        (VERIFY_17, "0", "0", "unknown"),
        (VERIFY_54, "1", "2", "not_valid_now"),  # expired
        (VERIFY_54, "99999", "0", "not_valid_now"),  # not valid yet
    ],
)
async def test_panel_checks_a_pin_by_logging_in_as_the_user(
    reply: str, start: str, end: str, expected: str
) -> None:
    coordinator = _coordinator()
    coordinator.client.async_send_flexml = AsyncMock(return_value=reply)
    record = parse_user_records(REPLY)[0] | {"START_DATE": start, "END_DATE": end}
    result = await SpcFlexCCoordinator._async_panel_check_pin_locked(
        coordinator, record, "1357"
    )
    assert result == expected
    if start == "0":
        sent = coordinator.client.async_send_flexml.call_args.args[0]
        assert 'PANEL_USERNAME="Guest"' in sent
        assert "CMD_VERIFY_USER_ON_PANEL" in sent
    else:
        coordinator.client.async_send_flexml.assert_not_awaited()


def test_refused_pin_becomes_a_translated_validation_error() -> None:
    from homeassistant.exceptions import ServiceValidationError

    from custom_components.spc_flexc.coordinator import RefusedValueError
    from custom_components.spc_flexc.services import _refused_value

    error = _refused_value(RefusedValueError("pin_length", {"length": "4"}))
    assert isinstance(error, ServiceValidationError)
    assert error.translation_key == "pin_length"
    assert error.translation_placeholders == {"length": "4"}


@pytest.mark.asyncio
async def test_result_60_on_edit_user_is_duplicate_card_and_not_saved() -> None:
    from custom_components.spc_flexc.coordinator import RefusedValueError

    # The panel itself refuses a card number another user has (RESULT 60,
    # checked 2026-12-07); the integration only words it.
    coordinator = _coordinator()
    coordinator._async_read_user_record_locked = AsyncMock(
        return_value=parse_user_records(REPLY)[1]
    )
    coordinator.client.async_send_flexml = AsyncMock(
        return_value='<FLEXML_REPLY VER="1.0"><REPLY_EDIT_USER RESULT="60" '
        'CMD_RESULT="ERROR"/></FLEXML_REPLY>'
    )
    with pytest.raises(RefusedValueError) as err:
        await SpcFlexCCoordinator.async_edit_user(coordinator, 8, card_number="12345")
    assert err.value.translation_key == "duplicate_card"
    assert "12345" not in str(err.value)
    coordinator._async_save_config_locked.assert_not_awaited()
