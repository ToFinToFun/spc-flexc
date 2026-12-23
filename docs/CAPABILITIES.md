# What works

Every function of the integration, whether it works, and if not, why. Checked
on the reference panel (SPC4300, firmware 3.14.1; see [STATUS.md](STATUS.md)).
Home Assistant shows the same functions live, with the panel's own answers,
in the *Capabilities* sensor (`sensor.spc_capabilities`).

| Mark | Meaning |
| --- | --- |
| ✅ | Works, checked on the panel |
| ⚠️ | Works, with a limit (see the note) |
| 🔒 | Works, needs the engineer login (installer mode) |
| ⚪ | Not tested: hardware or firmware missing here |
| ❌ | Does not work over FlexC |
| ➖ | Left out: no value for Home Assistant |
| 🚫 | Left out on purpose: can disrupt the panel or cut FlexC off |

Everything that changes the panel's configuration or shows personal data is
for Home Assistant administrators only.

## Panel and system

| Function | Status | Note |
| --- | --- | --- |
| Panel status, system alerts, power supply, Ethernet | ✅ | Ethernet traffic counters as optional sensors; the panel has no error or drop counters |
| X-BUS devices | ✅ | |
| Panel settings: system options and timers | ✅ | Read only; FlexC has no command to change them |
| Panel clock | ✅ | |
| Saving changes (`SAVE_CONFIG`) | ✅ | Checked with the save times; repeated once at once if it fails |
| Logs: system, zone, wireless, access per door, FlexC ATS/ATP | ✅ | Read only |
| Events | ✅ | Every FlexC event, in the logbook and the activity card |
| Engineer mode on/off | 🔒 | |
| Confirmation mode (BS8243 etc.) and a few other settings | ➖ | Sent by the panel but not decoded; no value for Home Assistant |
| Grant engineer or manufacturer access | 🚫 | Grants access to the panel |
| Firmware, files, panel reset, FlexC administration, X-BUS reconfiguration | 🚫 | Can cut FlexC off or disrupt the panel |

## Alarm

| Function | Status | Note |
| --- | --- | --- |
| Set, part set and unset per area and for all areas | ✅ | |
| Area names and modes | ✅ | |
| Zones: status, inhibit, isolate, restore | ✅ | |
| System alerts: inhibit, isolate, clear; silence bells | ✅ | |
| Wireless detectors: last heard, signal, battery | ✅ | From the wireless log; found automatically (`SENSOR_ID="0"`) |
| Wireless detector ↔ zone | ✅ | Linked by an administrator in the Wireless tab; FlexC has no command for it |
| Zone configuration: name, type, area, attributes | 🔒 | |
| Area settings (timers, options per area) | ❌ | `READ_AREAS_CFG` answers `12` to every request form tried; the format is unknown. Only the web page shows them |
| Wireless detector type | ❌ | Only the web page shows it; not needed, the zone's type is known |
| Alerts *User Duress*, *User RF FOB Panic*, *Wireless Two Way Devices Require Relearning* | ❌ | No status bit over FlexC; only the web page shows them |
| Virtual keypad | ❌ | The panel answers `17` (not available) to every form tried, in every mode. Not found anywhere on the web page either |
| Hold-up settings | ➖ | Hold-up keywords and phone numbers: personal data, no value for Home Assistant |

## Doors and outputs

| Function | Status | Note |
| --- | --- | --- |
| Doors: Normal, Unlocked, Momentary, Blocked | ✅ | |
| Door contact, exit button, entry granted/denied, who unlocked, last passage | ✅ | |
| Mapping Gates: status and control | ✅ | |
| Unknown cards | ✅ | |
| Door controller lock relay | ⚠️ | No status over FlexC; worked out from the *entry granted* event and the door's granted time |

## Users and codes

| Function | Status | Note |
| --- | --- | --- |
| Users: list, add, edit, delete | ✅ | Name, profiles, validity dates, card, card options, language |
| Change a PIN with the current PIN | ✅ | The panel checks the current PIN first; a wrong one changes nothing |
| PIN change without the current PIN | ✅ | Per user number; the panel checks the PIN once, Home Assistant keeps a key, never the PIN |
| Duplicate PIN or card number | ✅ | Refused by the panel and shown as on its web page |
| User status | ✅ | |
| User profiles: add, edit, delete | ✅ | |
| Checking a PIN | ⚠️ | Only for a user within its validity dates; outside them the panel refuses every PIN |
| Fobs, PACE, TWW tags, SMS | ⚪ | No such hardware here |
| Change a web password | ❌ | No FlexC command |

## Calendars

| Function | Status | Note |
| --- | --- | --- |
| Calendars: read, edit, week types, add, delete | ✅ | Also as Home Assistant calendar entities |
| Exception days | ✅ | |

## Communication

| Function | Status | Note |
| --- | --- | --- |
| FlexC status and test call | ✅ | |
| Modem, ARC log, camera, verification zones | ⚪ | Not present here |
