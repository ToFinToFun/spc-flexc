"""Wireless detectors: which zone each is on and what is wrong with it.

FlexC names a detector only by its radio ID (GET_WIRELESS_LOG); no command
says which zone it is on or what kind of detector it is. The owner links a
radio ID to a zone (option ``wireless_radio_ids``, zone -> radio ID). This
module joins the detector logs, the links and the zones into one overview,
used by the ``get_wireless`` action (the card's Wireless tab) and by the
repair issues, so both say the same.
"""

from __future__ import annotations

from datetime import datetime
from itertools import pairwise
from typing import TYPE_CHECKING, Any

from homeassistant.util import dt as dt_util

from .const import (
    CONF_WIRELESS_RADIO_IDS,
    WIRELESS_LOG_INTERVAL,
    WIRELESS_SILENT_AFTER,
    WIRELESS_SILENT_FACTOR,
    WIRELESS_SILENT_MIN,
    WIRELESS_UNREADABLE_RETRY,
    WIRELESS_WEAK_REPORTS,
    WIRELESS_WEAK_SIGNAL,
)

if TYPE_CHECKING:
    from .coordinator import SpcFlexCCoordinator

# Zone input states (GET_ZONE_STATUS INPUT) the panel uses for a detector it
# no longer hears: 6 missing, 7 offline.
_ZONE_INPUT_MISSING = (6, 7)
# 3 disconnected: what a wireless zone shows while its detector is tampered.
# The zone is updated at once, the detector's log only every few minutes.
_ZONE_INPUT_TAMPER = 3

# Lines closer together than this are one report: opening and closing a door
# writes a line each, and a detector may repeat itself.
_SAME_REPORT = 60.0
# Reports looked at, and needed, to tell how often a detector reports.
_INTERVAL_REPORTS = 50
_INTERVAL_REPORTS_MIN = 5

# Problems, most serious first. "missing": the panel reports the detector's
# zone missing/offline, or a linked detector has never been heard.
PROBLEMS = ("missing", "silent", "tamper", "battery", "weak", "unlinked")


def _reports(records: list[dict[str, Any]]) -> list[tuple[datetime, Any]]:
    """Time and signal of each separate report, newest first."""
    reports: list[tuple[datetime, Any]] = []
    for record in records:
        try:
            when = datetime.fromisoformat(str(record.get("time")))
        except ValueError:
            continue
        if reports and (reports[-1][0] - when).total_seconds() < _SAME_REPORT:
            continue
        reports.append((when, record.get("signal")))
    return reports


