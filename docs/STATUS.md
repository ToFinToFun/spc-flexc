# Status

What works, what is verified on a real panel, what is built but untested,
and what is left. The per-command status is in
[FLEXC_PROTOCOL.md](FLEXC_PROTOCOL.md), section *Command catalogue*; this page
is the summary.

## Reference system

Everything marked *verified* was checked on this installation:

| Component | Model | Firmware |
| --- | --- | --- |
| Panel | Vanderbilt SPC4300 (hardware 1.4) | 3.14.1 - R.42341 |
| Door controllers | 2 × SPCA210 2-door expander (3 doors) | 2.05 |
| I/O expanders | 2 × SPCE650 (8 inputs / 2 outputs) | 1.11 |
| Keypads | SPC Comfort Keypad, SPC Keypad | 2.01, 2.09 |
| Home Assistant | Home Assistant OS | 2026.11 |

Four areas, three doors, a few wireless detectors. No modem, fobs, PACE, TWW
tags, camera or verification zones. Other SPC models (SPC4000, SPC5000,
SPC6000) and firmware versions use the same FlexC protocol but are not tested;
reports are welcome.

## Summary

The panel's Command Profile lists 105 FlexC commands.

| Status | Commands |
| --- | --- |
| Used by the integration and checked on the reference panel | 54 |
| Not available on the reference panel (modem, ARC, camera, verification zones) | 7 |
| Not built: user fob/PACE/TWW tag/SMS (the reference panel has no such hardware) | 19 |
| Not built: file, firmware, reset, FlexC administration, X-BUS reconfiguration (can disrupt the panel) | 13 |
| Not built: other (see *Left to do*) | 12 |

### Verified on the reference panel

- FlexC link: handshake, AES-256, chunked long replies, reconnects.
- Status: panel, areas, zones, doors, Mapping Gates, system alerts, X-BUS,
  FlexC ATS/ATP, Ethernet, power supply.
- Alarm: set/unset per area and globally, part set, arming errors.
- Zones: inhibit, isolate, restore; zone configuration (`EDIT_ZONE`, needs the
  engineer login in full engineer mode).
- Doors: Normal, Unlocked, Momentary, Blocked; entry granted/denied, door
  contact, exit button, who unlocked, last passage.
- Mapping Gates: read and control.
- System alerts: inhibit/isolate per alert, clear alerts, silence bells,
  ATP test call.
- Users: list, edit, add, delete, PIN change (current PIN checked by the panel), PIN change without the current PIN, cards, unknown
  cards, user status, user profiles.
- Calendars: read, edit, week types, add/delete, exception days.
- Logs: system, access per door, zone, wireless, FlexC ATS/ATP.
- Panel clock (`set_clock`), panel settings (`READ_INTRUDER_CFG`), languages.
- Engineer login: full engineer mode on/off.
- Events: every FlexC event is fired as `spc_flexc_event` and shown in the
  logbook and the activity card.

### Not available on the reference panel

See also [CAPABILITIES.md](CAPABILITIES.md).

Modem status and log, ARC log, camera image, verification zones, virtual
keypad (`17` on this panel), user fobs/PACE/TWW tags/SMS.

## Important panel behaviour

**Save every configuration change.** A FlexC change to users, profiles,
calendars or zones is only held in the panel's memory. Unless
`CMD_SAVE_CONFIG` follows, the panel's checksum check fails within about a
minute and it restarts with the last saved configuration: the change is lost
and the alarm system is interrupted. The integration sends `SAVE_CONFIG`
right after every configuration change. After a write, the system log shows
"Saving panel configuration" and no system start. The check can come as
soon as 6 s after the edit, so a failed save is repeated at once, and
`READ_CONFIG_HEADERS` (the last save times) shows whether it saved.

**Never send a partial edit.** `EDIT_USER` and `EDIT_CALENDAR` need the whole
record read back first. `EDIT_HOLDUP_CONFIG` without attributes overwrote
the hold-up fields once. `EDIT_CALENDAR` clears the times of all three week
types, so `set_calendar` sends them back with `EDIT_CALENDAR_WEEK`.

