# Changelog

All notable changes to this repository are documented here. The format is
based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

This repository starts from
[minimicro34/ha-spc-flexc](https://github.com/minimicro34/ha-spc-flexc)
v1.1.5-beta.17. For the history before that, see the
[upstream changelog](https://github.com/minimicro34/ha-spc-flexc/blob/main/CHANGELOG.md).

## [Unreleased]

### Fixed
- An alarm after the entry time ran out did not show: the area stayed armed
  in Home Assistant. The panel sends it as 3512 "Entry timeout" (its log:
  "Larm: TIMEOUT FÖR INPASSERINGSTID Sektion 29 …, Område 2"), and on an
  SPC4300 that was the only alarm event sent, with no 1000/1001. 3512 now puts
  the area in triggered, with the section in `alarm_zones`, until it is unset.

## [2.0.4] - 2026-12-27

### Changed
- Wireless detector repair issues and the Wireless tab (card 1.2.18) state
  only what the panel reports: no guesses or advice ("the cover is probably
  not closed", "check the battery", "something may be in the way"). Each
  issue lists the detectors as section · radio ID · signal · last heard.

## [2.0.3] - 2026-12-23

### Added
- Wireless tab in the SPC panel (card 1.2.16): every wireless detector with
  its zone, whether it is open or closed (shown at once, from the zone), when
  it was last heard, signal, battery and status, the wireless
  zones without a detector, RF jamming, and a "To fix" list. Administrators
  link a detector to its zone there; FlexC names a detector only by its
  radio ID and no command says which zone it is on or what kind it is.
- Detector discovery: at start and reload (also after installer mode) one
  `GET_WIRELESS_LOG SENSOR_ID="0"` returns every heard detector, so detectors
  no longer have to be entered by hand. Falls back to one read per detector
  if the panel refuses it.
- Actions `get_wireless` (the tab's data) and `set_wireless_zone` (admin;
  link or unlink a radio ID, reloads the integration).
- Repair issues for wireless detectors: not heard (the panel reports the zone
  missing/offline, or a linked detector was never heard), silent for more than
  2.5 times the interval it usually reports at (from its own log; 3 hours until
  that is known), tamper, battery fault, weak signal (0-2 in three reports in a
  row), and detectors not linked to a zone. They are
  cleared when the problem is gone, and never stop polling.

### Fixed
- A section tamper whose restore (`1300`) was missed during an outage is
  cleared once a section read shows the panel's alarm state back at 0
  (4 while the tamper alarm is held, until the panel or a keypad restores
  it); a read overtaken by an event for the section never clears it.
- The unknown cards list is read as soon as the panel reports an unknown
  card (event 3014), not up to five minutes later.
- `assign_unknown_card` names the card by its time to the second,
  `last_presented_seconds` (now required), copied from the attribute of the
  same name in the Unknown cards sensor; that card is given
  wherever it is in the list. A card no longer listed (presented again,
  gone) is refused and the new list shown, so a card presented meanwhile
  is never given instead.
- A zone, area or door renamed on the panel's web page within ten minutes
  of a change from Home Assistant is read in. The panel's change time is
  read right before and after our own change, so only that change is
  taken as ours; a change found during start-up reads everything again
  once start-up is done.
- Alarm, zone, door and other live entities show as unavailable once the
  panel has been disconnected for more than a minute, instead of showing
  old values as current.
- A lost reply to setting or unsetting is checked against the panel and
  reported as what it did (never sent again); a lost reply to a momentary
  door unlock is reported as unknown, not as done.
- After a reconnect, an alarm reset at the panel during the outage is no
  longer shown as still triggered; a reconnect read that fails is not
  repeated at once in a loop.
- Arm, disarm and door commands go first between the steps of the panel
  update, discovery and reconnect reads.
- Set and unset events are no longer dropped in the repeated hour when
  daylight saving time ends, or after the panel clock was set back.
- Events the panel sends twice are handled once, and one event that cannot
  be handled no longer ends the FlexC session.
- An area or system alert reply older than a live event no longer
  overwrites it.
- Door configurations that could not be read at start-up are tried again
  every 10 minutes.
- Command logins with characters outside ASCII work for setting and
  unsetting too; a host name or an IPv4 address in IPv6 form is accepted as
  the panel's address.
- PINs are checked only when the panel permits the check command itself
  (a `65` answer is otherwise no proof); `assign_unknown_card` refuses when
  the unknown card list moved since it was shown.
- Calendar periods keep their real length across daylight saving changes
  (an end in the hour skipped when the clocks go forward no longer comes
  before the start), and an end before the start is the next day.
- The optional configuration reads (panel settings, users, user profiles,
  calendars) never stop for good after one bad reply, never retry at once,
  and wait 15 minutes, doubled for every failure in a row (at most a day).
  After a failed refresh the last values stay, marked `stale` with
  `last_read`, instead of looking empty. All parts are read in the first
  update after start-up, then at most one per update. A panel without change
  times is re-read every 15 minutes, not every update.
- A failed re-read after our own change (user, PIN, profile, calendar) no
  longer turns the change into an error.
- A PIN change is refused (`pin_length_unknown`) when the panel's PIN length
  could not be read yet, instead of being sent unchecked.
- Wireless: one unreadable reply no longer switches the wireless logs off
  until a reload; a detector that keeps failing is skipped for an hour so the
  others are read; "silent" and "missing" are judged only on a log read after
  the detector should have reported, and a failed first round no longer calls
  every detector missing.
- Calendar, user profile and user list attributes are kept out of the
  recorder.
- Calendar and exception-day changes start from the calendars as the panel
  has them at that moment, never from the copy in Home Assistant (an old
  copy could undo a change made on the panel). A new exception day takes a
  free number on the panel; when none is left this is said in words.
- Mistyped calendar times (for example `06:00-2300`, an end before the
  start, or a 24:00 start) are refused instead of being saved as a period
  without an end.
- Changing only one validity date of a user keeps the other date as the
  panel has it now.
- A user, PIN or zone change that was saved but could not be checked
  afterwards is no longer reported as failed (a retry of a new user would be
  refused).
- Changing a zone's type reloads the integration, so the zone shows its new
  kind.
- The user and profile forms in the SPC panel always show the current
  profiles, areas and calendar, so saving a form never removes ones that
  could not be listed (card 1.2.17).
- An engineer login is kept while it is not known whether the panel is in
  engineer mode (for example after a lost reply), so Home Assistant can
  always take the panel out of it again.
- Removing the integration deletes the PIN keys, activity and history it
  kept, and an engineer login held in memory.
- Unknown card numbers are kept out of the recorder.
- The SPC panel sends PINs, card numbers and the engineer password without a
  service call, so they are no longer kept in Home Assistant's database (it
  records every service call with its data). The README says the same about
  actions in automations.
- Configuration changes are saved whole or not at all: a lost reply no
  longer leaves a half-done change (for example a calendar with its times
  cleared). Commands that never went out and edits whose reply was lost are
  sent again in a new session; a lost reply to the last step is saved and
  reported as "may have been made"; after a failure Home Assistant reads the
  changed part again.
- Setting, unsetting and door commands waiting for a configuration change go
  right after it is saved, before the reads that follow it.
- `edit_user` takes `add_profiles`/`remove_profiles` and `edit_user_profile`
  takes `add_areas`/`remove_areas`, which change the lists the panel has at
  that moment; the SPC panel uses them.

## [2.0.2] - 2026-12-13

### Fixed

- Wireless detectors: the wireless log is now read per detector, by its radio
  ID. Before, only the panel's first detector was ever read, so the sensors of
  all other detectors stayed empty. Each detector's sensor now shows when it
  was last heard, its signal, battery and status, with the status also as
  text (`ok`, `tamper`, `alarm`). The log is read at most every five minutes
  (one command per detector); detectors report about every half hour.
- `get_log` `wireless`: `id` is a detector's radio ID; without it, the lines
  of every known detector.

## [2.0.1] - 2026-12-12

### Changed

- Keeping the panel clock in sync now runs last in the panel update, after the alarm state, and only on an offset read in that update; a failure (also a timeout) is only logged and never fails the update.
- The time sent with `CMD_SET_CLOCK` is taken when the command goes out, so a wait for the connection can't make it late.
- A panel that answers `SET_CLOCK` with `17`, `65` or `103` is no longer asked every hour; a successful `set_clock` action resumes it. The action also starts the hourly interval.
- The Clock offset sensor is no longer set to 0 after an automatic setting; it shows the panel's real offset at the next update.
- The clock option is now called **Keep the panel clock in sync with Home Assistant**, with the option key `keep_clock_in_sync` (was `keep_clock_right`), as in the upstream pull request. A saved setting under the old key is not carried over; the option is on again until turned off.

## [2.0.0] - 2026-12-11

First stable release. Everything the reference panel offers through FlexC
is in place; what is deliberately left out, and why, is in
`docs/CAPABILITIES.md` and `docs/STATUS.md`.

### Added

- Ethernet traffic counters: four diagnostic sensors, disabled by default,
  for packets and bytes sent and received (`GET_ETHERNET_STATUS`). Read with
  the panel update every 5 minutes and only while one of them is enabled;
  `total_increasing`, so a panel restart counts as a reset.
- The card's technical System view shows the Ethernet counters, formatted
  in the user's language (for example 2.41 GB, 1 234 567 packets), with a
  hint on how to enable them (card 1.2.14, from upstream v1.1.11-beta.9/10).

### Documentation

- `docs/CAPABILITIES.md`: every function, whether it works on the reference
  panel, and why not. `docs/STATUS.md` *Left to do* now lists what was
  decided to leave as it is.

### Security

- The users sensor's `users` and `pin_managed_numbers` attributes (names,
  validity dates, card numbers) are no longer recorded in Home Assistant's
  history; they are only in the current state.

## [2.0.0-beta.13] - 2026-12-07

### Changed

- PIN keys are only stored when the panel has accepted the PIN. Allowing
  PIN change without the current PIN (`enable_pin_management`) and
  `set_pin` with a current PIN fail with a clear message when the panel
  refuses the PIN ("Wrong PIN"), when the user is outside its validity
  dates, or when the panel does not answer; nothing is changed then.
- The key states *unconfirmed*, *pending* and *confirmed* are gone, and so
  is confirming a key by a later keypad or door login: a key is either
  stored (checked) or not. Keys stored unchecked by earlier versions are
  dropped on upgrade; allow PIN change without the current PIN again for
  those users. `pin_managed_numbers` on the users sensor is now a list.
- `set_pin` without a current PIN and without a stored key fails with a
  translated message instead of a generic error.
- PIN management is now called *Allow PIN change without the current PIN*
  and *Require the current PIN for PIN change* in the services and the
  sidebar, which shows the option as a checkbox under Change PIN.

## [2.0.0-beta.12] - 2026-12-07

### Changed

- A configuration change is now checked to be saved. Before `SAVE_CONFIG`
  the integration reads the panel's last save times (`READ_CONFIG_HEADERS`).
  If the save fails or its reply is lost, it checks them again and, unless
  the save went through, sends `SAVE_CONFIG` once more at once; a second
  failure fails the action with a warning that the panel may drop the
  change. Checked on the reference panel: the checksum check can restart
  the panel 6 s after an unsaved edit, a later save is too late, and a save
  with nothing to save changes nothing.

### Security

- Everything that changes the panel's configuration or shows personal data
  is now for Home Assistant administrators only: users, PINs, PIN
  management, cards, user status, unknown cards, user profiles, calendars,
  exception days and the panel clock, and the engineer mode switch, which
  could be switched by any user. Engineer, zone and log actions already
  were. Operating the alarm, zones, doors and outputs stays open to every
  user. Automations without a user may still use everything.

### Added

- **The panel checks PINs.** FlexC logs in once as the user with the PIN:
  the panel refuses a wrong one. Enabling PIN management refuses a wrong
  PIN and confirms the key at once; `set_pin` refuses a wrong current PIN
  before sending; after `set_pin` and `add_user` the new PIN must log in,
  otherwise the action fails ("the stored key is wrong"). Only for users
  within their validity dates; others work as before.

### Fixed

- `set_pin` with a wrong current PIN no longer stores a PIN nobody knows:
  for a user with PIN management the current PIN must match the stored key,
  otherwise nothing is sent. Without PIN management it cannot be checked,
  and a warning is logged.
- A new PIN (`set_pin`, `add_user`) must have the panel's PIN length. FlexC
  accepts 4-8 digits whatever the setting; on the reference panel (4 digits)
  a 5-digit PIN starting with another user's PIN was accepted.
- The panel's `RESULT 59` now fails the action with "Invalid PIN code", as on
  the web page. The panel gives 59 both when another user already has the
  PIN and when the key is wrong.
- The panel's refusal of a card number that another user already has
  (`RESULT 60`) fails the action with "Duplicate card number", as on the
  web page.
- Error messages name the meaning of result codes 50, 51, 56, 59 and 62.
- `edit_zone` waits for the reload after a new zone name or area before it
  returns. While the integration reloads (2-5 s) no action can be called, so
  a script that renamed a zone and then left engineer mode failed and left
  the panel in full engineer mode. The engineer login was kept.

## [2.0.0-beta.11] - 2026-12-05

The same door fix as offered upstream in minimicro34/ha-spc-flexc#35 after
review.

### Fixed

- Door events no longer overwrite what the panel reported. Events 3010/3011
  (door opened/closed) wrote `dps_input`, and events 3007-3009 wrote the door
  mode, so the attributes showed a value the panel never sent, and the next
  poll could leave the door sensor showing it when the panel's reply had not
  changed. The mode now comes from the 1 s polling only.
- The door contact is no longer assumed to be normally closed: until the
  contact type is read from the door configuration, the door sensor follows
  events 3010/3011 only. That position is dropped after a reconnect.
- Polling and reconnect publish a change when the shown door position
  changes, not only when the panel's reply does.

## [2.0.0-beta.10] - 2026-11-28

The same changes to `spc_flexc.get_log` as offered upstream in
minimicro34/ha-spc-flexc#25 after review.

### Changed

- `spc_flexc.get_log` is for Home Assistant administrators only. Automations
  (no user) can still call it. The SPC page in the sidebar was already
  administrators only.
- The action no longer returns undecoded panel fields (`raw` in the system
  log, `data` in the ATP log). The integration still uses them inside, to tell
  activity log entries apart.
- One read from the action at a time per panel: a second call while one is
  running fails at once with *Another log is being read from this panel*.

### Added

- A clear error when the panel answers RESULT 65: the log command is not
  ticked in the ATS's Command Profile.
- README: what the action returns and what was checked (about 2,300 entries on
  our SPC4300, no card numbers in the texts), that `limit` does not reduce the
  panel's work, and the time zone assumption.

## [2.0.0-beta.9] - 2026-11-27

Brings in what upstream v1.1.10 adds beyond our own two contributions
(#20, #21, already here since 2.0.0-beta.7). Thanks to minimicro34.

### Added

- Italian translation, from upstream (contributed there for community
  review): the texts whose English original is the same here. The other
  texts show in English.

### Fixed

- `CMD_STATUS_PANEL`: a mask outside 32 bits, or an `*_ALLOWED` flag other
  than `0` or `1`, is treated as unknown instead of being read (upstream
  1.1.10).

### Not taken

- Upstream's *Panel status diagnostics* sensor and its card section: every
  system alert is already its own entity here, with the panel's own name,
  and the Ethernet link is its own binary sensor, so they would be shown twice.

## [2.0.0-beta.8] - 2026-11-26

### Removed

- The door **lock** entity (off by default). It repeated three of the four door
  buttons and mixed the door's mode with its position: Normal and Blocked both
  showed as locked, Entry granted as unlocked, and *open* meant Momentary.
  Existing lock entities are removed from the entity registry at setup. The
  door buttons (Normal, Unlocked, Momentary, Blocked), the door mode sensor and
  the door open sensor are unchanged.

### Changed

- README: door actions use the panel's names, and the door's mode and position
  are described as separate (Unlocked does not mean open).

## [2.0.0-beta.7] - 2026-11-26

### Fixed

- `CMD_STATUS_PANEL` is only turned off when the panel answers that it is not
  available or not permitted (`RESULT` 17, 65 or 103), and only until the next
  FlexC session. Before, any unreadable reply turned the system alerts off
  until Home Assistant restarted. `FlexMLReplyError` keeps the reply's code.
- Long replies: the acknowledgement count is reset with the reply buffer at
  command start, command cleanup and when the panel opens a new connection,
  and a DATA part received again is not counted or appended twice. Same fixes
  as offered upstream in minimicro34/ha-spc-flexc#20 and #21.

## [2.0.0-beta.6] - 2026-11-26

### Changed

- System alert names are the panel's own, in English and Swedish, as on its
  *Status → System Alerts* page (for example *Controller Mains Fault* /
  *Centralapparat, nätspänningsfel*, *Code Tamper* / *Kod försök*); the
  inhibit and isolate switches and the SPC FlexC System card follow (card
  1.2.13).

## [2.0.0-beta.5] - 2026-11-26

### Changed

- Event names come from the panel's own complete event table: all 608 FlexC
  events, in Swedish when Home Assistant runs in Swedish and otherwise in
  English (`flexc/event_table.py`). This replaces 67 hand-written English
  descriptions, so several names change to the panel's wording (for example
  *Door Forced Open*, *Zone input open*, *Two Way Wireless Panic Alarm*).
  The panel's own event text (`EV_DESC`) is still shown first when an event
  carries it.

### Added

- [docs/EVENT_TABLE.md](docs/EVENT_TABLE.md): every event ID with its English
  and Swedish name, address type, SIA and Contact ID code, read from an
  SPC4300 with firmware 3.14.1.

## [2.0.0-beta.4] - 2026-11-26

### Changed

- Zone device class: the zone type decides only when it says what the
  detector is (fire, glass break, water, ...). Otherwise a word in the zone
  name (English, Swedish, French, also cut at 16 characters) decides, so a door
  contact or window of type *Alarm* is no longer shown as motion. Without a
  word, Alarm zones stay motion and Entry/Exit zones opening. Idea from
  henrikekblad/spc-flexc-home-assistant.
- Zone type 29 is CO (carbon monoxide, device class CO), not CO2; types 12
  (*Unused*) and 17 (*Seismic*, device class vibration) added. The
  `spc_zone_type` attribute says `co` instead of `co2`.

### Added

- [docs/panel-setup.md](docs/panel-setup.md): step-by-step panel setup with
  screenshots, adapted from Henrik Ekblad's guide (MIT licensed).

## [2.0.0-beta.3] - 2026-11-26

### Changed

- One entity per panel fault. When the panel answers `CMD_STATUS_PANEL`, the
  system alert sensors (`binary_sensor.spc_system_alert_mains_fault`,
  `_battery_fault`, `_cabinet_tamper`) are the only ones for mains, battery
  and cabinet tamper; they have the current state from start-up. The
  event-only *Mains fault*, *Battery fault* and *Panel tamper* sensors, which
  stayed *Unknown* until an event arrived, are removed from the entity
  registry. Panels without `CMD_STATUS_PANEL` keep them.
- A mains, battery or panel tamper event (5000/5001, 5006/5007, 5206/5207)
  reads `CMD_STATUS_PANEL` again at once instead of waiting for the next
  minute.
- The not-ready reason when arming reads the same faults from the system
  alerts.

**Upgrading from minimicro34/ha-spc-flexc:** `binary_sensor.*_mains_fault`,
`*_battery_fault` and `*_panel_tamper` disappear on panels that answer
`CMD_STATUS_PANEL`; use the system alert sensors instead.

## [2.0.0-beta.2] - 2026-11-26

Brings in every code change from upstream
[minimicro34/ha-spc-flexc](https://github.com/minimicro34/ha-spc-flexc)
v1.1.5 to v1.1.9, with their tests. Thanks to minimicro34, and to @psyclan for
the key-derived IV investigation.

### Fixed

- Panels that use a key-derived AES IV (seen on SPC4300 firmware 3.12.0) now
  connect: the IV is chosen after SHA-1 validation of an incoming frame and
  reused for the session; the historical IV stays the default (upstream 1.1.6).
- Home Assistant 2026.12 `DeviceInfo` deprecation: the parent device is set as
  a dataclass attribute where supported, with the dictionary form kept for
  older versions (upstream 1.1.9).
- PIR slow-read warnings are not raised during the first 30 seconds of zone
  polling; the readings are still kept in the diagnostic history, now with the
  log level used (upstream 1.1.7 and 1.1.8).

### Changed

- SPC FlexC Card 1.2.12: the PIR diagnostics list shows the log level of each
  slow read.

## [2.0.0-beta.1] - 2026-11-26

### Fixed

- `set_calendar` no longer clears the calendar's times: `EDIT_CALENDAR`
  empties all three week types on the panel, so the times are sent back with
  `EDIT_CALENDAR_WEEK` before the configuration is saved.

- Configuration changes over FlexC (`edit_user`, `add_user`,
  `delete_user`, the profile services, `set_calendar`,
  `set_calendar_week`) are saved with `CMD_SAVE_CONFIG` right after the
  change. Before, the panel restarted within about a minute with
  "configuration checksum invalid" and dropped the change. Checked on the
  panel with a user rename.

- Commands with characters outside ASCII (for example a Swedish calendar
  name) failed before being sent; they are now sent as XML character
  references, as the panel sends them.
- Long FlexC replies (over `0x2800` bytes, for example access, system and
  event logs) arrive complete. Each DATA part is acknowledged with the number
  of bytes received so far. Before, the panel resent the second part until the
  session timed out: the reply was cut off and the commands after it (zone,
  door, X-BUS, Mapping Gate reads) timed out.
- Event `3010` is described as **Door opened**, as the panel reports it, not
  as "Door open too long".
- Doors are named after their zone, because `DOOR_STATUS` has no door name.
- `DOOR_STATUS` fields sent by SPC4300 firmware 3.16 are read:
  `AREA_SIDE_2`, `AREA_SIDE_2_NAME`, `UNLOCK_ALLOWED`, `MOMENTARY_ALLOWED`.
  Door buttons follow these flags.
- Doors found at discovery get their full status at once, not only after the
  first poll.

### Changed

- Wireless: a "Wireless receiver" device with one sensor per wireless
  sensor heard (last heard, signal, battery), the wireless log in
  `get_log`, and the wireless zones on the receiver (chosen in the options).
- The integration follows the panel: when the panel's configuration changes
  (names, zones, doors, areas, X-BUS), it reloads and reads everything
  again. Zones show which board and input they are on.
- Devices follow the installation: X-BUS keypads, I/O expanders and door
  controllers are devices under the panel, doors are devices under their
  door controller, and zones sit on the board their input is on. Areas,
  users, calendars and logs are logical and live on the panel; the former
  area devices are removed. A door's controller can be chosen in the
  options. Entity IDs are unchanged.

- Door words follow the panel: the door mode sensor state `locked` is now
  `blocked` (Blockerad), and the door buttons are Momentary open, Unlock,
  Normal and Block. The access log names types 8 (`forced_open`) and 10
  (`door_blocked`). The lock entity and the four door actions were checked on
  the panel.

- Entity names use translation keys, and the English translation is complete.
- The door mode sensor is an enum with the states Door Normal, Door Locked and
  Door Unlocked.
- Repository metadata, links and code owner point to this repository. The
  upstream signed-release workflow is not included.

### Added

- Activity log: commands HA sends, the panel's answers, panel events and new
  lines of the panel's system and access logs in one timeline. Fired as
  `spc_flexc_activity` (shown in the logbook), kept for 30 days and returned
  by `spc_flexc.get_activity`. Names are shown; PINs and card numbers never.
- `spc_flexc.add_calendar` (name, week types and week type 1 times) and
  `spc_flexc.delete_calendar`, checked on the panel.
- Calendar exception days: read (`exceptions` on the calendar entities, and
  their times replace the week times in the calendar events) and
  `spc_flexc.add_calendar_exception`, `edit_calendar_exception`,
  `delete_calendar_exception`; checked on the panel.
- **Capabilities** diagnostic sensor: every function with its status
  (works, untested, not built, no hardware, refused by the panel, needs an
  engineer login) and what the panel says about the command login.
- Setup explains every field and what the logins are used for.
- **SPC FlexC Activity** card (`custom:spc-flexc-activity-card`): the
  activity log as a live, coloured timeline with filters per source.
- `get_unknown_cards` checked on the panel: `UNKNOWN_CARD` records with
  `DOOR_ID`, `CARD_FORMAT`, `SITE_CODE`, `CARD_NO` (masked),
  `LAST_PRESENTED` and `PRESENTED_COUNT`.

- **Users** sensor (`GET_USER_CONFIG`, read when the user list changes),
  without codes, card numbers or web passwords.
- `spc_flexc.edit_user` (`EDIT_USER`, read-modify-write of name, profiles and
  validity dates; secrets stay unchanged and are never stored).
- `spc_flexc.set_pin`: changes a user's PIN (the panel stores it as the PIN
  XOR a key per user number). Saved with `SAVE_CONFIG` and read back.
  Checked on the panel with a test user.
- Per-user PIN management: `spc_flexc.enable_pin_management` stores a
  user's key with the owner's consent (the current PIN), so `set_pin` needs
  no current PIN and `add_user` can set a PIN; `disable_pin_management`
  forgets it. The Users sensor shows `pin_managed`. Keys are kept in Home
  Assistant's private storage only.
- `spc_flexc.add_user` takes a PIN and `spc_flexc.delete_user` saves the
  configuration; both checked on the panel with a test user.
- **User profiles** sensor (`GET_USER_PROFILE_CONFIG USER_PROFILE_ID="0"`,
  read when users or configuration change) with name, areas, calendar, door
  settings and rights masks of each profile. Checked on the panel.
- `spc_flexc.get_user_status` (`GET_USER_STATUS`): failed PIN attempts, last
  PIN change, number of PIN changes and user alerts. Checked on the panel.
- `spc_flexc.edit_user_profile` (read-modify-write of name, areas, calendar
  and doors), `spc_flexc.add_user_profile` and
  `spc_flexc.delete_user_profile`, checked on the panel with a test profile.
- **Panel settings** diagnostic sensor from `READ_INTRUDER_CFG`, with all of
  the panel's system options and timers (read when the configuration
  changes).
