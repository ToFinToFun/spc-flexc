"""Configuration changes are saved whenever they may be on the panel: a
change held but not saved makes the panel restart and drop it."""

import asyncio
import time
from types import MethodType
from unittest.mock import AsyncMock, MagicMock

import pytest

from custom_components.spc_flexc.coordinator import (
    SpcFlexCCoordinator,
    _checked_by,
    _WriteStep,
)
from custom_components.spc_flexc.flexc.connection import (
    FlexCCommandTimeout,
    FlexCConnectionError,
)
from custom_components.spc_flexc.flexc.flexml import FlexMLError, FlexMLReplyError

OK = '<FLEXML_REPLY VER="1.0"><REPLY_{0} RESULT="0" CMD_RESULT="OK"/></FLEXML_REPLY>'
NO = (
    '<FLEXML_REPLY VER="1.0"><REPLY_{0} RESULT="65" CMD_RESULT="ERROR"/></FLEXML_REPLY>'
)


def _coordinator(replies):
    coordinator = MagicMock(spec=SpcFlexCCoordinator)
    coordinator._client_operation_lock = asyncio.Lock()
    coordinator.client = MagicMock()
    coordinator.client.async_ensure_connected = AsyncMock()
    coordinator.client.async_send_flexml = AsyncMock(side_effect=replies)
    coordinator._async_save_config_locked = AsyncMock()
    coordinator._async_write_locked = MethodType(
        SpcFlexCCoordinator._async_write_locked, coordinator
    )
    return coordinator


def _steps(*names, resend=True):
    return [_WriteStep(f"<CMD_{n} />", _checked_by(n), resend) for n in names]


@pytest.mark.asyncio
async def test_first_step_refused_nothing_saved() -> None:
    coordinator = _coordinator([NO.format("EDIT_CALENDAR")])
    with pytest.raises(FlexMLReplyError):
        await coordinator._async_write_locked(
            _steps("EDIT_CALENDAR", "EDIT_CALENDAR_WEEK")
        )
    assert coordinator.client.async_send_flexml.await_count == 1
    coordinator._async_save_config_locked.assert_not_awaited()


@pytest.mark.asyncio
async def test_later_step_refused_the_rest_is_sent_and_saved() -> None:
    names = (
        "EDIT_CALENDAR",
        "EDIT_CALENDAR_WEEK",
        "EDIT_CALENDAR_WEEK",
        "EDIT_CALENDAR_WEEK",
    )
    coordinator = _coordinator(
        [
            OK.format(names[0]),
            NO.format(names[1]),
            OK.format(names[2]),
            OK.format(names[3]),
        ]
    )
    with pytest.raises(FlexMLReplyError):
        await coordinator._async_write_locked(_steps(*names))
    assert coordinator.client.async_send_flexml.await_count == 4
    coordinator._async_save_config_locked.assert_awaited_once()


@pytest.mark.asyncio
@pytest.mark.parametrize("lost", [FlexCCommandTimeout("t"), FlexCConnectionError("c")])
async def test_lost_reply_of_an_edit_is_sent_again_and_the_rest_follows(lost) -> None:
    names = ("EDIT_CALENDAR", "EDIT_CALENDAR_WEEK", "EDIT_CALENDAR_WEEK")
    coordinator = _coordinator(
        [OK.format(names[0]), lost, OK.format(names[1]), OK.format(names[2])]
    )
    await coordinator._async_write_locked(_steps(*names))
    sent = [c.args[0] for c in coordinator.client.async_send_flexml.call_args_list]
    assert sent == ["<CMD_EDIT_CALENDAR />"] + ["<CMD_EDIT_CALENDAR_WEEK />"] * 3
    coordinator._async_save_config_locked.assert_awaited_once()


@pytest.mark.asyncio
async def test_lost_reply_of_an_add_is_saved_and_reported_as_unknown() -> None:
    coordinator = _coordinator([FlexCCommandTimeout("t")])
    with pytest.raises(FlexMLError, match="may have been made"):
        await coordinator._async_write_locked(_steps("ADD_USER", resend=False))
    assert coordinator.client.async_send_flexml.await_count == 1
    coordinator._async_save_config_locked.assert_awaited_once()


@pytest.mark.asyncio
async def test_no_session_at_all_nothing_saved_the_panel_goes_back() -> None:
    coordinator = _coordinator([OK.format("EDIT_CALENDAR"), FlexCConnectionError("c")])
    coordinator.client.async_ensure_connected = AsyncMock(
        side_effect=FlexCConnectionError("down")
    )
    with pytest.raises(FlexCConnectionError):
        await coordinator._async_write_locked(
            _steps("EDIT_CALENDAR", "EDIT_CALENDAR_WEEK")
        )
    coordinator._async_save_config_locked.assert_not_awaited()