**PINs.** The panel stores each PIN as 8 hex digits: the PIN as an integer
XOR a key that belongs to the user number. The key stays the same for a
user number across delete and add. Result `59` means a wrong key or a PIN
that another user already has; the panel does not say which.
A PIN is checked by logging in to FlexC as the user with the PIN as the
password (`54` = wrong); this only works while the user is within its
validity dates. FlexC accepts PINs of 4-8 digits whatever the panel's PIN
length, and the panel does not notice a wrong key; the integration checks the
PIN length, has the panel check the current PIN before every change, and
stores a key only after the panel accepted the PIN.

**Engineer mode.** In engineer mode the panel refuses many commands and
other web logins. `ENTER_FULL_ENGINEER_MODE` / `EXIT_FULL_ENGINEER_MODE` work
only with the engineer login.

## Words for logins and modes

From Vanderbilt's SPC installation and configuration manual (*Engineer
modes*, *Engineer PINs*, *Adding/Editing User Profiles*), with the Swedish
names the panel shows.

**Engineer (Swedish: Programtekniker).** The installer login. Only the
engineer can enter the engineer modes. The optional engineer login in the
config entry means this login. The normal command login is not an engineer;
the *Engineer mode control* switch exists only when an engineer login is
configured.

**Engineer modes (Swedish: installatörsläge).** *Full Engineer* disables all
alarm settings, reports and output programming; alerts, faults and tampers
must be isolated or cleared before leaving it. *Soft Engineer* has fewer
programming functions and does not affect outputs.

**User (Swedish: Användare).** A panel user; what it may do comes from the
rights in its user profiles (*Limited*, *Standard*, *Manager*). Changing
users and codes needs no engineer mode: the right *Users* (Manager) may
create and edit users with the same or fewer rights.

**Command profile (Swedish: Kommandoprofil).** The FlexC setting that decides
which commands an ATS login may send. Commands from the command login are
logged as user 9995 "Command profile …"; 9995 is not in the user list.

**Global profiles.** Cannot be edited in the browser, only in SPC Manager.
The `GID` attribute in user, profile and calendar records is probably this
global ID (`0` = local); not confirmed.

## Left to do

The one list of what is open; kept up to date. Every function with its
status is in [CAPABILITIES.md](CAPABILITIES.md).

