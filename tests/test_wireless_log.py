"""GET_WIRELESS_LOG is read per detector, by its radio ID."""

import re
from types import MethodType
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from custom_components.spc_flexc.const import (
    CONF_WIRELESS_RADIO_IDS,
    WIRELESS_LOG_INTERVAL,
    WIRELESS_UNREADABLE_RETRY,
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
    """Like the SPC4300: an ID it does not know gets the first detector's log,
    0 gets every heard detector's log in one reply."""
    sensor_id = re.search(r'SENSOR_ID="(\d+)"', command).group(1)
    if sensor_id == "0":
        return _all_reply()
    radio_id = sensor_id if sensor_id in LOGS else FIRST
    return _reply(LOGS[radio_id], radio_id)


def _all_reply() -> str:
    replies = [_reply(lines, radio_id) for radio_id, lines in LOGS.items()]
    events = "".join(
        re.search(r"CMD_RESULT=\"OK\">(.*)</REPLY", reply).group(1) for reply in replies
    )
    return (
        '<FLEXML_REPLY VER="1.0"><REPLY_GET_WIRELESS_LOG RESULT="0" '
        f'CMD_RESULT="OK">{events}</REPLY_GET_WIRELESS_LOG></FLEXML_REPLY>'
    )


def _coordinator(radio_ids: dict[str, str] | None = None) -> MagicMock:
    coordinator = MagicMock()
    coordinator.state = SpcState()
    coordinator.entry.options = (
        {CONF_WIRELESS_RADIO_IDS: radio_ids} if radio_ids is not None else {}
    )
    coordinator._wireless_unsupported = False
    coordinator._wireless_read_at = None
    coordinator._wireless_retry_at = 0.0
    coordinator._wireless_logs_read = False
    coordinator._wireless_timeouts = {}
    coordinator._wireless_skip_until = {}
    # Discovery has its own tests below.
    coordinator._wireless_discovered = True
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
        "_async_discover_wireless_locked",
        "_async_read_wireless_locked",
        "async_read_log",
    ):
        setattr(
            coordinator,
            name,
            MethodType(getattr(SpcFlexCCoordinator, name), coordinator),
        )
    return coordinator


def _without_read_time(entry: dict) -> dict:
    assert "log_read" in entry  # its own log was read
    return {k: v for k, v in entry.items() if k != "log_read"}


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
    assert _without_read_time(sensors[SILENT]) == {"heard": 0}
    assert coordinator.state.wireless_receiver is True


@pytest.mark.asyncio
async def test_an_unknown_radio_id_does_not_get_the_first_detectors_lines() -> None:
    coordinator = _coordinator({"33": UNKNOWN})
    await coordinator._async_read_wireless_locked()

    assert set(coordinator.state.wireless_sensors) == {UNKNOWN}
    assert _without_read_time(coordinator.state.wireless_sensors[UNKNOWN]) == {
        "heard": 0
    }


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


@pytest.mark.asyncio
async def test_first_read_finds_every_heard_detector_in_one_reply() -> None:
    # Only SILENT was linked; FIRST and TAMPERED are found by discovery.
    coordinator = _coordinator({"39": SILENT})
    coordinator._wireless_discovered = False
    await coordinator._async_read_wireless_locked()

    assert _sent_ids(coordinator) == ["0"]
    sensors = coordinator.state.wireless_sensors
    assert set(sensors) == {FIRST, TAMPERED, SILENT}
    assert sensors[FIRST]["heard"] == 3
    assert sensors[TAMPERED]["status_text"] == "tamper"
    # Not in the combined reply: unknown until its own log is read.
    assert sensors[SILENT] == {"heard": 0}

    # Afterwards every detector is read by its own radio ID.
    coordinator._wireless_read_at = None
    await coordinator._async_read_wireless_locked()
    assert sorted(_sent_ids(coordinator)[1:]) == sorted([FIRST, TAMPERED, SILENT])


@pytest.mark.asyncio
async def test_discovery_refused_falls_back_to_one_by_one() -> None:
    from custom_components.spc_flexc.flexc.flexml import FlexMLError

    coordinator = _coordinator({"31": FIRST})
    coordinator._wireless_discovered = False

    async def refuse_all(command: str) -> str:
        if 'SENSOR_ID="0"' in command:
            raise FlexMLError("refused")
        return await _panel(command)

    coordinator.client.async_send_flexml = AsyncMock(side_effect=refuse_all)
    await coordinator._async_read_wireless_locked()

    assert _sent_ids(coordinator) == ["0", FIRST]
    assert coordinator.state.wireless_sensors[FIRST]["heard"] == 3
    assert coordinator._wireless_unsupported is False