@pytest.mark.asyncio
async def test_unreadable_reply_is_saved_and_reported() -> None:
    coordinator = _coordinator(["<garbled"])
    with pytest.raises(FlexMLError):
        await coordinator._async_write_locked(_steps("EDIT_USER"))
    coordinator._async_save_config_locked.assert_awaited_once()


@pytest.mark.asyncio
async def test_never_sent_first_step_is_a_plain_failure_nothing_saved() -> None:
    from custom_components.spc_flexc.flexc.connection import FlexCNotSent

    coordinator = _coordinator([FlexCNotSent("no POLL"), FlexCNotSent("no POLL")])
    with pytest.raises(FlexCNotSent):
        await coordinator._async_write_locked(_steps("ADD_USER", resend=False))
    coordinator._async_save_config_locked.assert_not_awaited()


@pytest.mark.asyncio
async def test_never_sent_command_goes_out_in_a_new_session() -> None:
    from custom_components.spc_flexc.flexc.connection import FlexCNotSent

    coordinator = _coordinator([FlexCNotSent("no POLL"), OK.format("ADD_USER")])
    await coordinator._async_write_locked(_steps("ADD_USER", resend=False))
    assert coordinator.client.async_send_flexml.await_count == 2
    coordinator._async_save_config_locked.assert_awaited_once()


@pytest.mark.asyncio
async def test_lost_add_with_steps_left_is_not_saved() -> None:
    steps = _steps("ADD_CALENDAR", resend=False) + _steps(
        "EDIT_CALENDAR_WEEK", "EDIT_CALENDAR_WEEK"
    )
    coordinator = _coordinator([FlexCCommandTimeout("t")])
    with pytest.raises(FlexMLError, match="could not be completed"):
        await coordinator._async_write_locked(steps)
    coordinator._async_save_config_locked.assert_not_awaited()


@pytest.mark.asyncio
async def test_failed_resend_with_steps_left_is_not_saved() -> None:
    coordinator = _coordinator(
        [
            OK.format("EDIT_CALENDAR"),
            FlexCCommandTimeout("t"),
            FlexCCommandTimeout("t again"),
        ]
    )
    with pytest.raises(FlexMLError, match="could not be completed"):
        await coordinator._async_write_locked(
            _steps("EDIT_CALENDAR", "EDIT_CALENDAR_WEEK", "EDIT_CALENDAR_WEEK")
        )
    coordinator._async_save_config_locked.assert_not_awaited()


def _with_reads(coordinator):
    read = AsyncMock()
    coordinator._optional_reads = {"calendars": read}
    coordinator._mark_optional_stale = MagicMock()
    return read


@pytest.mark.asyncio
async def test_read_again_after_a_saved_change_that_is_reported_as_refused() -> None:
    coordinator = _coordinator(
        [OK.format("EDIT_CALENDAR"), NO.format("EDIT_CALENDAR_WEEK")]
    )
    read = _with_reads(coordinator)
    with pytest.raises(FlexMLReplyError):
        await coordinator._async_write_locked(
            _steps("EDIT_CALENDAR", "EDIT_CALENDAR_WEEK"), part="calendars"
        )
    read.assert_awaited_once_with(force=True)
    # Nothing changed: no re-read needed.
    coordinator = _coordinator([NO.format("EDIT_CALENDAR")])
    read = _with_reads(coordinator)
    with pytest.raises(FlexMLReplyError):
        await coordinator._async_write_locked(_steps("EDIT_CALENDAR"), part="calendars")
    read.assert_not_awaited()


