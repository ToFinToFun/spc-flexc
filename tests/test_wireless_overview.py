"""The Wireless tab's overview, linking a detector to a zone, and repair issues."""

from datetime import UTC, datetime, timedelta
from types import MethodType, SimpleNamespace
from unittest.mock import MagicMock

import pytest

from custom_components.spc_flexc.const import (
    CONF_WIRELESS_RADIO_IDS,
    CONF_WIRELESS_ZONES,
    DOMAIN,
    WIRELESS_SILENT_AFTER,
)
from custom_components.spc_flexc.models import SpcState, ZoneState
from custom_components.spc_flexc.wireless import (
    report_facts,
    silent_after,
    wireless_overview,
    wireless_problem_names,
)

NOW = datetime(2026, 12, 20, 14, 10, tzinfo=UTC)
# Made-up radio IDs.
DOOR, WINDOW, SMOKE, NEW, GONE = "1000001", "1000004", "1000009", "1000020", "1000030"


def _seen(minutes: float) -> str:
    return (NOW - timedelta(minutes=minutes)).isoformat()


def _coordinator(links: dict[str, str], sensors: dict[str, dict]) -> MagicMock:
    # Each detector's own log was read just now unless a test says otherwise.
    sensors = {
        radio_id: {"log_read": NOW.isoformat(), **entry}
        for radio_id, entry in sensors.items()
    }
    state = SpcState()
    state.zones = {
        25: ZoneState(25, name="Entredörr", input_state=0, status=0),
        31: ZoneState(31, name="Dörr Köket", input_state=0, status=0),
        36: ZoneState(36, name="Vardagsrumsfönster", input_state=0, status=2),
        39: ZoneState(39, name="Brand Plan1", input_state=6, status=2),
        40: ZoneState(40, name="Brand Plan2", input_state=7, status=0),
    }
    state.wireless_sensors = sensors
    state.wireless_receiver = True
    coordinator = MagicMock()
    coordinator.data = state
    coordinator.state = state
    coordinator.entry.entry_id = "entry"
    coordinator.entry.options = {
        CONF_WIRELESS_ZONES: ["31", "36", "39", "40"],
        CONF_WIRELESS_RADIO_IDS: links,
    }
    coordinator._wireless_read_at = 1.0
    coordinator._wireless_logs_read = True
    coordinator._wireless_unsupported = False
    return coordinator


def _sensor(minutes: float, status: int = 0, battery: int = 0) -> dict:
    return {
        "last_seen": _seen(minutes),
        "signal": 9,
        "battery": battery,
        "status": status,
        "status_text": {0: "ok", 1: "tamper", 2: "alarm"}[status],
        "receiver_id": 0,
        "heard": 5,
    }


def _by_radio(overview: dict) -> dict[str, dict]:
    return {d["radio_id"]: d for d in overview["detectors"]}


def test_overview_problems_per_detector_and_zone() -> None:
    coordinator = _coordinator(
        {"31": DOOR, "36": WINDOW, "39": SMOKE},
        {
            DOOR: _sensor(4),
            WINDOW: _sensor(10, status=1),
            SMOKE: {"heard": 0},
            NEW: _sensor(1, battery=1),
        },
    )
    overview = wireless_overview(coordinator, NOW)
    detectors = _by_radio(overview)

    assert detectors[DOOR]["problems"] == []
    assert detectors[DOOR]["zone_name"] == "Dörr Köket"
    assert detectors[WINDOW]["problems"] == ["tamper"]
    # Linked but never heard, and the panel reports its zone missing.
    assert detectors[SMOKE]["problems"] == ["missing"]
    assert detectors[NEW]["problems"] == ["battery", "unlinked"]
    # Unlinked detectors first, then by zone.
    assert [d["radio_id"] for d in overview["detectors"]] == [NEW, DOOR, WINDOW, SMOKE]
    # Zone 40 is wireless, offline, and has no detector linked.
    assert overview["zones_without_detector"] == [
        {
            "zone_id": 40,
            "zone_name": "Brand Plan2",
            "zone_missing": True,
            "zone_tamper": False,
            "zone_fire": False,
            "zone_isolated": False,
            "problems": ["missing"],
        }
    ]
    # The wired zone 25 is not offered for linking.
    assert [z["zone_id"] for z in overview["zones"]] == [31, 36, 39, 40]