@pytest.mark.asyncio
async def test_a_lost_connection_keeps_the_last_values() -> None:
    from custom_components.spc_flexc.flexc.connection import FlexCConnectionError

    coordinator = _coordinator({"31": FIRST, "36": TAMPERED})
    await coordinator._async_read_wireless_locked()
    before = dict(coordinator.state.wireless_sensors)
    coordinator._wireless_read_at = None
    coordinator.client.async_send_flexml = AsyncMock(
        side_effect=FlexCConnectionError("lost")
    )
    # The update fails as on any lost session, without a retry and without
    # waiting for the other detectors; the next round tries again.
    with pytest.raises(FlexCConnectionError):
        await coordinator._async_read_wireless_locked()
    coordinator.client.async_send_flexml.assert_awaited_once()
    assert coordinator.state.wireless_sensors == before
    assert coordinator._wireless_unsupported is False


@pytest.mark.asyncio
async def test_a_flexc_error_message_fails_the_round_at_once() -> None:
    from custom_components.spc_flexc.flexc.connection import FlexCCommandError

    coordinator = _coordinator({"31": FIRST, "36": TAMPERED})
    # A FlexC error message leaves the client waiting for a fresh session, so
    # the other detectors are not asked in this round.
    coordinator.client.async_send_flexml = AsyncMock(
        side_effect=FlexCCommandError("FlexC ERROR 0xFF")
    )
    with pytest.raises(FlexCCommandError):
        await coordinator._async_read_wireless_locked()
    coordinator.client.async_send_flexml.assert_awaited_once()


@pytest.mark.asyncio
async def test_no_readable_reply_at_all_backs_off() -> None:
    from custom_components.spc_flexc.flexc.flexml import FlexMLError

    coordinator = _coordinator()
    coordinator.client.async_send_flexml = AsyncMock(
        side_effect=FlexMLError("REPLY_GET_WIRELESS_LOG not found")
    )
    path = "custom_components.spc_flexc.coordinator.time.monotonic"
    with patch(path, return_value=1000.0):
        await coordinator._async_read_wireless_locked()
    with patch(path, return_value=1000.0 + WIRELESS_LOG_INTERVAL):
        await coordinator._async_read_wireless_locked()
    assert coordinator.client.async_send_flexml.await_count == 1
    with patch(path, return_value=1000.0 + WIRELESS_UNREADABLE_RETRY):
        await coordinator._async_read_wireless_locked()
    assert coordinator.client.async_send_flexml.await_count == 2
    assert coordinator._wireless_unsupported is False


@pytest.mark.asyncio
async def test_an_unreadable_reply_skips_only_that_detector() -> None:
    from custom_components.spc_flexc.flexc.flexml import FlexMLError

    coordinator = _coordinator({"31": FIRST, "36": TAMPERED})
    replies = {FIRST: FlexMLError("REPLY_GET_WIRELESS_LOG not found")}

    async def send(command):
        radio_id = re.search(r'SENSOR_ID="(\d+)"', command).group(1)
        if radio_id in replies:
            raise replies[radio_id]
        return await _panel(command)

    coordinator.client.async_send_flexml = AsyncMock(side_effect=send)
    await coordinator._async_read_wireless_locked()
    assert set(coordinator.state.wireless_sensors) == {TAMPERED}
    assert coordinator._wireless_unsupported is False


@pytest.mark.asyncio
async def test_a_refused_wireless_log_stops_the_reads() -> None:
    from custom_components.spc_flexc.flexc.flexml import FlexMLReplyError

    coordinator = _coordinator({"31": FIRST})
    coordinator.client.async_send_flexml = AsyncMock(
        side_effect=FlexMLReplyError("refused", code="65")
    )
    await coordinator._async_read_wireless_locked()
    assert coordinator._wireless_unsupported is True


@pytest.mark.asyncio
async def test_discovery_after_a_lost_connection_is_tried_again() -> None:
    from custom_components.spc_flexc.flexc.connection import FlexCConnectionError

    coordinator = _coordinator({"31": FIRST})
    coordinator._wireless_discovered = False
    coordinator.client.async_send_flexml = AsyncMock(
        side_effect=FlexCConnectionError("lost")
    )
    with pytest.raises(FlexCConnectionError):
        await coordinator._async_read_wireless_locked()
    assert coordinator._wireless_discovered is False
    coordinator.client.async_send_flexml.assert_awaited_once()


