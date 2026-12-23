"""Optional configuration reads: never fail the update, stale not empty, DST."""

import asyncio
from datetime import UTC, date, datetime, timedelta
from functools import partial
from unittest.mock import AsyncMock, MagicMock
from zoneinfo import ZoneInfo

import pytest

from custom_components.spc_flexc.calendar import SpcCalendarEntity, calendar_events
from custom_components.spc_flexc.const import (
    OPTIONAL_READ_MAX_AGE,
    OPTIONAL_READ_RETRY_AFTER,
)
from custom_components.spc_flexc.coordinator import SpcFlexCCoordinator
from custom_components.spc_flexc.flexc.calendars import (
    CalendarPeriod,
    parse_calendar_config,
    period_times,
)
from custom_components.spc_flexc.flexc.connection import (
    FlexCCommandTimeout,
    FlexCConnectionError,
    FlexCError,
)
from custom_components.spc_flexc.flexc.flexml import FlexMLError, FlexMLReplyError
from custom_components.spc_flexc.models import SpcState
from custom_components.spc_flexc.sensor import SpcUserProfilesSensor, SpcUsersSensor

TZ = ZoneInfo("Europe/Stockholm")
WEEK_TYPES = "1" * 53
# Shape of a real SPC4300 (firmware 3.14.1) reply; names are placeholders.
CALENDAR_REPLY = (
    '<FLEXML_REPLY VER="1.0"><REPLY_GET_CALENDAR_CONFIG RESULT="0" '
    'CMD_RESULT="OK"><CALENDARS>'
    f'<CALENDAR ID="2" GID="0" NAME="Daytime" WEEK_TYPES="{WEEK_TYPES}" />'
    '<CALENDAR_WEEK CALENDAR="2" WEEK="1" SUN="06:00;23:00" MON="06:00;23:00" '
    'TUE="" WED="" THU="" FRI="" SAT="" />'
    "</CALENDARS></REPLY_GET_CALENDAR_CONFIG></FLEXML_REPLY>"
)
MODULE = "custom_components.spc_flexc.coordinator"


def bind_optional_reads(coordinator: MagicMock) -> MagicMock:
    """Give a mocked coordinator the real optional-read machinery."""
    coordinator._optional_read_for = {}
    coordinator._optional_read_at = {}
    coordinator._optional_read_time = {}
    coordinator._optional_retry_at = {}
    coordinator._optional_failures = {}
    coordinator._optional_hard_failures = {}
    coordinator._optional_unsupported = {}
    coordinator._optional_stale = set()
    coordinator._optional_refresh_due = set()
    coordinator.client.session_generation = 1
    for name in (
        "_async_optional_read_locked",
        "_optional_failed",
        "optional_read_failing",
        "_mark_optional_stale",
        "_clear_optional",
        "configuration_freshness",
    ):
        setattr(
            coordinator, name, partial(getattr(SpcFlexCCoordinator, name), coordinator)
        )
    return coordinator


def _coordinator(reply: str = CALENDAR_REPLY) -> MagicMock:
    coordinator = MagicMock()
    coordinator.state = SpcState()
    coordinator.state.panel.configuration_changed = "1"
    coordinator.client.command_username = "u"
    coordinator.client.command_password = "p"
    coordinator.client.async_send_flexml = AsyncMock(return_value=reply)
    return bind_optional_reads(coordinator)


async def _calendars(coordinator, force: bool = False) -> bool:
    return await SpcFlexCCoordinator._async_read_calendars_locked(coordinator, force)


@pytest.fixture
def clock(monkeypatch):
    now = [1000.0]
    monkeypatch.setattr(f"{MODULE}.time.monotonic", lambda: now[0])
    return now


# --- When a part is read ---------------------------------------------------------


@pytest.mark.asyncio
async def test_read_once_then_only_on_a_change(clock) -> None:
    coordinator = _coordinator()
    assert await _calendars(coordinator) is True
    assert set(coordinator.state.calendars) == {2}
    assert await _calendars(coordinator) is False
    coordinator.state.panel.configuration_changed = "2"
    assert await _calendars(coordinator) is True
    assert await _calendars(coordinator, force=True) is True
    assert coordinator.client.async_send_flexml.await_count == 3