def test_silent_after_the_limit_only() -> None:
    limit = WIRELESS_SILENT_AFTER / 60
    coordinator = _coordinator(
        {"31": DOOR, "36": WINDOW},
        {DOOR: _sensor(limit - 1), WINDOW: _sensor(limit + 1)},
    )
    detectors = _by_radio(wireless_overview(coordinator, NOW))
    assert detectors[DOOR]["problems"] == []
    assert detectors[WINDOW]["problems"] == ["silent"]


def _log(*minutes_and_signals: tuple[float, int]) -> list[dict]:
    return [{"time": _seen(m), "signal": s} for m, s in minutes_and_signals]


def test_report_interval_ignores_openings_and_one_outage() -> None:
    # Every 32 minutes, a door opened and closed 2 s apart, one long outage.
    lines = _log(*((32 * n, 9) for n in range(20)))
    lines[1:1] = _log((31.9, 9), (31.95, 9))
    lines += _log((32 * 19 + 900, 9))
    assert report_facts(lines)["report_interval"] == 32 * 60
    assert silent_after(32 * 60) == 80 * 60
    # A detector that reports often is noticed sooner, but not below the floor.
    assert silent_after(7 * 60) == 20 * 60
    # Rare reports, too few of them, or a line without a usable time.
    assert silent_after(5 * 3600) == WIRELESS_SILENT_AFTER
    assert report_facts(_log((0, 9), (32, 9)))["report_interval"] is None
    assert report_facts([{"time": None}])["report_interval"] is None
    assert silent_after(None) == WIRELESS_SILENT_AFTER


def test_weak_signal_needs_several_reports_in_a_row() -> None:
    assert report_facts(_log((0, 0), (31, 1), (62, 2), (93, 9)))["weak_signal"]
    assert not report_facts(_log((0, 0), (31, 5), (62, 0)))["weak_signal"]
    # Opening and closing at once is one report, not two.
    assert not report_facts(_log((0, 1), (0.03, 1), (31, 1)))["weak_signal"]
    assert not report_facts(_log((0, 1)))["weak_signal"]


def test_silent_by_its_own_interval_and_weak_and_zone_tamper() -> None:
    quick = {**_sensor(25), "report_interval": 7 * 60, "weak_signal": True}
    slow = {**_sensor(25), "report_interval": 32 * 60, "weak_signal": True}
    coordinator = _coordinator({"31": DOOR, "36": WINDOW}, {DOOR: quick, WINDOW: slow})
    coordinator.data.zones[36].input_state = 3
    detectors = _by_radio(wireless_overview(coordinator, NOW))
    # Its last signal says nothing once it is silent.
    assert detectors[DOOR]["problems"] == ["silent"]
    # The zone shows the tamper before the detector's log is read again.
    assert detectors[WINDOW]["problems"] == ["tamper", "weak"]


@pytest.mark.asyncio
async def test_get_wireless_names_the_zone_entity(hass, monkeypatch) -> None:
    from homeassistant.helpers import entity_registry as er

    from custom_components.spc_flexc import services

    coordinator = _coordinator({"31": DOOR}, {DOOR: _sensor(1), NEW: _sensor(1)})
    monkeypatch.setattr(services, "_coordinator", lambda _hass, _call: coordinator)
    entity = er.async_get(hass).async_get_or_create(
        "sensor", DOMAIN, "entry_zone_31_status"
    )
    overview = await services._async_get_wireless(hass, SimpleNamespace(data={}))
    detectors = _by_radio(overview)
    assert detectors[DOOR]["zone_entity"] == entity.entity_id
    assert detectors[NEW]["zone_entity"] is None


def test_before_the_logs_are_read_nothing_is_called_missing() -> None:
    coordinator = _coordinator({"31": DOOR}, {})
    coordinator._wireless_read_at = None
    coordinator._wireless_logs_read = False
    assert _by_radio(wireless_overview(coordinator, NOW))[DOOR]["problems"] == []
    # Nor when the panel does not allow the wireless log.
    coordinator._wireless_read_at = 1.0
    coordinator._wireless_logs_read = True
    coordinator._wireless_unsupported = True
    assert _by_radio(wireless_overview(coordinator, NOW))[DOOR]["problems"] == []


