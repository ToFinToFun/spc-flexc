"""Panel logs, the get_log service and Mapping Gate events."""

from datetime import UTC
from unittest.mock import AsyncMock, MagicMock

import pytest
from homeassistant.config_entries import ConfigEntryState
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError

from custom_components.spc_flexc.bus_events import build_event_data
from custom_components.spc_flexc.flexc.connection import FlexCCommandTimeout
from custom_components.spc_flexc.flexc.flexml import FlexMLError, FlexMLReplyError
from custom_components.spc_flexc.flexc.logs import build_log_command, parse_log
from custom_components.spc_flexc.mapping_gate_coordinator import (
    SpcFlexCMappingGateCoordinator,
)
from custom_components.spc_flexc.models import MappingGateState, SpcState
from custom_components.spc_flexc.services import GET_LOG_SCHEMA, _async_get_log

# Record shapes as sent by an SPC4300 (firmware 3.16); values are placeholders.
ACCESS_LOG = (
    '<FLEXML_REPLY VER="1.0"><REPLY_GET_ACCESS_LOG RESULT="0" CMD_RESULT="OK">'
    '<ACCESS_LOG_EVENT TIME="15411820102026" TYPE="5" DOOR_ID="3" '
    'DOOR_NAME="Front door" LOG_TEXT="Exit button"  />'
    '<ACCESS_LOG_EVENT TIME="19270622102026" TYPE="1" DOOR_ID="3" '
    'DOOR_NAME="Front door" USER_ID="4" USER_NAME="Guest" '
    'LOG_TEXT="Entry granted (Guest)"  />'
    '<ACCESS_LOG_EVENT TIME="19300022102026" TYPE="2" DETAIL="4" DOOR_ID="3" '
    'DOOR_NAME="Front door" LOG_TEXT="Denied"  />'
    "</REPLY_GET_ACCESS_LOG></FLEXML_REPLY>"
)
ATS_LOG = (
    '<FLEXML_REPLY VER="1.0"><REPLY_GET_FLEXC_ATS_EVENT_LOG RESULT="0" CMD_RESULT="OK">'
    '<ATS_EVENT_LOG EV_SEQ="561" EV_GRP="18" EV_ID="3014" EV_DESC="Unknown card" '
    'TIMESTAMP="16184209112026" SIA_CODE="DD" SIA_ADDRESS="3" DOOR_ID="3" '
    'DOOR_NAME="Front door" AREA_ID="1" AREA_NAME="House" CARD_FORMAT="11" '
    'CARD_BIT_COUNT="6" CARD_NUM="123456" />'
    '<ATS_EVENT_LOG EV_SEQ="562" EV_GRP="12" EV_ID="7014" EV_DESC="Gate off" '
    'TIMESTAMP="16190009112026" MG_ID="2" MG_NAME="Boiler" />'
    "</REPLY_GET_FLEXC_ATS_EVENT_LOG></FLEXML_REPLY>"
)
SYSTEM_LOG = (
    '<FLEXML_REPLY VER="1.0"><REPLY_GET_SYSTEM_LOG RESULT="0" CMD_RESULT="OK">'
    '<SYSTEM_LOG_EVENT TIME="23250703112026" RAW="076F020000000000" TEXT="Config changed" />'
    "</REPLY_GET_SYSTEM_LOG></FLEXML_REPLY>"
)
ZONE_LOG = (
    '<FLEXML_REPLY VER="1.0"><REPLY_GET_ZONE_LOG RESULT="0" CMD_RESULT="OK">'
    '<ZONE_LOG_EVENT TIME="09573506112026" ZONE_ID="25" INPUT="1" RESISTANCE="255" />'
    '<ZONE_LOG_EVENT TIME="09573606112026" ZONE_ID="25" INPUT="0" RESISTANCE="0" />'
    "</REPLY_GET_ZONE_LOG></FLEXML_REPLY>"
)


def test_build_log_commands() -> None:
    assert '<CMD_GET_ACCESS_LOG DOOR_ID="3" />' in build_log_command(
        "access", 3, "u", "p"
    )
    assert "<CMD_GET_SYSTEM_LOG />" in build_log_command("system", None, "u", "p")
    assert '<CMD_GET_FLEXC_ATS_EVENT_LOG ATS_ID="2" />' in build_log_command(
        "ats", 2, "u", "p"
    )
    with pytest.raises(ValueError):
        build_log_command("zone", None, "u", "p")