- `spc_flexc.set_calendar` (`EDIT_CALENDAR`: name and week types). Checked on
  the panel.
- `get_log` reads the FlexC ATP log and ATP network log (`atp`,
  `atp_network`; `ATS_ID` + `ATP_SEQ_ID`, verified).
- **Untested, disabled by default:** Silence bells button
  (`CMD_SILENCE_ALL_BELLS`), Inhibit/Isolate switches per system alert
  (`CMD_ALERT_CONTROL`, verified by reading the panel status back) and an ATP
  test call button (`CMD_REQUEST_FLEXC_MANUAL_TEST`).
- Panel calendars as Home Assistant calendar entities (`GET_CALENDAR_CONFIG`,
  read at start-up and after configuration changes).
- `spc_flexc.set_calendar_week` (`EDIT_CALENDAR_WEEK`). Checked on the panel.
- `CMD_STATUS_PANEL` is read with every panel update: one **System alert**
  binary sensor per panel system alert (17, bits mapped on an SPC4300) and an
  **Ethernet** connectivity sensor. If the panel or command profile does not
  allow the command, it is skipped.
- `get_log` also reads the FlexC ATS network log (`ats_network`).
- **Lock** entity per door (lock = Door Normal, unlock = Door Unlocked,
  open = momentary), unlocked while Entry granted is on, open from the door
  contact.