def test_a_link_to_a_deleted_zone_counts_as_unlinked() -> None:
    coordinator = _coordinator({"77": GONE}, {GONE: _sensor(2)})
    detector = _by_radio(wireless_overview(coordinator, NOW))[GONE]
    assert detector["zone_id"] is None
    assert detector["problems"] == ["unlinked"]


def test_problem_lines_hold_facts_only() -> None:
    from custom_components.spc_flexc.wireless import wireless_problem_lines

    coordinator = _coordinator(
        {"36": WINDOW, "39": SMOKE},
        {WINDOW: _sensor(1, status=1), SMOKE: {"heard": 0}, NEW: _sensor(1)},
    )
    lines = wireless_problem_lines(wireless_overview(coordinator, NOW))
    assert set(lines) == {"missing", "tamper", "unlinked"}
    (tamper,) = lines["tamper"]
    assert tamper.startswith(f"- 36 Vardagsrumsfönster · {WINDOW} · ")
    assert lines["unlinked"][0].startswith(f"- – · {NEW} · ")
    # Never heard: no time.
    assert any(line.endswith(" · –") for line in lines["missing"])


def test_problem_names_use_the_zone_or_the_radio_id() -> None:
    coordinator = _coordinator(
        {"36": WINDOW, "39": SMOKE},
        {WINDOW: _sensor(1, status=1), SMOKE: {"heard": 0}, NEW: _sensor(1)},
    )
    names = wireless_problem_names(wireless_overview(coordinator, NOW))
    assert names == {
        "missing": ["39 Brand Plan1", "40 Brand Plan2"],
        "tamper": ["36 Vardagsrumsfönster"],
        "unlinked": [NEW],
    }


@pytest.mark.asyncio
async def test_repair_issues_follow_the_problems(hass, monkeypatch) -> None:
    from homeassistant.helpers import issue_registry as ir
    from homeassistant.util import dt as dt_util

    from custom_components.spc_flexc.coordinator import SpcFlexCCoordinator

    # The detectors' times are relative to NOW, so the clock must be too.
    monkeypatch.setattr(dt_util, "now", lambda *_: NOW)
    coordinator = _coordinator(
        {"36": WINDOW}, {WINDOW: _sensor(1, status=1), NEW: _sensor(1)}
    )
    coordinator.hass = hass
    sync = MethodType(SpcFlexCCoordinator._sync_wireless_issues, coordinator)
    sync()
    registry = ir.async_get(hass)
    ids = {i for d, i in registry.issues if d == DOMAIN}
    assert ids == {
        "wireless_entry_tamper",
        "wireless_entry_unlinked",
        "wireless_entry_missing",  # zones 39 and 40 missing/offline
    }
    issue = registry.async_get_issue(DOMAIN, "wireless_entry_tamper")
    assert issue.translation_placeholders == {
        "count": "1",
        "names": f"- 36 Vardagsrumsfönster · {WINDOW} · 9 · "
        + dt_util.as_local(datetime.fromisoformat(_seen(1))).strftime("%Y-%m-%d %H:%M"),
    }

    # The cover is closed, the new detector linked, the smoke detectors back.
    coordinator.state.zones[39].input_state = 0
    coordinator.state.zones[40].input_state = 0
    coordinator.state.wireless_sensors = {WINDOW: _sensor(1), NEW: _sensor(1)}
    coordinator.entry.options[CONF_WIRELESS_RADIO_IDS] = {"36": WINDOW, "40": NEW}
    sync()
    assert {i for d, i in registry.issues if d == DOMAIN} == set()


