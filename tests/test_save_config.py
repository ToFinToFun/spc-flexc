"""SAVE_CONFIG: checked against READ_CONFIG_HEADERS, repeated at once on failure."""

from unittest.mock import AsyncMock, MagicMock

import pytest

from custom_components.spc_flexc.coordinator import SpcFlexCCoordinator
from custom_components.spc_flexc.flexc.connection import FlexCError
from custom_components.spc_flexc.flexc.flexml import FlexMLError
from custom_components.spc_flexc.flexc.panel_control import parse_config_headers

SAVE_OK = (
    '<FLEXML_REPLY VER="1.0"><REPLY_SAVE_CONFIG RESULT="0" CMD_RESULT="OK">'
    "</REPLY_SAVE_CONFIG></FLEXML_REPLY>"
)
SAVE_REFUSED = (
    '<FLEXML_REPLY VER="1.0"><REPLY_SAVE_CONFIG RESULT="65" CMD_RESULT="ERROR">'
    "</REPLY_SAVE_CONFIG></FLEXML_REPLY>"
)
HEADERS_REFUSED = (
    '<FLEXML_REPLY VER="1.0"><REPLY_READ_CONFIG_HEADERS RESULT="65" '
    'CMD_RESULT="ERROR"></REPLY_READ_CONFIG_HEADERS></FLEXML_REPLY>'
)


def _headers(syscfg: int, users: int) -> str:
    """A READ_CONFIG_HEADERS reply in the shape of a real SPC4300 (3.14.1)."""
    return (
        '<FLEXML_REPLY VER="1.0"><REPLY_READ_CONFIG_HEADERS RESULT="0" '
        f'CMD_RESULT="OK"><CONFIG_HEADERS TIME_SYSCFG="{syscfg}" '
        f'CRC_SYSCFG="253734191" TIME_USERS="{users}" CRC_USERS="352092451"/>'
        "</REPLY_READ_CONFIG_HEADERS></FLEXML_REPLY>"
    )


def _coordinator(*replies: object) -> MagicMock:
    coordinator = MagicMock(spec=SpcFlexCCoordinator)
    coordinator.client = MagicMock()
    coordinator.client.command_username = "u"
    coordinator.client.command_password = "p"
    coordinator.client.async_send_flexml = AsyncMock(side_effect=list(replies))
    coordinator._async_read_config_headers_locked = lambda: (
        SpcFlexCCoordinator._async_read_config_headers_locked(coordinator)
    )
    return coordinator


def _sent(coordinator: MagicMock) -> list[str]:
    commands = []
    for call in coordinator.client.async_send_flexml.call_args_list:
        sent = call.args[0]
        commands.append("SAVE" if "CMD_SAVE_CONFIG" in sent else "HEADERS")
    return commands


def test_config_headers_are_the_save_times() -> None:
    assert parse_config_headers(_headers(848926326, 849903536)) == (
        "848926326",
        "849903536",
    )


def test_config_headers_refused_raise() -> None:
    with pytest.raises(FlexMLError):
        parse_config_headers(HEADERS_REFUSED)


@pytest.mark.asyncio
async def test_save_answered_ok_is_sent_once() -> None:
    coordinator = _coordinator(_headers(1, 2), SAVE_OK)
    await SpcFlexCCoordinator._async_save_config_locked(coordinator)
    assert _sent(coordinator) == ["HEADERS", "SAVE"]


@pytest.mark.asyncio
async def test_lost_reply_but_saved_is_not_repeated() -> None:
    coordinator = _coordinator(_headers(1, 2), FlexCError("timeout"), _headers(1, 3))
    await SpcFlexCCoordinator._async_save_config_locked(coordinator)
    assert _sent(coordinator) == ["HEADERS", "SAVE", "HEADERS"]


@pytest.mark.asyncio
async def test_failed_save_is_repeated_at_once() -> None:
    coordinator = _coordinator(
        _headers(1, 2), FlexCError("timeout"), _headers(1, 2), SAVE_OK
    )
    await SpcFlexCCoordinator._async_save_config_locked(coordinator)
    assert _sent(coordinator) == ["HEADERS", "SAVE", "HEADERS", "SAVE"]


@pytest.mark.asyncio
async def test_refused_save_is_repeated_once_then_reported() -> None:
    coordinator = _coordinator(
        _headers(1, 2), SAVE_REFUSED, _headers(1, 2), SAVE_REFUSED
    )
    with pytest.raises(FlexMLError, match="may not be saved"):
        await SpcFlexCCoordinator._async_save_config_locked(coordinator)
    assert _sent(coordinator) == ["HEADERS", "SAVE", "HEADERS", "SAVE"]


@pytest.mark.asyncio
async def test_without_headers_a_failed_save_is_still_repeated() -> None:
    # A Command Profile without READ_CONFIG_HEADERS: save as before.
    coordinator = _coordinator(HEADERS_REFUSED, FlexCError("timeout"), SAVE_OK)
    await SpcFlexCCoordinator._async_save_config_locked(coordinator)
    assert _sent(coordinator) == ["HEADERS", "SAVE", "SAVE"]


@pytest.mark.asyncio
async def test_two_failures_are_reported_with_the_restart_warning() -> None:
    coordinator = _coordinator(
        _headers(1, 2),
        FlexCError("timeout"),
        FlexCError("not connected"),
        FlexCError("not connected"),
    )
    with pytest.raises(FlexMLError, match="restarts within about a minute"):
        await SpcFlexCCoordinator._async_save_config_locked(coordinator)