- Optional engineer login in the configuration and reconfiguration dialogs.
  When it is set, an **Engineer mode control** switch enters and exits full
  engineer mode (`CMD_ENTER_FULL_ENGINEER_MODE` / `CMD_EXIT_FULL_ENGINEER_MODE`,
  sent once). An empty login is not stored.
- Diagnostic sensors: **Clock offset** (panel clock minus Home Assistant
  time), **Configuration changed**, **Users changed** and **Active alerts**
  (with the alert list as an attribute).
- Services `spc_flexc.set_clock` (`CMD_SET_CLOCK`, set the panel clock to Home
  Assistant's local time) and `spc_flexc.clear_alerts`
  (`CMD_CLEAR_ALL_ALERTS`). Each command is sent once and its reply checked.
  Not yet re-verified on a panel with this integration.
- `spc_flexc.get_log` service: reads the access (per door), system, zone (per
  zone) or FlexC ATS event log and returns the entries newest first. Card
  numbers are never returned.
- Mapping Gate on/off events (7013/7014) update the Mapping Gate at once.
- Descriptions for events seen on the panel: area set/unset (3501–3504),
  keypad login/logout (4003/4004), network and EDP receiver faults
  (6000/6001, 6008/6009), date changed (7002), engineer mode (7003/7004) and
  Mapping Gate on/off (7013/7014).
- Every panel event is fired as `spc_flexc_event` on the Home Assistant event
  bus, with the panel's text, SIA code, area, zone, door and user, and is
  described in the logbook.
- **Entry granted** binary sensor per door, on for the door's `GRANTED_TIME`
  after event 3000. FlexC does not report the lock relay itself.
- **Door contact** open/closed binary sensor from `DPS_INPUT`.
- `GET_DOOR_CONFIG` is read once per door after discovery, for `GRANTED_TIME`.
- Door events update the door at once: 3007/3008/3009 set the mode,
  3010/3011 set the door position.
- Swedish translation, using the panel's Swedish terms.
- `docs/FLEXC_PROTOCOL.md`: FLEXML envelope, result codes, status, control and
  configuration commands, events and their fields, and the mapping to Home
  Assistant entities, each marked *Checked on panel*, *Re-verify* or *Code
  only*.

### Validation

- Checked against a Vanderbilt SPC4300 with firmware 3.14.1; what is verified
  per function and per FlexC command is in [docs/STATUS.md](docs/STATUS.md)
  and [docs/FLEXC_PROTOCOL.md](docs/FLEXC_PROTOCOL.md).
- 624 automated tests pass; Ruff lint and format checks pass.