Open (2026-12-23):
1. Released as 2.0.3 (2.0.4 on 2026-12-27: facts-only wireless texts) and installed in Home Assistant via the Marketplace
   (2026-12-23, one restart; no SPC errors, Ethernet counters back).
   Left: a live check at the next unknown card. Not observed: a section
   tamper that waits for a keypad restore (set area, no "Automatisk
   återställning"); expected alarm state 4 until restored.
3. Upstream PR #68: review reply posted 2026-12-23 (issuecomment-8007427561)
   with the branch merged with upstream main and pushed (cc16b3f; all
   opt-in, calendar platform only with the option, back-off after lost
   connections, stale vs fresh, DST). Waiting for the maintainer's bench
   tests; we offered to go through his hardware list side by side.
5. Alarm not shown (2026-12-28, apartment door, area 2 set): the panel sent
   only 3512 "Entry timeout" (logged as "Larm: TIMEOUT FÖR INPASSERINGSTID"),
   no 1000/1001, to both receivers (sequence 2902-2910 complete). Fixed in
   main (598e689): 3512 triggers the area. Event profiles checked
   (2026-12-28, installer mode with OK): ATS 2 Home Assistant uses "SPC Bridge
   Events" (every group, all areas, no exceptions), ATS 1 SPC Connect "Default
   Events [SPC Connect]" (Intruder Alarms on), so the panel did not generate
   1000/1001 at all. Left: release; upstream draft ready (not posted).
   Home Assistant had no notification on SPC alarms at all (homelab side).
6. Apartment (door 2, sections 29 door and 17 window) is in area 2 Garaget,
   so the guests' PIN is refused while the garage is set and opening the door
   starts the garage's entry timer. All 4 areas are used. Plan, when no guests
   and with Jerry's OK, nothing changed yet: read door 2 and sections 29/17
   again; tick "Förbikoppla larm" (ATTRIB 0x02000000, pass while area set) on
   door 2 (engineer web login, no installer mode needed per the door notes);
   find a section type for 29/17 that still reports open/closed but raises no
   intrusion alarm (test it, record the result). The apartment's "alarm" is
   then Home Assistant's: notice when its door/window opens while it is Ledig
   (automation lagenhet_oppet_nar_tom exists). Upstream draft for 3512:
   local/upstream-drafts/issue-entry-timeout-alarm.md (needs the event
   profile check first).
4. Wireless: told the maintainer in #41 (discussioncomment-20671057) that a
   first version is running here; the write-up (local/upstream-drafts)
   is posted when he asks.
Test user 95 stays (it existed before). The old version's backup on Home
Assistant was removed 2026-12-23.

Open question, nothing to build now: how the panel resends events after a
Home Assistant restart or a new FlexC session (not observed; the two
time-check replacements in "Tried and rejected" depended on it).

Done 2026-12-23 (live): own-change marker by reads (web change right after
a change from Home Assistant was read in); PIN change and refusals, rename,
unknown card assigned and removed, on test user 95.

Left as it is (decided 2026-12-07):
- `READ_AREAS_CFG` (area settings): unsolved. Answers `12` to every form
  tried (84 single attribute names, hex masks, pairs with `ID`/`AREA_ID`,
  child elements, which the panel ignores); see *FLEXC_PROTOCOL.md*.
- `VIRTUAL_KEYPAD_CONTROL`: `17` (not available) to everything; not on the
  web page either.
- No value for Home Assistant, so not built: hold-up settings (keywords
  and phone numbers) and the confirmation mode and other undecoded
  `READ_INTRUDER_CFG` fields (`CONF`, `CONFIRM_ZONES`, `POWER_ALT`,
  `VDS_ENABLE`, `SETTING_AUTH_TIME`).
- Only on the web page, and not needed since the status that matters is
  covered: the detector type of wireless zones, three alerts without a
  `SYSALERT` bit (*User Duress*, *User RF FOB Panic*, *Wireless Two Way
  Devices Require Relearning*), and the door controller's lock relay
  (worked out from event `3000` and the door's `GRANTED_TIME`).

Needs hardware or firmware we don't have: fobs, PACE, TWW tags, SMS, modem,
ARC, camera, verification zones; firmware other than 3.14.1.

Deliberately not built (can cut FlexC off or disrupt the panel): firmware and
file transfer, panel reset, FlexC administration, X-BUS reconfiguration,
engineer and manufacturer access grants.

## Tried and rejected

Attempts that were built and reverted, and why (for reports and upstream
write-ups).

- **Section tamper cleared from `RESTORE_ALLOWED` 1 → 0** (2026-12-23):
  on this panel the field disappears after a restore instead of reading
  0, and is never shown for a tamper in a disarmed area (observed on
  section 31). Replaced by: cleared on a fresh read with alarm state 0.
- **Set/unset event mode decided by an area read only** (2026-12-23): the
  event no longer set the mode, so until the read answered an intrusion
  right after setting was dropped (mode still 0), a late alarm after
  unsetting latched again, and an unset followed by a quick set kept the
  old alarm.
- **Set/unset events without the time check, corrected by a read**
  (2026-12-23): an old or resent unset (no `EV_SEQ`, or after a Home
  Assistant restart when the client's resend memory is empty) cleared a
  running alarm, and the read restores the mode but not the alarm; the
  arm/disarm history was overwritten by old events too.
- **Set/unset events told old by `EV_SEQ`** (2026-12-23): the number only
  grows and begins again at 1 at a panel restart (7000 first), checked in
  the FlexC event log. Rejected after review: a resent old 7000 (after a
  Home Assistant restart) wipes the stored numbers so resent old unsets
  clear a running alarm; a missed 7000 leaves every later event looking
  old; events without `EV_SEQ`, and the first start after the update (no
  stored number), have no guard at all. The time check stays.
- **Hold after an interrupted change released by the panel's restart**
  (7000, `EV_SEQ` dropping, or a save time moving) instead of after
  120 s (2026-12-23). Rejected after review: a restart during the write
  itself, or a missed 7000, leaves the hold stuck until Home Assistant
  restarts; a resent old event or our own earlier save releases it by
  mistake; an undo at the panel in engineer mode releases nothing. The
  system log was no help (keeps only the last 100 lines, about three
  hours). The 120 s hold stays.