@pytest.mark.asyncio
async def test_without_change_times_read_every_15_minutes_not_every_update(
    clock,
) -> None:
    coordinator = _coordinator()
    coordinator.state.panel.configuration_changed = None
    await _calendars(coordinator)
    clock[0] += OPTIONAL_READ_RETRY_AFTER - 1
    await _calendars(coordinator)
    assert coordinator.client.async_send_flexml.await_count == 1
    clock[0] += 1
    await _calendars(coordinator)
    assert coordinator.client.async_send_flexml.await_count == 2


@pytest.mark.asyncio
async def test_panel_without_calendars_is_not_asked_every_update(clock) -> None:
    empty = (
        '<FLEXML_REPLY VER="1.0"><REPLY_GET_CALENDAR_CONFIG RESULT="0" '
        'CMD_RESULT="OK"><CALENDARS></CALENDARS></REPLY_GET_CALENDAR_CONFIG>'
        "</FLEXML_REPLY>"
    )
    coordinator = _coordinator(empty)
    for _ in range(3):
        await _calendars(coordinator)
    assert coordinator.client.async_send_flexml.await_count == 1


# --- Failures never fail the update -------------------------------------------------


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("error", "fails_update"),
    [
        # A lost session fails the update at once, as before, so nothing
        # else waits for the transport; the failure is still recorded.
        (FlexCConnectionError("lost"), True),
        # So does a FlexC error message: the client waits for a new session.
        (FlexCError("FlexC ERROR 0xFF"), True),
        (FlexMLError("REPLY_GET_CALENDAR_CONFIG not found"), False),
        (FlexMLReplyError("failed", code="102"), False),
    ],
)
async def test_failed_refresh_keeps_values_marked_stale(
    clock, error, fails_update
) -> None:
    coordinator = _coordinator()
    await _calendars(coordinator)
    first = coordinator.configuration_freshness("calendars")
    assert first["stale"] is False and first["last_read"] is not None

    coordinator.state.panel.configuration_changed = "2"
    coordinator.client.async_send_flexml = AsyncMock(side_effect=error)
    if fails_update:
        with pytest.raises(type(error)):
            await _calendars(coordinator)
    else:
        assert await _calendars(coordinator) is True
    # Sent once: no retry within the update, also after a lost connection.
    coordinator.client.async_send_flexml.assert_awaited_once()
    # Kept, not replaced by an empty schedule, and marked as not refreshed.
    assert set(coordinator.state.calendars) == {2}
    assert coordinator.configuration_freshness("calendars") == {
        "last_read": first["last_read"],
        "stale": True,
    }
    # Not asked again on every update, and not given up on either.
    clock[0] += OPTIONAL_READ_RETRY_AFTER - 1
    assert await _calendars(coordinator) is False
    clock[0] += 1
    coordinator.client.async_send_flexml = AsyncMock(return_value=CALENDAR_REPLY)
    assert await _calendars(coordinator) is True
    assert coordinator.configuration_freshness("calendars")["stale"] is False


@pytest.mark.asyncio
async def test_failed_first_read_is_unknown_not_stale(clock) -> None:
    coordinator = _coordinator()
    coordinator.client.async_send_flexml = AsyncMock(side_effect=FlexMLError("bad"))
    await _calendars(coordinator)
    assert coordinator.state.calendars == {}
    assert coordinator.configuration_freshness("calendars") == {
        "last_read": None,
        "stale": False,
    }


@pytest.mark.asyncio
@pytest.mark.parametrize("code", ["17", "65"])
async def test_refused_part_is_cleared_until_the_next_session(clock, code) -> None:
    coordinator = _coordinator()
    await _calendars(coordinator)
    coordinator.state.panel.configuration_changed = "2"
    coordinator.client.async_send_flexml = AsyncMock(
        side_effect=FlexMLReplyError("refused", code=code)
    )
    await _calendars(coordinator)
    assert coordinator.state.calendars == {}
    assert coordinator.configuration_freshness("calendars")["stale"] is False
    coordinator.state.panel.configuration_changed = "3"
    assert await _calendars(coordinator) is False
    coordinator.client.session_generation = 2
    coordinator.client.async_send_flexml = AsyncMock(return_value=CALENDAR_REPLY)
    assert await _calendars(coordinator) is True
    assert set(coordinator.state.calendars) == {2}