def test_access_log_newest_first_with_type_names() -> None:
    records = parse_log(ACCESS_LOG, "access", UTC)
    assert [r["type"] for r in records] == [2, 1, 5]
    assert records[0]["type_name"] == "denied"
    assert records[0]["detail"] == 4
    assert records[1]["user_name"] == "Guest"
    assert records[2]["type_name"] == "door_release"
    assert records[2]["time"] == "2026-10-20T15:41:18+00:00"


def test_ats_log_never_returns_card_data() -> None:
    records = parse_log(ATS_LOG, "ats", UTC)
    assert records[0]["event_id"] == 7014
    assert records[0]["mapping_gate_name"] == "Boiler"
    unknown_card = records[1]
    assert unknown_card["event_id"] == 3014
    assert not any("card" in key for key in unknown_card)
    assert "123456" not in str(records)


def test_event_bus_data_never_contains_card_data() -> None:
    event = {"EV_ID": "3014", "DOOR_ID": "3", "CARD_NUM": "123456", "CARD_FORMAT": "11"}
    data = build_event_data("entry", event, "Unknown card", UTC)
    assert "123456" not in str(data)
    assert not any("card" in key for key in data)


def test_system_and_zone_logs() -> None:
    assert parse_log(SYSTEM_LOG, "system", UTC) == [
        {
            "time": "2026-11-03T23:25:07+00:00",
            "text": "Config changed",
            "raw": "076F020000000000",
        }
    ]
    zone = parse_log(ZONE_LOG, "zone", UTC)
    assert [(r["input"], r["resistance"]) for r in zone] == [(0, 0), (1, 255)]


def test_log_errors() -> None:
    with pytest.raises(FlexMLError):
        parse_log(SYSTEM_LOG, "access", UTC)
    with pytest.raises(FlexMLReplyError):
        parse_log(
            '<FLEXML_REPLY VER="1.0"><REPLY_GET_ZONE_LOG RESULT="12" '
            'CMD_RESULT="ERROR"/></FLEXML_REPLY>',
            "zone",
            UTC,
        )


def _hass_with_entry(coordinator) -> MagicMock:
    entry = MagicMock()
    entry.entry_id = "abc"
    entry.state = ConfigEntryState.LOADED
    entry.runtime_data = coordinator
    hass = MagicMock()
    hass.config_entries.async_entries.return_value = [entry]
    return hass


def _call(**data) -> MagicMock:
    call = MagicMock()
    call.data = GET_LOG_SCHEMA(data)
    return call


@pytest.mark.asyncio
async def test_get_log_service_limits_and_passes_id() -> None:
    coordinator = MagicMock()
    coordinator.async_read_log = AsyncMock(
        return_value=parse_log(ACCESS_LOG, "access", UTC)
    )
    result = await _async_get_log(
        _hass_with_entry(coordinator), _call(log="access", id=3, limit=2)
    )
    coordinator.async_read_log.assert_awaited_once_with("access", 3)
    assert result["count"] == 2
    assert result["total"] == 3


@pytest.mark.asyncio
async def test_get_log_service_ignores_id_for_system_log() -> None:
    coordinator = MagicMock()
    coordinator.async_read_log = AsyncMock(return_value=[])
    await _async_get_log(_hass_with_entry(coordinator), _call(log="system", id=5))
    coordinator.async_read_log.assert_awaited_once_with("system", None)


@pytest.mark.asyncio
async def test_get_log_service_errors() -> None:
    coordinator = MagicMock()
    coordinator.async_read_log = AsyncMock(side_effect=FlexCCommandTimeout("slow"))
    hass = _hass_with_entry(coordinator)
    with pytest.raises(ServiceValidationError):
        await _async_get_log(hass, _call(log="access"))
    with pytest.raises(HomeAssistantError):
        await _async_get_log(hass, _call(log="zone", id=1))
    hass.config_entries.async_entries.return_value = []
    with pytest.raises(ServiceValidationError):
        await _async_get_log(hass, _call(log="system"))


@pytest.mark.parametrize(("event_id", "expected"), [("7013", True), ("7014", False)])
def test_mapping_gate_events_update_state(event_id, expected) -> None:
    coordinator = MagicMock(spec=SpcFlexCMappingGateCoordinator)
    coordinator.state = SpcState(
        mapping_gates={2: MappingGateState(mg_id=2, state=not expected)}
    )
    coordinator._apply_door_event.return_value = False
    event = {"EV_ID": event_id, "MG_ID": "2"}
    assert SpcFlexCMappingGateCoordinator._apply_event_state(coordinator, event)
    assert coordinator.state.mapping_gates[2].state is expected
    # Same state again, or an unknown gate: nothing changes.
    assert not SpcFlexCMappingGateCoordinator._apply_event_state(coordinator, event)
    assert not SpcFlexCMappingGateCoordinator._apply_event_state(
        coordinator, {"EV_ID": event_id, "MG_ID": "9"}
    )


