"""GET_WIRELESS_LOG is read per detector, by its radio ID."""

import re
from types import MethodType
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from custom_components.spc_flexc.const import (
    CONF_WIRELESS_RADIO_IDS,
    WIRELESS_LOG_INTERVAL,
)
from custom_components.spc_flexc.coordinator import SpcFlexCCoordinator
from custom_components.spc_flexc.flexc.logs import build_log_command
from custom_components.spc_flexc.models import SpcState

# Made-up radio IDs. The panel's first detector is FIRST.
FIRST, TAMPERED, SILENT, UNKNOWN = "1000001", "1000004", "1000003", "1999999"

# Each detector's own log, newest first: (time HHMMSSDDMMYYYY, status).
LOGS = {
    FIRST: [("144601131220", 0), ("141336131220", 2), ("131336131220", 0)],
    TAMPERED: [("145841131220", 1), ("142559131220", 1)],
    SILENT: [],
}


def _reply(lines: list[tuple[str, int]], radio_id: str) -> str:
    events = "".join(
        f'<WIRELESS_LOG_EVENT SENSOR_ID="{radio_id}" TIME="{time}26" '
        f'STATUS="{status}" BATTERY="0" SIGNAL="9" RECEIVER_ID="0" />'
        for time, status in lines
    )
    return (
        '<FLEXML_REPLY VER="1.0"><REPLY_GET_WIRELESS_LOG RESULT="0" '
        f'CMD_RESULT="OK">{events}</REPLY_GET_WIRELESS_LOG></FLEXML_REPLY>'
    )


async def _panel(command: str) -> str:
    """Like the SPC4300: an ID it does not know gets the first detector's log."""
    sensor_id = re.search(r'SENSOR_ID="(\d+)"', command).group(1)
    radio_id = sensor_id if sensor_id in LOGS else FIRST
    return _reply(LOGS[radio_id], radio_id)


def _coordinator(radio_ids: dict[str, str] | None = None) -> MagicMock:
    coordinator = MagicMock()
    coordinator.state = SpcState()
    coordinator.entry.options = (
        {CONF_WIRELESS_RADIO_IDS: radio_ids} if radio_ids is not None else {}
    )
    coordinator._wireless_unsupported = False
    coordinator._wireless_read_at = None
    coordinator.client.command_username = "u"
    coordinator.client.command_password = "p"
    coordinator.client.async_send_flexml = AsyncMock(side_effect=_panel)
    coordinator.client.async_ensure_connected = AsyncMock()
    coordinator._client_operation_lock = MagicMock()
    coordinator._client_operation_lock.__aenter__ = AsyncMock()
    coordinator._client_operation_lock.__aexit__ = AsyncMock(return_value=None)
    for name in (
        "_wireless_radio_ids",
        "_async_read_wireless_sensor_locked",
        "_async_read_wireless_locked",
        "async_read_log",
    ):
        setattr(
            coordinator,
            name,
            MethodType(getattr(SpcFlexCCoordinator, name), coordinator),
        )
    return coordinator


def _sent_ids(coordinator: MagicMock) -> list[str]:
    return [
        re.search(r'SENSOR_ID="(\d+)"', call.args[0]).group(1)
        for call in coordinator.client.async_send_flexml.await_args_list
    ]


def test_command_sends_the_radio_id() -> None:
    command = build_log_command("wireless", int(TAMPERED), "u", "p")
    assert f'<CMD_GET_WIRELESS_LOG SENSOR_ID="{TAMPERED}" />' in command
    assert '<CMD_GET_WIRELESS_LOG SENSOR_ID="1" />' in build_log_command(
        "wireless", None, "u", "p"
    )


@pytest.mark.asyncio
async def test_each_configured_detector_is_read_by_its_radio_id() -> None:
    coordinator = _coordinator({"31": FIRST, "36": TAMPERED, "39": SILENT})
    await coordinator._async_read_wireless_locked()

    assert _sent_ids(coordinator) == [FIRST, TAMPERED, SILENT]
    sensors = coordinator.state.wireless_sensors
    assert sensors[FIRST]["status_text"] == "ok"
    assert sensors[FIRST]["heard"] == 3
    assert sensors[FIRST]["last_seen"].startswith("2026-12-13T14:46:01")
    assert sensors[TAMPERED]["status"] == 1
    assert sensors[TAMPERED]["status_text"] == "tamper"
    assert sensors[TAMPERED]["heard"] == 2
    # Never heard: no line, so nothing is made up.
    assert sensors[SILENT] == {"heard": 0}
    assert coordinator.state.wireless_receiver is True


@pytest.mark.asyncio
async def test_an_unknown_radio_id_does_not_get_the_first_detectors_lines() -> None:
    coordinator = _coordinator({"33": UNKNOWN})
    await coordinator._async_read_wireless_locked()

    assert coordinator.state.wireless_sensors == {UNKNOWN: {"heard": 0}}


@pytest.mark.asyncio
async def test_without_radio_ids_the_first_detector_is_found() -> None:
    coordinator = _coordinator()
    await coordinator._async_read_wireless_locked()

    assert _sent_ids(coordinator) == ["1"]
    assert set(coordinator.state.wireless_sensors) == {FIRST}
    assert coordinator.state.wireless_sensors[FIRST]["heard"] == 3

    # Next time it is read by its own radio ID.
    coordinator._wireless_read_at = None
    await coordinator._async_read_wireless_locked()
    assert _sent_ids(coordinator) == ["1", FIRST]


@pytest.mark.asyncio
async def test_read_at_most_once_per_interval() -> None:
    coordinator = _coordinator({"31": FIRST})
    path = "custom_components.spc_flexc.coordinator.time.monotonic"
    with patch(path, return_value=1000.0):
        await coordinator._async_read_wireless_locked()
    with patch(path, return_value=1000.0 + WIRELESS_LOG_INTERVAL - 6):
        await coordinator._async_read_wireless_locked()
    assert coordinator.client.async_send_flexml.await_count == 1
    with patch(path, return_value=1000.0 + WIRELESS_LOG_INTERVAL - 5):
        await coordinator._async_read_wireless_locked()
    assert coordinator.client.async_send_flexml.await_count == 2


@pytest.mark.asyncio
async def test_a_detector_keeps_its_last_line_when_its_log_is_empty() -> None:
    coordinator = _coordinator({"31": FIRST})
    await coordinator._async_read_wireless_locked()
    seen = coordinator.state.wireless_sensors[FIRST]["last_seen"]

    with patch.dict(LOGS, {FIRST: []}):
        coordinator._wireless_read_at = None
        coordinator.client.async_send_flexml = AsyncMock(return_value=_reply([], FIRST))
        await coordinator._async_read_wireless_locked()

    assert coordinator.state.wireless_sensors[FIRST]["last_seen"] == seen
    assert coordinator.state.wireless_sensors[FIRST]["heard"] == 0


@pytest.mark.asyncio
async def test_get_log_reads_one_detector_or_all_known() -> None:
    coordinator = _coordinator({"31": FIRST, "36": TAMPERED, "39": SILENT})

    one = await coordinator.async_read_log("wireless", int(TAMPERED))
    assert {r["radio_id"] for r in one} == {TAMPERED} and len(one) == 2

    every = await coordinator.async_read_log("wireless")
    assert [r["radio_id"] for r in every] == [
        TAMPERED,
        FIRST,
        TAMPERED,
        FIRST,
        FIRST,
    ]

    unknown = await coordinator.async_read_log("wireless", int(UNKNOWN))
    assert unknown == []