@pytest.mark.asyncio
async def test_language_read_losing_the_session_keeps_the_settings_as_read(
    clock,
) -> None:
    coordinator = _coordinator()
    coordinator.client.async_send_flexml = AsyncMock(
        side_effect=[
            (
                '<FLEXML_REPLY VER="1.0"><REPLY_READ_INTRUDER_CFG RESULT="0" '
                'CMD_RESULT="OK"><INTRUDER EXIT_TIME="45" /></REPLY_READ_INTRUDER_CFG>'
                "</FLEXML_REPLY>"
            ),
            FlexCCommandTimeout("timeout"),
        ]
    )
    coordinator.state.intruder_config = {}
    with pytest.raises(FlexCCommandTimeout):
        await SpcFlexCCoordinator._async_read_intruder_config_locked(coordinator)
    assert coordinator.state.intruder_config == {"exit_time": "45"}
    assert "intruder_config" in coordinator._optional_read_for
    # The languages are read again after the wait, not only at the next change.
    assert "intruder_config" in coordinator._optional_retry_at
    assert "intruder_config" in coordinator._optional_refresh_due


@pytest.mark.asyncio
async def test_intruder_config_language_failure_keeps_the_config(clock) -> None:
    coordinator = _coordinator()
    coordinator.client.async_send_flexml = AsyncMock(
        side_effect=[
            (
                '<FLEXML_REPLY VER="1.0"><REPLY_READ_INTRUDER_CFG RESULT="0" '
                'CMD_RESULT="OK"><INTRUDER EXIT_TIME="45" /></REPLY_READ_INTRUDER_CFG>'
                "</FLEXML_REPLY>"
            ),
            FlexMLReplyError("refused", code="17"),
        ]
    )
    coordinator.state.intruder_config = {}
    assert await SpcFlexCCoordinator._async_read_intruder_config_locked(coordinator)
    assert coordinator.state.intruder_config == {"exit_time": "45"}
    assert "intruder_config" in coordinator._optional_read_for


# --- One part per update; alarm commands wait for at most one reply ------------------


@pytest.mark.asyncio
async def test_alarm_command_waits_for_at_most_one_configuration_reply(clock) -> None:
    lock = asyncio.Lock()
    release = asyncio.Event()
    order: list[str] = []
    coordinator = _coordinator()

    async def slow(command):
        order.append("config sent")
        await release.wait()
        order.append("config answered")
        return CALENDAR_REPLY

    coordinator.client.async_send_flexml = slow
    second = AsyncMock(return_value=True)

    async def panel_update() -> None:
        async with lock:
            for read in (
                lambda: _calendars(coordinator),
                second,
            ):
                if await read():
                    break

    async def alarm_command() -> None:
        async with lock:
            order.append("alarm command")

    update = asyncio.create_task(panel_update())
    await asyncio.sleep(0)
    command = asyncio.create_task(alarm_command())
    await asyncio.sleep(0)
    assert not command.done()
    release.set()
    await asyncio.gather(update, command)
    assert order == ["config sent", "config answered", "alarm command"]
    second.assert_not_awaited()


# --- Daylight saving time --------------------------------------------------------