def report_facts(records: list[dict[str, Any]]) -> dict[str, Any]:
    """How often a detector reports and whether its signal stays weak.

    ``records`` is its log, newest first. The interval (seconds) is one that
    nine of ten gaps stay within: opening a door makes gaps shorter, and an
    old outage makes a single one longer. None until there are enough.
    """
    reports = _reports(records)
    gaps = sorted(
        (newer[0] - older[0]).total_seconds()
        for newer, older in pairwise(reports[:_INTERVAL_REPORTS])
    )
    interval = None
    if len(gaps) >= _INTERVAL_REPORTS_MIN:
        interval = round(gaps[(9 * len(gaps) + 9) // 10 - 1])
    signals = [signal for _, signal in reports[:WIRELESS_WEAK_REPORTS]]
    weak = len(signals) == WIRELESS_WEAK_REPORTS and all(
        isinstance(signal, int) and signal <= WIRELESS_WEAK_SIGNAL for signal in signals
    )
    return {"report_interval": interval, "weak_signal": weak}


def silent_after(interval: int | None) -> int:
    """Seconds without a report after which a detector counts as silent."""
    if interval is None:
        return WIRELESS_SILENT_AFTER
    limit = max(round(interval * WIRELESS_SILENT_FACTOR), WIRELESS_SILENT_MIN)
    return min(limit, WIRELESS_SILENT_AFTER)


def wireless_links(coordinator: SpcFlexCCoordinator) -> dict[str, int]:
    """Radio ID -> zone, as the owner linked them."""
    configured = coordinator.entry.options.get(CONF_WIRELESS_RADIO_IDS) or {}
    links: dict[str, int] = {}
    for zone_id, radio_id in configured.items():
        radio_id = str(radio_id).strip()
        if radio_id.isdigit() and str(zone_id).isdigit():
            links[radio_id] = int(zone_id)
    return links


def wireless_zone_ids(coordinator: SpcFlexCCoordinator) -> list[int]:
    """Zones whose input is on the wireless receiver, or linked to a detector."""
    # Imported here: flexc.device imports the coordinator, which imports this.
    from .flexc.device import zone_hardware

    zones = coordinator.data.zones
    found = {z for z in zones if zone_hardware(coordinator, z)[0] == "wireless"}
    found.update(z for z in wireless_links(coordinator).values() if z in zones)
    return sorted(found)


def _zone_info(coordinator: SpcFlexCCoordinator, zone_id: int | None) -> dict[str, Any]:
    zone = coordinator.data.zones.get(zone_id) if zone_id is not None else None
    if zone is None:
        return {
            "zone_id": zone_id,
            "zone_name": None,
            "zone_missing": False,
            "zone_tamper": False,
            "zone_fire": False,
        }
    return {
        "zone_id": zone_id,
        "zone_name": zone.name,
        "zone_missing": zone.input_state in _ZONE_INPUT_MISSING,
        "zone_tamper": zone.input_state == _ZONE_INPUT_TAMPER,
        "zone_fire": zone.zone_type == 3,
        "zone_isolated": bool(zone.isolated or zone.status == 2),
    }


def _seconds_since(value: Any, now: datetime) -> float | None:
    if not value:
        return None
    try:
        return (now - datetime.fromisoformat(str(value))).total_seconds()
    except (TypeError, ValueError):
        return None


def wireless_overview(
    coordinator: SpcFlexCCoordinator, now: datetime
) -> dict[str, Any]:
    """Every detector and every wireless zone without one, with its problems."""
    data = coordinator.data
    links = wireless_links(coordinator)
    # Until the logs are read (or when the command is not allowed) "never
    # heard" and "silent" are unknown, not problems.
    # Set after the first readable wireless log reply, not when a round
    # starts: a round that failed says nothing about the detectors.
    logs_read = getattr(coordinator, "_wireless_logs_read", False) is True and not (
        getattr(coordinator, "_wireless_unsupported", False)
    )
    radio_ids = list(dict.fromkeys([*data.wireless_sensors, *links]))
    detectors: list[dict[str, Any]] = []
    for radio_id in radio_ids:
        entry = data.wireless_sensors.get(radio_id) or {}
        zone_id = links.get(radio_id)
        if zone_id is not None and zone_id not in data.zones:
            zone_id = None  # the zone was deleted on the panel
        zone = _zone_info(coordinator, zone_id)
        age = _seconds_since(entry.get("last_seen"), now)
        limit = silent_after(entry.get("report_interval"))
        problems: list[str] = []
        # Judged only on this detector's own log: one that was skipped (too
        # slow) or not reached in a failed round is unknown, not a problem.
        # "Silent" needs a log read after the detector should have reported.
        # When its own log has not been read for a long while (reads keep
        # failing), silence is judged on age alone again.
        read_age = _seconds_since(entry.get("log_read"), now) if logs_read else None
        # Longer than any wait of our own (a detector skipped as too slow,
        # or a round of unreadable replies), so those stay unknown.
        recent = read_age is not None and read_age <= (
            WIRELESS_UNREADABLE_RETRY + 2 * WIRELESS_LOG_INTERVAL
        )
        overdue: float | None = None
        if age is not None and read_age is not None:
            overdue = age - read_age if recent else age
        if zone["zone_missing"] or (
            read_age is not None and zone_id is not None and age is None
        ):
            problems.append("missing")
        elif read_age is not None and overdue is not None and overdue > limit:
            problems.append("silent")
        if entry.get("status") == 1 or zone["zone_tamper"]:
            problems.append("tamper")
        if entry.get("battery") not in (None, 0):
            problems.append("battery")
        if entry.get("weak_signal") and not {"missing", "silent"} & set(problems):
            problems.append("weak")
        if zone_id is None:
            problems.append("unlinked")
        detectors.append(
            {
                "radio_id": radio_id,
                **zone,
                "last_seen": entry.get("last_seen"),
                "signal": entry.get("signal"),
                "battery": entry.get("battery"),
                "status": entry.get("status"),
                "status_text": entry.get("status_text"),
                "receiver_id": entry.get("receiver_id"),
                "report_interval": entry.get("report_interval"),
                "silent_after": limit,
                "problems": problems,
            }
        )
    linked_zones = {d["zone_id"] for d in detectors if d["zone_id"] is not None}
    zones_without_detector = []
    for zone_id in wireless_zone_ids(coordinator):
        if zone_id in linked_zones:
            continue
        zone = _zone_info(coordinator, zone_id)
        zones_without_detector.append(
            {**zone, "problems": ["missing"] if zone["zone_missing"] else []}
        )
    detectors.sort(
        key=lambda d: (
            d["zone_id"] is not None,  # unlinked (new) first
            d["zone_id"] or 0,
            d["radio_id"],
        )
    )
    return {
        "receiver": bool(data.wireless_receiver or detectors),
        "logs_read": logs_read,
        "rf_jamming": data.faults.rf_jamming,
        "detectors": detectors,
        "zones_without_detector": zones_without_detector,
        "zones": [
            {"zone_id": z, "zone_name": data.zones[z].name}
            for z in wireless_zone_ids(coordinator)
        ],
        # Every zone, for linking a detector to a zone not taken as wireless.
        "all_zones": [
            {"zone_id": z, "zone_name": zone.name}
            for z, zone in sorted(data.zones.items())
        ],
    }


def _local_minute(value: Any) -> str:
    if not value:
        return "–"
    try:
        when = datetime.fromisoformat(str(value))
    except (TypeError, ValueError):
        return "–"
    return dt_util.as_local(when).strftime("%Y-%m-%d %H:%M")


def wireless_problem_lines(overview: dict[str, Any]) -> dict[str, list[str]]:
    """Problem -> one line per detector or zone, facts only: section, radio
    ID, signal and when it was last heard (local time), "–" where unknown.
    The column names are in the translated issue text."""
    result: dict[str, list[str]] = {problem: [] for problem in PROBLEMS}
    for item in [*overview["detectors"], *overview["zones_without_detector"]]:
        if item.get("zone_id") is None:
            zone = "–"
        elif item.get("zone_name"):
            zone = f"{item['zone_id']} {item['zone_name']}"
        else:
            zone = str(item["zone_id"])
        signal = item.get("signal")
        line = " · ".join(
            [
                zone,
                str(item.get("radio_id") or "–"),
                str(signal) if signal is not None else "–",
                _local_minute(item.get("last_seen")),
            ]
        )
        for problem in item["problems"]:
            result[problem].append(f"- {line}")
    return {problem: lines for problem, lines in result.items() if lines}


def wireless_problem_names(overview: dict[str, Any]) -> dict[str, list[str]]:
    """Problem -> the detectors and zones that have it, as shown to people."""
    result: dict[str, list[str]] = {problem: [] for problem in PROBLEMS}
    for item in [*overview["detectors"], *overview["zones_without_detector"]]:
        if item.get("zone_name"):
            label = f"{item['zone_id']} {item['zone_name']}"
        elif item.get("zone_id") is not None:
            label = str(item["zone_id"])
        else:
            label = str(item["radio_id"])
        for problem in item["problems"]:
            result[problem].append(label)
    return {problem: names for problem, names in result.items() if names}