@pytest.mark.asyncio
async def test_discovery_timeout_falls_back_to_one_by_one_reads() -> None:
    from custom_components.spc_flexc.flexc.connection import FlexCCommandTimeout

    coordinator = _coordinator({"31": FIRST})
    coordinator._wireless_discovered = False
    coordinator.client.async_send_flexml = AsyncMock(
        side_effect=FlexCCommandTimeout("timeout")
    )
    with pytest.raises(FlexCCommandTimeout):
        await coordinator._async_read_wireless_locked()
    # Not the big reply again: the next round reads detectors one by one.
    assert coordinator._wireless_discovered is True
    coordinator._wireless_read_at = None
    coordinator.client.async_send_flexml = AsyncMock(side_effect=_panel)
    await coordinator._async_read_wireless_locked()
    assert _sent_ids(coordinator) == [FIRST]


@pytest.mark.asyncio
async def test_discovery_error_message_reads_one_by_one_next_round() -> None:
    from custom_components.spc_flexc.flexc.connection import FlexCCommandError

    coordinator = _coordinator({"31": FIRST})
    coordinator._wireless_discovered = False
    coordinator.client.async_send_flexml = AsyncMock(
        side_effect=FlexCCommandError("FlexC ERROR 0xFF")
    )
    with pytest.raises(FlexCCommandError):
        await coordinator._async_read_wireless_locked()
    assert coordinator._wireless_discovered is True
    coordinator._wireless_read_at = None
    coordinator.client.async_send_flexml = AsyncMock(side_effect=_panel)
    await coordinator._async_read_wireless_locked()
    assert coordinator.state.wireless_sensors[FIRST]["heard"] == 3


@pytest.mark.asyncio
async def test_a_failed_first_round_does_not_count_as_logs_read() -> None:
    from custom_components.spc_flexc.flexc.connection import FlexCCommandTimeout

    coordinator = _coordinator({"31": FIRST})
    coordinator.client.async_send_flexml = AsyncMock(
        side_effect=FlexCCommandTimeout("timeout")
    )
    with pytest.raises(FlexCCommandTimeout):
        await coordinator._async_read_wireless_locked()
    # Otherwise every linked detector would be called missing.
    assert coordinator._wireless_logs_read is False
    coordinator._wireless_read_at = None
    coordinator.client.async_send_flexml = AsyncMock(side_effect=_panel)
    await coordinator._async_read_wireless_locked()
    assert coordinator._wireless_logs_read is True


@pytest.mark.asyncio
async def test_a_detector_too_slow_twice_is_skipped_so_the_others_are_read() -> None:
    from custom_components.spc_flexc.flexc.connection import FlexCCommandTimeout

    coordinator = _coordinator({"31": FIRST, "36": TAMPERED})

    async def send(command):
        if f'SENSOR_ID="{FIRST}"' in command:
            raise FlexCCommandTimeout("timeout")
        return await _panel(command)

    coordinator.client.async_send_flexml = AsyncMock(side_effect=send)
    path = "custom_components.spc_flexc.coordinator.time.monotonic"
    for at in (1000.0, 1000.0 + WIRELESS_LOG_INTERVAL):
        with patch(path, return_value=at), pytest.raises(FlexCCommandTimeout):
            await coordinator._async_read_wireless_locked()
    assert TAMPERED not in coordinator.state.wireless_sensors
    with patch(path, return_value=1000.0 + 2 * WIRELESS_LOG_INTERVAL):
        await coordinator._async_read_wireless_locked()
    assert coordinator.state.wireless_sensors[TAMPERED]["status"] == 1
    assert _sent_ids(coordinator) == [FIRST, FIRST, TAMPERED]
    # Asked again after the wait.
    later = 1000.0 + WIRELESS_LOG_INTERVAL + WIRELESS_UNREADABLE_RETRY
    with patch(path, return_value=later), pytest.raises(FlexCCommandTimeout):
        await coordinator._async_read_wireless_locked()
    assert _sent_ids(coordinator)[-1] == FIRST


@pytest.mark.asyncio
async def test_a_detector_failing_twice_with_error_replies_is_skipped() -> None:
    from custom_components.spc_flexc.flexc.connection import FlexCCommandError

    coordinator = _coordinator({"31": FIRST, "36": TAMPERED})

    async def send(command):
        if f'SENSOR_ID="{FIRST}"' in command:
            raise FlexCCommandError("FlexC ERROR 0xFF")
        return await _panel(command)

    coordinator.client.async_send_flexml = AsyncMock(side_effect=send)
    path = "custom_components.spc_flexc.coordinator.time.monotonic"
    for at in (1000.0, 1000.0 + WIRELESS_LOG_INTERVAL):
        with patch(path, return_value=at), pytest.raises(FlexCCommandError):
            await coordinator._async_read_wireless_locked()
    with patch(path, return_value=1000.0 + 2 * WIRELESS_LOG_INTERVAL):
        await coordinator._async_read_wireless_locked()
    assert coordinator.state.wireless_sensors[TAMPERED]["status"] == 1