@pytest.mark.parametrize(
    ("day", "times", "start", "end"),
    [
        (date(2026, 3, 29), ("01:30", "02:30"), "00:30", "01:00"),
        (date(2026, 3, 29), ("02:30", "03:30"), "01:00", "01:30"),
        (date(2026, 3, 29), ("02:15", "02:45"), "01:00", "01:01"),
        (date(2026, 10, 25), ("02:30", "03:00"), "00:30", "02:00"),
        (date(2026, 10, 25), ("01:00", "04:00"), "23:00", "03:00"),
        (date(2026, 3, 28), ("22:00", "06:00"), "21:00", "04:00"),
        (date(2026, 12, 18), ("22:00", "24:00"), "21:00", "23:00"),
    ],
)
def test_periods_across_daylight_saving_changes(day, times, start, end) -> None:
    period_start, period_end = period_times(day, CalendarPeriod(*times), TZ)
    assert period_start.astimezone(UTC).strftime("%H:%M") == start
    assert period_end.astimezone(UTC).strftime("%H:%M") == end


def test_no_event_ends_before_it_starts_in_a_whole_year() -> None:
    calendar = parse_calendar_config(CALENDAR_REPLY)[2]
    for day in calendar.weeks[1]:
        calendar.weeks[1][day] = [
            CalendarPeriod("01:30", "02:30"),
            CalendarPeriod("02:30", "03:00"),
            CalendarPeriod("23:00", "02:30"),
        ]
    start = datetime(2026, 1, 1, tzinfo=TZ)
    events = calendar_events(calendar, start, start + timedelta(days=365))
    assert events
    for event in events:
        assert event.end.astimezone(UTC) > event.start.astimezone(UTC)


def test_configuration_attributes_stay_out_of_the_recorder() -> None:
    assert {"week_types", "weeks", "exceptions"} <= (
        SpcCalendarEntity._unrecorded_attributes
    )
    assert "profiles" in SpcUserProfilesSensor._unrecorded_attributes
    assert "users" in SpcUsersSensor._unrecorded_attributes


@pytest.mark.asyncio
async def test_after_a_failure_read_again_without_a_new_change_time(clock) -> None:
    coordinator = _coordinator()
    coordinator.state.panel.configuration_changed = None
    await _calendars(coordinator)
    coordinator.client.async_send_flexml = AsyncMock(side_effect=FlexMLError("bad"))
    await _calendars(coordinator, force=True)
    assert coordinator.configuration_freshness("calendars")["stale"] is True
    clock[0] += OPTIONAL_READ_RETRY_AFTER
    coordinator.client.async_send_flexml = AsyncMock(return_value=CALENDAR_REPLY)
    # Read again after the wait, not only a day after the last good read.
    assert await _calendars(coordinator) is True
    assert coordinator.configuration_freshness("calendars")["stale"] is False


@pytest.mark.asyncio
async def test_after_our_own_change_a_failed_read_is_retried_at_the_next_update(
    clock,
) -> None:
    coordinator = _coordinator()
    await _calendars(coordinator)
    coordinator.client.async_send_flexml = AsyncMock(
        side_effect=FlexCConnectionError("lost")
    )
    await _calendars(coordinator, force=True)
    coordinator.client.async_send_flexml = AsyncMock(return_value=CALENDAR_REPLY)
    clock[0] += 60
    # Not 15 minutes later: the session usually recovers within seconds.
    assert await _calendars(coordinator) is True
    assert coordinator.configuration_freshness("calendars")["stale"] is False


@pytest.mark.asyncio
async def test_a_tuple_stamp_with_one_known_time_is_compared(clock) -> None:
    coordinator = _coordinator()

    async def read() -> None:
        await coordinator.client.async_send_flexml("x")

    helper = coordinator._async_optional_read_locked
    assert await helper("user_profiles", ("1", None), read) is True
    assert await helper("user_profiles", ("1", None), read) is False
    # The known time moved: read again, not only a day later.
    assert await helper("user_profiles", ("2", None), read) is True