def test_active_alerts_sensor() -> None:
    from custom_components.spc_flexc.sensor import SpcActiveAlertsSensor

    coordinator = MagicMock()
    coordinator.entry.entry_id = "test"
    coordinator.entry.data = {"host": "192.0.2.1"}
    coordinator.data = SpcState()
    sensor = SpcActiveAlertsSensor(coordinator)
    assert sensor.native_value == 0
    assert sensor.extra_state_attributes == {"alerts": []}
    coordinator.data.alerts = [{"event_id": 3006, "state": 1}]
    assert sensor.native_value == 1
    assert sensor.extra_state_attributes["alerts"] == [
        {"event_id": 3006, "state": 1, "description": "Door Forced Open"}
    ]


def test_access_log_types_mapped_2026_11_13() -> None:
    """Types 6, 24 and 25 as the web page's access log shows them."""
    from custom_components.spc_flexc.flexc.logs import ACCESS_LOG_TYPES

    assert ACCESS_LOG_TYPES[6] == "door_left_open"
    assert ACCESS_LOG_TYPES[24] == "unknown_card"
    assert ACCESS_LOG_TYPES[25] == "code_lockout"


def test_result_codes_are_described() -> None:
    from custom_components.spc_flexc.flexc.flexml import describe_result

    assert (
        describe_result("78")
        == "RESULT='78' (not allowed while the panel is in installer mode)"
    )
    assert describe_result("65").endswith(
        "(not allowed for this login or command profile)"
    )
    assert describe_result("999") == "RESULT='999'"


@pytest.mark.asyncio
async def test_get_log_service_does_not_return_undecoded_fields() -> None:
    coordinator = MagicMock()
    coordinator.async_read_log = AsyncMock(
        return_value=[{"time": None, "text": "x", "raw": "076F", "data": "AB"}]
    )
    result = await _async_get_log(_hass_with_entry(coordinator), _call(log="system"))
    assert result["entries"] == [{"time": None, "text": "x"}]


@pytest.mark.asyncio
async def test_get_log_service_command_not_permitted() -> None:
    coordinator = MagicMock()
    coordinator.async_read_log = AsyncMock(
        side_effect=FlexMLReplyError("refused", code="65")
    )
    hass = _hass_with_entry(coordinator)
    with pytest.raises(HomeAssistantError) as err:
        await _async_get_log(hass, _call(log="system"))
    assert err.value.translation_key == "log_not_permitted"
    assert err.value.translation_placeholders["command"] == "GET_SYSTEM_LOG"
    coordinator.async_read_log.side_effect = FlexMLReplyError("bad", code="102")
    with pytest.raises(HomeAssistantError) as err:
        await _async_get_log(hass, _call(log="system"))
    assert err.value.translation_key == "log_read_failed"


@pytest.mark.asyncio
async def test_get_log_service_one_read_at_a_time() -> None:
    import asyncio

    started = asyncio.Event()
    release = asyncio.Event()

    async def slow_read(*_args):
        started.set()
        await release.wait()
        return []

    coordinator = MagicMock()
    coordinator.async_read_log = slow_read
    hass = _hass_with_entry(coordinator)
    first = asyncio.ensure_future(_async_get_log(hass, _call(log="system")))
    await started.wait()
    with pytest.raises(HomeAssistantError) as err:
        await _async_get_log(hass, _call(log="system"))
    assert err.value.translation_key == "log_read_busy"
    release.set()
    assert (await first)["count"] == 0
    # Free again once the first read has finished.
    assert (await _async_get_log(hass, _call(log="system")))["count"] == 0


@pytest.mark.asyncio
async def test_get_log_is_for_administrators_only(hass, hass_read_only_user) -> None:
    from homeassistant.core import Context
    from homeassistant.exceptions import Unauthorized

    from custom_components.spc_flexc.const import DOMAIN
    from custom_components.spc_flexc.services import async_setup_services

    async_setup_services(hass)
    user = hass_read_only_user
    assert not user.is_admin
    with pytest.raises(Unauthorized):
        await hass.services.async_call(
            DOMAIN,
            "get_log",
            {"log": "system"},
            blocking=True,
            return_response=True,
            context=Context(user_id=user.id),
        )