@pytest.mark.asyncio
async def test_unfinished_change_marks_stale_and_holds_further_changes() -> None:
    from custom_components.spc_flexc.coordinator import RefusedValueError

    coordinator = _coordinator(
        [OK.format("EDIT_CALENDAR"), FlexCCommandTimeout("t"), FlexCCommandTimeout("t")]
    )
    coordinator.hass = MagicMock()
    coordinator.hass.data = {}
    coordinator.entry = MagicMock(entry_id="abc")
    read = _with_reads(coordinator)
    with pytest.raises(FlexMLError, match="could not be completed"):
        await coordinator._async_write_locked(
            _steps("EDIT_CALENDAR", "EDIT_CALENDAR_WEEK", "EDIT_CALENDAR_WEEK"),
            part="calendars",
        )
    # Not read now (the panel holds the half-done change until it restarts).
    read.assert_not_awaited()
    coordinator._mark_optional_stale.assert_called_once_with("calendars")
    # Another change now would save the half-done one: refused.
    with pytest.raises(RefusedValueError) as err:
        await coordinator._async_write_locked(_steps("EDIT_USER"))
    assert err.value.translation_key == "unsaved_change_pending"
    # Kept in hass.data, so a reload of the integration keeps it.
    assert "abc" in coordinator.hass.data["spc_flexc_unsaved_change"]
    # A new FlexC session alone is no restart: still refused.
    coordinator.client.session_generation = 5
    with pytest.raises(RefusedValueError):
        await coordinator._async_write_locked(_steps("EDIT_USER"))
    # Once the panel has had time to restart, changes are allowed again.
    from unittest.mock import patch

    from custom_components.spc_flexc.coordinator import UNSAVED_CHANGE_WAIT

    coordinator.client.async_send_flexml = AsyncMock(
        return_value=OK.format("EDIT_USER")
    )
    later = time.monotonic() + UNSAVED_CHANGE_WAIT + 1
    with patch(
        "custom_components.spc_flexc.coordinator.time.monotonic", return_value=later
    ):
        await coordinator._async_write_locked(_steps("EDIT_USER"))


def _held(coordinator):
    coordinator.hass = MagicMock()
    coordinator.hass.data = {}
    coordinator.entry = MagicMock(entry_id="abc")
    return coordinator


@pytest.mark.asyncio
async def test_failed_save_holds_further_changes() -> None:
    from custom_components.spc_flexc.coordinator import RefusedValueError

    coordinator = _held(_coordinator([OK.format("EDIT_USER")]))
    coordinator._async_save_config_locked = AsyncMock(
        side_effect=FlexMLError("SAVE_CONFIG failed twice")
    )
    with pytest.raises(FlexMLError):
        await coordinator._async_write_locked(_steps("EDIT_USER"))
    with pytest.raises(RefusedValueError):
        await coordinator._async_write_locked(_steps("EDIT_USER"))


@pytest.mark.asyncio
async def test_change_cancelled_while_sent_holds_further_changes() -> None:
    from custom_components.spc_flexc.coordinator import RefusedValueError

    coordinator = _held(_coordinator([]))
    coordinator.client.commands_written = 0

    async def written_then_cancelled(command: str) -> str:
        coordinator.client.commands_written += 1
        raise asyncio.CancelledError

    coordinator.client.async_send_flexml = AsyncMock(side_effect=written_then_cancelled)
    with pytest.raises(asyncio.CancelledError):
        await coordinator._async_write_locked(_steps("EDIT_USER"))
    with pytest.raises(RefusedValueError):
        await coordinator._async_write_locked(_steps("EDIT_USER"))


@pytest.mark.asyncio
async def test_change_cancelled_before_it_was_sent_does_not_hold() -> None:
    coordinator = _held(_coordinator([asyncio.CancelledError()]))
    coordinator.client.commands_written = 0
    with pytest.raises(asyncio.CancelledError):
        await coordinator._async_write_locked(_steps("EDIT_USER"))
    coordinator.client.async_send_flexml = AsyncMock(
        return_value=OK.format("EDIT_USER")
    )
    await coordinator._async_write_locked(_steps("EDIT_USER"))


@pytest.mark.asyncio
async def test_saved_change_does_not_hold() -> None:
    coordinator = _held(_coordinator([OK.format("EDIT_USER"), OK.format("EDIT_USER")]))
    await coordinator._async_write_locked(_steps("EDIT_USER"))
    await coordinator._async_write_locked(_steps("EDIT_USER"))


@pytest.mark.asyncio
async def test_secrets_are_cleared_from_the_whole_exception_chain() -> None:
    import traceback as tb

    async def send(command: str) -> str:
        secret = command  # noqa: F841 - stands for the encoded PIN in a frame
        raise FlexCCommandTimeout("t")

    coordinator = _held(_coordinator([]))
    coordinator.client.async_send_flexml = AsyncMock(side_effect=send)
    with pytest.raises(FlexMLError) as err:
        await coordinator._async_write_locked(_steps("EDIT_USER"))
    chain, item, seen = [], err.value, set()
    while item is not None and id(item) not in seen:
        seen.add(id(item))
        chain.append(item)
        item = item.__cause__ or item.__context__
    assert len(chain) >= 2
    values = [
        str(v)
        for exc in chain
        for frame, _ in tb.walk_tb(exc.__traceback__)
        for v in frame.f_locals.values()
    ]
    assert not any("<CMD_EDIT_USER />" in v for v in values)


@pytest.mark.asyncio
async def test_commands_are_cleared_after_the_change() -> None:
    steps = _steps("EDIT_USER")
    coordinator = _coordinator([OK.format("EDIT_USER")])
    await coordinator._async_write_locked(steps)
    assert steps == []