@pytest.mark.asyncio
async def test_each_failure_in_a_row_doubles_the_wait(clock) -> None:
    coordinator = _coordinator()
    coordinator.client.async_send_flexml = AsyncMock(side_effect=FlexMLError("bad"))
    waits = []
    for _ in range(9):
        await _calendars(coordinator)
        waits.append(coordinator._optional_retry_at["calendars"] - clock[0])
        clock[0] = coordinator._optional_retry_at["calendars"]
    minutes = [int(w // 60) for w in waits]
    assert minutes[:5] == [15, 30, 60, 120, 240]
    assert max(waits) == OPTIONAL_READ_MAX_AGE
    # A successful read starts again from 15 minutes.
    coordinator.client.async_send_flexml = AsyncMock(return_value=CALENDAR_REPLY)
    await _calendars(coordinator)
    assert coordinator._optional_failures == {}


@pytest.mark.asyncio
async def test_lost_sessions_wait_but_never_count_as_failing(clock) -> None:
    coordinator = _coordinator()
    coordinator.client.async_send_flexml = AsyncMock(
        side_effect=FlexCConnectionError("lost")
    )
    for _ in range(3):
        with pytest.raises(FlexCConnectionError):
            await _calendars(coordinator)
        # Not sent again at every update (a panel that drops the session on
        # this command would otherwise fail every update).
        assert await _calendars(coordinator) is False
        clock[0] = coordinator._optional_retry_at["calendars"]
    assert coordinator._optional_failures == {"calendars": 3}
    # But it says nothing about the part itself (PIN length fallback etc.).
    assert coordinator.optional_read_failing("calendars") is False


@pytest.mark.asyncio
async def test_the_wait_is_not_ended_by_a_change_time(clock) -> None:
    coordinator = _coordinator()
    await _calendars(coordinator)
    coordinator.client.async_send_flexml = AsyncMock(
        side_effect=FlexCCommandTimeout("timeout")
    )
    coordinator.state.panel.configuration_changed = "2"
    with pytest.raises(FlexCCommandTimeout):
        await _calendars(coordinator)
    # Our own change (or any change) moves the change time: still waiting.
    coordinator.state.panel.configuration_changed = "3"
    clock[0] += 60
    assert await _calendars(coordinator) is False


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "error",
    [FlexCConnectionError("lost"), FlexCCommandTimeout("timeout"), FlexCError("0xFF")],
)
async def test_after_our_own_change_a_failed_read_never_raises(clock, error) -> None:
    coordinator = _coordinator()
    await _calendars(coordinator)
    coordinator.client.async_send_flexml = AsyncMock(side_effect=error)
    assert await _calendars(coordinator, force=True) is True
    assert coordinator.configuration_freshness("calendars")["stale"] is True
    lost = isinstance(error, FlexCConnectionError)
    # A lost session is not counted: read again at the next update.
    assert coordinator._optional_failures == ({} if lost else {"calendars": 1})
    clock[0] += 60
    coordinator.client.async_send_flexml = AsyncMock(return_value=CALENDAR_REPLY)
    assert await _calendars(coordinator) is lost


@pytest.mark.asyncio
async def test_a_part_failing_twice_is_not_forced_while_it_waits(clock) -> None:
    coordinator = _coordinator()
    coordinator.client.async_send_flexml = AsyncMock(
        side_effect=FlexCCommandTimeout("timeout")
    )
    for _ in range(2):
        with pytest.raises(FlexCCommandTimeout):
            await _calendars(coordinator)
        clock[0] = coordinator._optional_retry_at["calendars"]
    clock[0] -= 1
    sent = coordinator.client.async_send_flexml.await_count
    assert await _calendars(coordinator, force=True) is False
    assert coordinator.client.async_send_flexml.await_count == sent
    assert coordinator.optional_read_failing("calendars") is True


@pytest.mark.asyncio
async def test_a_probe_failure_sets_the_wait_for_the_next_update(clock) -> None:
    coordinator = _coordinator()
    coordinator.client.async_send_flexml = AsyncMock(
        side_effect=FlexCCommandTimeout("timeout")
    )

    async def read() -> None:
        await coordinator.client.async_send_flexml("x")

    helper = coordinator._async_optional_read_locked
    assert await helper("intruder_config", "1", read, probe=True) is True
    # The next update does not send the command that just timed out.
    assert await helper("intruder_config", "1", read) is False
    # A second probe (the user tries again) is still allowed once.
    assert await helper("intruder_config", "1", read, probe=True) is True
    assert coordinator.optional_read_failing("intruder_config") is True
    assert await helper("intruder_config", "1", read, probe=True) is False