@pytest.mark.asyncio
async def test_set_wireless_zone_links_moves_and_unlinks(hass, monkeypatch) -> None:
    from homeassistant.exceptions import ServiceValidationError

    from custom_components.spc_flexc import services

    coordinator = _coordinator({"31": DOOR, "36": WINDOW}, {})
    entry = coordinator.entry
    updates: list[dict] = []

    def update_entry(_entry, options):
        updates.append(options)
        entry.options = options

    monkeypatch.setattr(hass.config_entries, "async_update_entry", update_entry)
    monkeypatch.setattr(services, "_coordinator", lambda _hass, _call: coordinator)

    async def call(**data) -> None:
        await services._async_set_wireless_zone(hass, SimpleNamespace(data=data))

    # A new detector onto zone 25, which was not chosen as wireless.
    await call(radio_id=NEW, zone_id=25)
    assert entry.options[CONF_WIRELESS_RADIO_IDS] == {
        "31": DOOR,
        "36": WINDOW,
        "25": NEW,
    }
    assert "25" in entry.options[CONF_WIRELESS_ZONES]

    # Moving the window detector onto zone 31 unlinks the door detector there.
    await call(radio_id=WINDOW, zone_id=31)
    assert entry.options[CONF_WIRELESS_RADIO_IDS] == {"25": NEW, "31": WINDOW}

    # No zone: unlinked.
    await call(radio_id=NEW)
    assert entry.options[CONF_WIRELESS_RADIO_IDS] == {"31": WINDOW}

    with pytest.raises(ServiceValidationError):
        await call(radio_id=NEW, zone_id=99)
    assert len(updates) == 3


def test_repair_issues_never_stop_polling() -> None:
    from custom_components.spc_flexc.coordinator import SpcFlexCCoordinator

    coordinator = _coordinator({}, {})
    sync = MethodType(SpcFlexCCoordinator._sync_wireless_issues, coordinator)
    # First update: no data yet.
    coordinator.data = None
    sync()
    # Something unexpected in the data: logged, not raised.
    coordinator.data = SimpleNamespace()
    sync()


def test_a_detector_whose_own_log_was_not_read_is_not_called_missing() -> None:
    # The logs of other detectors were read, but this one was skipped (too
    # slow) or not reached in a failed round: unknown, not missing.
    coordinator = _coordinator({"31": DOOR}, {})
    coordinator._wireless_logs_read = True
    coordinator.data.wireless_sensors.pop(DOOR, None)
    assert (
        "missing"
        not in _by_radio(wireless_overview(coordinator, NOW))[DOOR]["problems"]
    )
    # Read and never heard: missing.
    coordinator.data.wireless_sensors[DOOR] = {"heard": 0, "log_read": NOW.isoformat()}
    assert "missing" in _by_radio(wireless_overview(coordinator, NOW))[DOOR]["problems"]


def test_silent_only_on_a_log_read_after_it_should_have_reported() -> None:
    limit = WIRELESS_SILENT_AFTER / 60
    # Last heard limit+5 minutes ago; its own log was last read 8 minutes ago,
    # when it was not yet overdue: not silent yet.
    coordinator = _coordinator(
        {"36": WINDOW},
        {
            WINDOW: {
                **_sensor(limit + 5),
                "log_read": (NOW - timedelta(minutes=8)).isoformat(),
            }
        },
    )
    assert _by_radio(wireless_overview(coordinator, NOW))[WINDOW]["problems"] == []
    # Read just now and still nothing newer: silent.
    coordinator.data.wireless_sensors[WINDOW]["log_read"] = NOW.isoformat()
    assert _by_radio(wireless_overview(coordinator, NOW))[WINDOW]["problems"] == [
        "silent"
    ]


def test_silent_by_age_when_its_own_log_has_not_been_read_for_a_while() -> None:
    # Its log reads keep failing (or it is skipped as too slow): judged on
    # age alone again, so a dead detector is still reported.
    limit = WIRELESS_SILENT_AFTER / 60
    coordinator = _coordinator(
        {"36": WINDOW},
        {
            WINDOW: {
                **_sensor(limit + 5),
                "log_read": (NOW - timedelta(minutes=limit)).isoformat(),
            }
        },
    )
    assert _by_radio(wireless_overview(coordinator, NOW))[WINDOW]["problems"] == [
        "silent"
    ]


def test_not_silent_while_we_skip_its_log_ourselves() -> None:
    # Skipped by us for up to an hour (too slow): unknown, not silent.
    limit = WIRELESS_SILENT_AFTER / 60
    coordinator = _coordinator(
        {"36": WINDOW},
        {
            WINDOW: {
                **_sensor(limit + 5),
                "log_read": (NOW - timedelta(minutes=30)).isoformat(),
            }
        },
    )
    assert _by_radio(wireless_overview(coordinator, NOW))[WINDOW]["problems"] == []