@pytest.mark.asyncio
async def test_alarm_command_goes_after_the_save_never_between_steps() -> None:
    from custom_components.spc_flexc.client_lock import ClientLock

    order: list[str] = []
    lock = ClientLock()

    async def send(command: str) -> str:
        order.append(command)
        if command == "<CMD_EDIT_CALENDAR />":
            # An alarm command arrives while the first step waits.
            arm_task.append(asyncio.create_task(arm()))
            while not lock._priority_waiting:
                await asyncio.sleep(0)
        return OK.format(command[5:-3])

    async def arm() -> None:
        async with lock.priority():
            order.append("arm")

    arm_task: list[asyncio.Task] = []
    coordinator = _coordinator([])
    coordinator._client_operation_lock = lock
    coordinator.client.async_send_flexml = AsyncMock(side_effect=send)
    coordinator._async_save_config_locked = AsyncMock(
        side_effect=lambda: order.append("save")
    )
    async with lock:
        await coordinator._async_write_locked(
            _steps("EDIT_CALENDAR", "EDIT_CALENDAR_WEEK")
        )
        order.append("re-read")
    await arm_task[0]
    assert order == [
        "<CMD_EDIT_CALENDAR />",
        "<CMD_EDIT_CALENDAR_WEEK />",
        "save",
        "arm",
        "re-read",
    ]


def _summary(hour: int) -> dict[str, str]:
    return {"TIME_SYSCFG": f"{hour:02d}000023122026", "ENG_MODE": "0"}


def _known(coordinator, hour: int) -> None:
    from types import SimpleNamespace

    from homeassistant.util import dt as dt_util

    from custom_components.spc_flexc.coordinator import _spc_datetime

    value = _spc_datetime(
        _summary(hour)["TIME_SYSCFG"], dt_util.get_default_time_zone()
    )
    coordinator.state = SimpleNamespace(
        panel=SimpleNamespace(configuration_changed=value, engineer_mode=False)
    )
    coordinator.hass = MagicMock()
    coordinator.hass.data = {}
    coordinator.entry = MagicMock(entry_id="e")


@pytest.mark.asyncio
async def test_own_calendar_change_is_known_a_web_change_before_it_still_reloads() -> (
    None
):
    coordinator = _coordinator([OK.format("ADD_CALEX")])
    _known(coordinator, 1)
    coordinator.client.async_get_panel_summary = AsyncMock(
        side_effect=[_summary(1), _summary(2)]
    )
    await coordinator._async_write_locked(_steps("ADD_CALEX"))
    assert coordinator.state.panel.configuration_changed.hour == 2  # ours
    # Changed on the web page before ours (panel at 3, known 2): left as
    # known, so the next update sees the move and reloads.
    coordinator.client.async_send_flexml = AsyncMock(
        side_effect=[OK.format("ADD_CALEX")]
    )
    coordinator.client.async_get_panel_summary = AsyncMock(
        side_effect=[_summary(3), _summary(4)]
    )
    await coordinator._async_write_locked(_steps("ADD_CALEX"))
    assert coordinator.state.panel.configuration_changed.hour == 2


@pytest.mark.asyncio
async def test_user_change_reads_no_change_time() -> None:
    coordinator = _coordinator([OK.format("EDIT_USER")])
    _known(coordinator, 1)
    coordinator.client.async_get_panel_summary = AsyncMock()
    await coordinator._async_write_locked(_steps("EDIT_USER"))
    coordinator.client.async_get_panel_summary.assert_not_awaited()


@pytest.mark.asyncio
async def test_change_in_engineer_mode_is_never_taken_as_ours() -> None:
    coordinator = _coordinator([OK.format("ADD_CALEX")])
    _known(coordinator, 1)
    coordinator.client.async_get_panel_summary = AsyncMock(
        side_effect=[{**_summary(1), "ENG_MODE": "1"}, {**_summary(2), "ENG_MODE": "1"}]
    )
    await coordinator._async_write_locked(_steps("ADD_CALEX"))
    assert coordinator.state.panel.configuration_changed.hour == 1


@pytest.mark.asyncio
async def test_unknown_engineer_mode_counts_as_off() -> None:
    coordinator = _coordinator([OK.format("ADD_CALEX")])
    _known(coordinator, 1)
    coordinator.state.panel.engineer_mode = None
    no_mode = [_summary(1), _summary(2)]
    for summary in no_mode:
        del summary["ENG_MODE"]
    coordinator.client.async_get_panel_summary = AsyncMock(side_effect=no_mode)
    await coordinator._async_write_locked(_steps("ADD_CALEX"))
    assert coordinator.state.panel.configuration_changed.hour == 2