async def test_get_log_runs_without_a_user_for_automations(hass) -> None:
    from custom_components.spc_flexc.const import DOMAIN
    from custom_components.spc_flexc.services import async_setup_services

    async_setup_services(hass)
    # Past the admin check: fails only because no panel is loaded.
    with pytest.raises(ServiceValidationError, match="no_loaded_entry"):
        await hass.services.async_call(
            DOMAIN, "get_log", {"log": "system"}, blocking=True, return_response=True
        )


# Admin only since 2.0.0-beta.12: everything that changes the panel's
# configuration or shows personal data. Operating the alarm and the doors
# stays open to every user.
ADMIN_ONLY_SERVICES = {
    "add_calendar": {"calendar_id": 4, "name": "Test"},
    "add_calendar_exception": {
        "name": "Test",
        "start_date": "2030-01-01",
        "calendars": [1],
    },
    "add_user": {"user_id": 95, "name": "Test", "profiles": [6], "pin": "1234"},
    "add_user_profile": {"profile_id": 7, "name": "Test"},
    "assign_unknown_card": {
        "user_id": 95,
        "last_presented_seconds": "23/12/2026 16:46:19",
    },
    "delete_calendar": {"calendar_id": 1},
    "delete_calendar_exception": {"exception_id": 1},
    "delete_user": {"user_id": 95},
    "delete_user_profile": {"profile_id": 7},
    "disable_pin_management": {"user_id": 95},
    "edit_calendar_exception": {"exception_id": 1, "name": "Test"},
    "edit_user": {"user_id": 95, "name": "Test"},
    "edit_user_profile": {"profile_id": 7, "name": "Test"},
    "edit_zone": {"zone_id": 12, "name": "Test"},
    "enable_pin_management": {"user_id": 95, "pin": "1234"},
    "engineer_login": {"username": "x", "password": "y"},
    "engineer_logout": {},
    "get_unknown_cards": {},
    "get_user_status": {"user_id": 95},
    "set_calendar": {"calendar_id": 1},
    "set_calendar_week": {"calendar_id": 1, "week_type": 1},
    "set_clock": {},
    "set_engineer_mode": {"enter": True},
    "set_pin": {"user_id": 95, "pin": "1234"},
    "set_wireless_zone": {"radio_id": "1000001", "zone_id": 31},
}


@pytest.mark.asyncio
async def test_configuration_services_are_for_administrators_only(
    hass, hass_read_only_user
) -> None:
    from homeassistant.core import Context
    from homeassistant.exceptions import Unauthorized

    from custom_components.spc_flexc.const import DOMAIN
    from custom_components.spc_flexc.services import async_setup_services

    async_setup_services(hass)
    registered = set(hass.services.async_services_for_domain(DOMAIN))
    assert set(ADMIN_ONLY_SERVICES) <= registered
    for service, data in ADMIN_ONLY_SERVICES.items():
        with pytest.raises(Unauthorized):
            await hass.services.async_call(
                DOMAIN,
                service,
                data,
                blocking=True,
                return_response=service in ("get_unknown_cards", "get_user_status"),
                context=Context(user_id=hass_read_only_user.id),
            )
    # What is left open: operating, not configuring.
    assert registered - set(ADMIN_ONLY_SERVICES) == {
        "clear_alerts",
        "get_activity",
        "get_log",  # admin only already, see above
        "get_wireless",
        "get_zone_config",
    }


@pytest.mark.asyncio
async def test_configuration_services_run_for_automations_and_admins(
    hass, hass_admin_user
) -> None:
    from homeassistant.core import Context

    from custom_components.spc_flexc.const import DOMAIN
    from custom_components.spc_flexc.services import async_setup_services

    async_setup_services(hass)
    # Past the admin check: fails only because no panel is loaded.
    for context in (None, Context(user_id=hass_admin_user.id)):
        with pytest.raises(ServiceValidationError, match="no_loaded_entry"):
            await hass.services.async_call(
                DOMAIN,
                "set_pin",
                {"user_id": 95, "pin": "1234"},
                blocking=True,
                context=context,
            )


def test_assign_unknown_card_needs_the_time_to_the_second() -> None:
    import voluptuous as vol

    from custom_components.spc_flexc.services import ASSIGN_UNKNOWN_CARD_SCHEMA

    ok = {"user_id": 95, "last_presented_seconds": "23/12/2026 16:46:19"}
    ASSIGN_UNKNOWN_CARD_SCHEMA(ok)
    ASSIGN_UNKNOWN_CARD_SCHEMA({**ok, "last_presented_seconds": "16461923122026"})
    for bad in ("23/12/2026 16:46", "", "01020323"):
        with pytest.raises(vol.Invalid):
            ASSIGN_UNKNOWN_CARD_SCHEMA({**ok, "last_presented_seconds": bad})
