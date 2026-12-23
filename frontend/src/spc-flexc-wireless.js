// The wireless detectors (Trådlöst): every detector the panel has heard,
// the zone the owner linked it to, when it was last heard, signal, battery
// and what is wrong. FlexC names a detector only by its radio ID, so an
// administrator links each one to its zone here (set_wireless_zone). The
// problems come from the integration (get_wireless), the same ones that are
// raised as repair issues.

const SPC_WIRELESS_TEXT = {
  sv: {
    title: "Trådlösa givare",
    sub: "Öppen och stängd visas direkt. Senast hörd, signal och batteri läses var 5:e minut och gäller givarens senaste rapport. Nya givare söks när integrationen startar och laddas om, t.ex. efter installatörsläge.",
    count: "{n} givare", ok: "{n} OK", unlinked_count: "{n} ej kopplad",
    jam_on: "Radiostörning", jam_off: "Ingen radiostörning",
    todo: "Att åtgärda", todo_note: "Samma varningar finns under Inställningar → Reparationer.",
    headline: {
      missing: "{name} – givaren hörs inte", silent: "{name} – givaren är tyst",
      tamper: "{name} – sabotage", battery: "{name} – batterifel", weak: "{name} – svag signal", unlinked: "Ny givare hittad: {name}",
    },
    detail: {
      missing: "Centralen hör inte givaren. Kontrollera batteriet eller lär in givaren på nytt.",
      silent: "Inte hörd sedan {time}. Kontrollera batteriet.",
      silent_interval: "Inte hörd sedan {time}, men brukar höra av sig minst var {minutes}:e minut. Kontrollera batteriet.",
      tamper: "Givaren rapporterar sabotage. Locket sitter troligen inte i.",
      battery: "Givaren rapporterar batterifel.",
      weak: "Givaren hörs knappt, flera rapporter i rad. Något kan stå i vägen, eller så är batteriet svagt.",
      unlinked: "Välj vilken sektion den sitter på i listan nedan.",
    },
    pill: { missing: "{n} hörs inte", silent: "{n} tyst", tamper: "{n} sabotage", battery: "{n} batterifel", weak: "{n} svag signal" },
    list: "Givare", zone: "Sektion", last: "Senast hörd", signal: "Signal", battery: "Batteri", status: "Status",
    choose: "Välj sektion …", no_zone: "Ingen sektion (ta bort kopplingen)",
    wireless_zones: "Trådlösa sektioner", other_zones: "Övriga sektioner",
    radio: "Radio-ID {id}", no_radio: "Ingen givare hörd", never: "aldrig", edit: "Ändra sektion",
    state: { missing: "Hörs inte", silent: "Tyst", tamper: "Sabotage", battery: "Batterifel", weak: "Svag signal", ok: "OK", alarm: "Aktiv", none: "–" },
    input: { closed: "Stängd", open: "Öppen" }, fire: { closed: "OK", open: "Aktiv" },
    battery_ok: "OK", battery_bad: "Fel",
    admin_note: "✎ och sektionsvalet syns bara för administratörer. Sektionsnamnet hämtas från centralen; byter du namn där byts det här också.",
    saving: "Sparat. Integrationen laddas om, listan uppdateras om en stund.",
    empty: "Centralen har inga trådlösa givare.", loading: "Läser …", not_read: "Givarnas loggar är inte lästa ännu.",
  },
  en: {
    title: "Wireless detectors",
    sub: "Open and closed are shown at once. Last heard, signal and battery are read every 5 minutes and are from the detector's latest report. New detectors are looked for when the integration starts and reloads, e.g. after installer mode.",
    count: "{n} detectors", ok: "{n} OK", unlinked_count: "{n} not linked",
    jam_on: "RF jamming", jam_off: "No RF jamming",
    todo: "To fix", todo_note: "The same warnings are in Settings → Repairs.",
    headline: {
      missing: "{name} – detector not heard", silent: "{name} – detector silent",
      tamper: "{name} – tamper", battery: "{name} – battery fault", weak: "{name} – weak signal", unlinked: "New detector found: {name}",
    },
    detail: {
      missing: "The panel does not hear the detector. Check the battery, or enrol the detector again.",
      silent: "Not heard since {time}. Check the battery.",
      silent_interval: "Not heard since {time}, but usually reports at least every {minutes} minutes. Check the battery.",
      tamper: "The detector reports tamper. The cover is probably not closed.",
      battery: "The detector reports a battery fault.",
      weak: "The detector is barely heard, several reports in a row. Something may be in the way, or the battery is low.",
      unlinked: "Choose the zone it is on in the list below.",
    },
    pill: { missing: "{n} not heard", silent: "{n} silent", tamper: "{n} tamper", battery: "{n} battery", weak: "{n} weak signal" },
    list: "Detectors", zone: "Zone", last: "Last heard", signal: "Signal", battery: "Battery", status: "Status",
    choose: "Choose zone …", no_zone: "No zone (unlink)",
    wireless_zones: "Wireless zones", other_zones: "Other zones",
    radio: "Radio ID {id}", no_radio: "No detector heard", never: "never", edit: "Change zone",
    state: { missing: "Not heard", silent: "Silent", tamper: "Tamper", battery: "Battery", weak: "Weak signal", ok: "OK", alarm: "Active", none: "–" },
    input: { closed: "Closed", open: "Open" }, fire: { closed: "OK", open: "Active" },
    battery_ok: "OK", battery_bad: "Fault",
    admin_note: "✎ and the zone choice are shown to administrators only. Zone names come from the panel.",
    saving: "Saved. The integration reloads; the list updates in a moment.",
    empty: "The panel has no wireless detectors.", loading: "Reading …", not_read: "The detector logs have not been read yet.",
  },
};
const SPC_WIRELESS_PROBLEMS = ["missing", "silent", "tamper", "battery", "weak", "unlinked"];
const SPC_WIRELESS_COLOURS = {
  missing: "var(--error-color, #db4437)", silent: "var(--warning-color, #ffa600)",
  tamper: "var(--warning-color, #ffa600)", battery: "var(--warning-color, #ffa600)",
  weak: "var(--warning-color, #ffa600)", unlinked: "var(--info-color, #039be5)", ok: "var(--success-color, #43a047)",
};

// Whether the panel has wireless detectors or zones (shows the tab).
function spcHasWireless(hass) {
  const states = hass?.states || {};
  return Object.keys(states).some((id) => {
    const attributes = states[id].attributes || {};
    return (id.startsWith("sensor.") && attributes.radio_id !== undefined)
      || (id.startsWith("binary_sensor.") && attributes.input_known_from === "assumed wireless");
  });
}

class SpcFlexCWirelessCard extends SpcFlexCBaseCard {
  static get texts() {
    return SPC_WIRELESS_TEXT;
  }

  style_extra() {
    return `
      .sub { color: var(--secondary-text-color); font-size: 0.85em; margin-bottom: 10px; }
      .pills { display: flex; flex-wrap: wrap; gap: 6px; margin-bottom: 8px; }
      .pill { border: 1px solid var(--divider-color); border-radius: 14px; padding: 2px 10px; font-size: 0.9em; }
      .alert { display: flex; gap: 10px; padding: 8px 12px; margin: 6px 0; border-radius: 8px;
        border-left: 4px solid; background: var(--secondary-background-color); }
      .alert b { display: block; font-weight: 500; }
      .alert small { color: var(--secondary-text-color); }
      h3 { font-size: 1.05em; font-weight: 500; margin: 14px 0 4px; }
      .dot { display: inline-block; width: 10px; height: 10px; border-radius: 50%; margin-right: 6px; }
      .zone-name { font-weight: 500; }
      .rid { color: var(--secondary-text-color); font-size: 0.85em; }
      .bars { display: inline-flex; gap: 2px; align-items: flex-end; height: 14px; margin-right: 4px; vertical-align: middle; }
      .bars i { width: 4px; background: var(--divider-color); border-radius: 1px; }
      .bars i.f { background: var(--success-color, #43a047); }
      button.pen { border: none; background: none; padding: 0 4px; color: var(--secondary-text-color); }
      td.old { opacity: 0.4; }
      tr.new td { background: var(--secondary-background-color); }
    `;
  }

  set hass(hass) {
    super.hass = hass;
    // Read again when a detector or the receiver changes, at most every 10 s.
    const key = this.watched().map((id) => hass.states[id]?.last_updated || "").join("|");
    if (key !== this._loadedKey && Date.now() - (this._loadedAt || 0) > 10000) {
      this._loadedKey = key;
      this._load();
    }
  }

  get hass() {
    return this._hass;
  }

  watched() {
    const states = this._hass?.states || {};
    const zones = new Set((this._data?.detectors || []).map((d) => d.zone_entity));
    return Object.keys(states).filter((id) => {
      const attributes = states[id].attributes || {};
      return zones.has(id) || attributes.radio_id !== undefined || attributes.input_known_from === "assumed wireless";
    });
  }

  async _load() {
    if (this._loading || !this._hass) return;
    this._loading = true;
    this._loadedAt = Date.now();
    try {
      const data = this._config?.config_entry_id ? { config_entry_id: this._config.config_entry_id } : {};
      const result = await this._hass.callWS({
        type: "call_service", domain: "spc_flexc", service: "get_wireless",
        service_data: data, return_response: true,
      });
      this._data = result?.response || null;
      this._loadError = "";
    } catch (err) {
      this._loadError = String(err?.message || err);
    } finally {
      this._loading = false;
      this._render();
    }
  }

  _name(item) {
    if (item.zone_name) return `${item.zone_id} ${item.zone_name}`;
    if (item.zone_id) return String(item.zone_id);
    return String(item.radio_id);
  }

  _time(value) {
    if (!value) return this._t("never");
    const time = new Date(value);
    if (Number.isNaN(time.getTime())) return String(value);
    const locale = this._lang === "sv" ? "sv-SE" : "en-GB";
    const clock = time.toLocaleTimeString(locale, { hour: "2-digit", minute: "2-digit" });
    if (time.toDateString() === new Date().toDateString()) return clock;
    return `${time.toLocaleDateString(locale, { day: "numeric", month: "short" })} ${clock}`;
  }

  _bars(signal) {
    if (signal === null || signal === undefined) return this._t("state").none;
    const filled = signal >= 8 ? 4 : signal >= 6 ? 3 : signal >= 4 ? 2 : signal >= 1 ? 1 : 0;
    const bars = spcEl("span", { className: "bars" });
    [4, 7, 10, 14].forEach((height, index) => {
      bars.append(spcEl("i", { className: index < filled ? "f" : "", style: `height:${height}px` }));
    });
    return spcEl("span", {}, [bars, String(signal)]);
  }

  // Not heard any more: its latest report says nothing about now.
  _gone(item) {
    return Boolean(item.problems?.some((p) => p === "missing" || p === "silent"));
  }

  // Open or closed, from the zone's own status sensor (updated at once).
  _input(item) {
    const input = this._hass?.states?.[item.zone_entity]?.attributes?.input;
    return this._gone(item) ? "" : this._t(item.zone_fire ? "fire" : "input")[input] || "";
  }

  // The worst problem decides the colour and the status text.
  _look(item) {
    const problem = SPC_WIRELESS_PROBLEMS.find((p) => p !== "unlinked" && item.problems?.includes(p));
    if (problem) return { colour: SPC_WIRELESS_COLOURS[problem], text: this._t("state")[problem] };
    if (item.radio_id === undefined) return { colour: "var(--disabled-text-color, #888)", text: this._t("state").none };
    const text = this._input(item) || this._t("state")[item.status_text] || this._t("state").none;
    return { colour: item.problems?.includes("unlinked") ? SPC_WIRELESS_COLOURS.unlinked : SPC_WIRELESS_COLOURS.ok, text };
  }

  body(card) {
    const data = this._data;
    if (this._loadError) card.append(spcEl("div", { className: "error" }, [this._loadError]));
    if (!data) {
      card.append(spcEl("div", { className: "note" }, [this._t("loading")]));
      return;
    }
    const detectors = data.detectors || [];
    const without = data.zones_without_detector || [];
    card.append(spcEl("div", { className: "sub" }, [this._t("sub")]));
    if (!detectors.length && !without.length) {
      card.append(spcEl("div", { className: "note" }, [this._t("empty")]));
      return;
    }
    if (!data.logs_read) card.append(spcEl("div", { className: "note" }, [this._t("not_read")]));
    card.append(this._pills(data, detectors, without));
    const alerts = this._alerts(data, [...detectors, ...without]);
    if (alerts) card.append(alerts);
    card.append(spcEl("h3", {}, [this._t("list")]), this._table(data, detectors, without));
    if (this._hass?.user?.is_admin) card.append(spcEl("div", { className: "note" }, [this._t("admin_note")]));
  }

  _pills(data, detectors, without) {
    const pills = spcEl("div", { className: "pills" });
    const pill = (text, colour) => pills.append(spcEl("span", { className: "pill", style: colour ? `color:${colour}` : "" }, [text]));
    pill(this._t("count", { n: detectors.length }));
    const healthy = detectors.filter((d) => !d.problems.some((p) => p !== "unlinked")).length;
    pill(this._t("ok", { n: healthy }), SPC_WIRELESS_COLOURS.ok);
    for (const problem of ["missing", "silent", "tamper", "battery", "weak"]) {
      const n = [...detectors, ...without].filter((d) => d.problems.includes(problem)).length;
      if (n) pill(this._t("pill")[problem].replace("{n}", n), SPC_WIRELESS_COLOURS[problem]);
    }
    const unlinked = detectors.filter((d) => d.problems.includes("unlinked")).length;
    if (unlinked) pill(this._t("unlinked_count", { n: unlinked }), SPC_WIRELESS_COLOURS.unlinked);
    if (data.rf_jamming !== null && data.rf_jamming !== undefined) {
      pill(this._t(data.rf_jamming ? "jam_on" : "jam_off"), data.rf_jamming ? SPC_WIRELESS_COLOURS.missing : SPC_WIRELESS_COLOURS.ok);
    }
    return pills;
  }

  _alerts(data, items) {
    const list = [];
    for (const problem of SPC_WIRELESS_PROBLEMS) {
      for (const item of items) {
        if (!item.problems?.includes(problem)) continue;
        const detail = problem === "silent" && item.report_interval ? "silent_interval" : problem;
        const minutes = String(Math.round((item.report_interval || 0) / 60));
        list.push(spcEl("div", { className: "alert", style: `border-color:${SPC_WIRELESS_COLOURS[problem]}` }, [
          spcEl("div", {}, [
            spcEl("b", {}, [this._t("headline")[problem].replace("{name}", this._name(item))]),
            spcEl("small", {}, [this._t("detail")[detail].replace("{time}", this._time(item.last_seen)).replace("{minutes}", minutes)]),
          ]),
        ]));
      }
    }
    if (!list.length) return null;
    return spcEl("div", {}, [
      spcEl("h3", {}, [this._t("todo")]),
      spcEl("div", { className: "note" }, [this._t("todo_note")]),
      ...list,
    ]);
  }

  _zoneSelect(data, detector) {
    const select = spcEl("select", { disabled: this._busy });
    select.append(spcEl("option", { value: "" }, [detector.zone_id ? this._t("no_zone") : this._t("choose")]));
    const wireless = new Set((data.zones || []).map((z) => z.zone_id));
    const groups = [
      [this._t("wireless_zones"), (data.zones || [])],
      [this._t("other_zones"), (data.all_zones || []).filter((z) => !wireless.has(z.zone_id))],
    ];
    for (const [label, zones] of groups) {
      if (!zones.length) continue;
      const group = spcEl("optgroup", { label });
      for (const zone of zones) {
        const option = spcEl("option", { value: String(zone.zone_id) }, [`${zone.zone_id} ${zone.zone_name || ""}`]);
        option.selected = zone.zone_id === detector.zone_id;
        group.append(option);
      }
      select.append(group);
    }
    select.addEventListener("change", async () => {
      const service = { radio_id: String(detector.radio_id) };
      if (select.value) service.zone_id = Number(select.value);
      if (this._config?.config_entry_id) service.config_entry_id = this._config.config_entry_id;
      this._editing = null;
      if (await this._call("set_wireless_zone", service)) {
        this._message = this._t("saving");
        this._render();
        // The integration reloads: read again once it is back.
        for (const delay of [8000, 20000]) {
          setTimeout(() => { this._loadedAt = 0; this._load(); }, delay);
        }
      }
    });
    return select;
  }

  _table(data, detectors, without) {
    const admin = Boolean(this._hass?.user?.is_admin);
    const table = spcEl("table", {}, [spcEl("tr", {}, [
      spcEl("th", {}, [this._t("zone")]), spcEl("th", {}, [this._t("last")]), spcEl("th", {}, [this._t("signal")]),
      spcEl("th", {}, [this._t("battery")]), spcEl("th", {}, [this._t("status")]),
    ])]);
    for (const detector of detectors) {
      const state = this._look(detector);
      const unlinked = !detector.zone_id;
      const zone = spcEl("td", {}, [spcEl("span", { className: "dot", style: `background:${state.colour}` })]);
      if (admin && (unlinked || this._editing === detector.radio_id)) {
        zone.append(this._zoneSelect(data, detector));
      } else {
        zone.append(spcEl("span", { className: "zone-name" }, [unlinked ? this._t("choose") : this._name(detector)]));
        if (admin) {
          zone.append(spcEl("button", { className: "pen", title: this._t("edit"), onclick: () => {
            this._editing = detector.radio_id;
            this._render();
          } }, ["✎"]));
        }
      }
      zone.append(spcEl("div", { className: "rid" }, [this._t("radio", { id: detector.radio_id })]));
      const battery = detector.battery === null || detector.battery === undefined ? this._t("state").none
        : detector.battery === 0 ? this._t("battery_ok") : this._t("battery_bad");
      const last = spcEl("td", {}, [this._time(detector.last_seen)]);
      if (this._gone(detector)) last.style.color = state.colour;
      const old = this._gone(detector) ? "old" : "";
      const input = this._input(detector);
      table.append(spcEl("tr", { className: unlinked ? "new" : "" }, [
        zone, last, spcEl("td", { className: old }, [this._bars(detector.signal)]), spcEl("td", { className: old }, [battery]),
        spcEl("td", { style: `color:${state.colour}` }, [state.text, input && input !== state.text
          ? spcEl("div", { className: "rid" }, [input]) : ""]),
      ]));
    }
    for (const zone of without) {
      const missing = zone.problems.includes("missing");
      const colour = missing ? SPC_WIRELESS_COLOURS.missing : "var(--disabled-text-color, #888)";
      table.append(spcEl("tr", {}, [
        spcEl("td", {}, [
          spcEl("span", { className: "dot", style: `background:${colour}` }),
          spcEl("span", { className: "zone-name" }, [this._name(zone)]),
          spcEl("div", { className: "rid" }, [this._t("no_radio")]),
        ]),
        spcEl("td", { style: missing ? `color:${colour}` : "" }, [this._t("never")]),
        spcEl("td", {}, [this._t("state").none]), spcEl("td", {}, [this._t("state").none]),
        spcEl("td", { style: `color:${colour}` }, [missing ? this._t("state").missing : this._t("state").none]),
      ]));
    }
    return table;
  }
}

spcDefineCard(
  "spc-flexc-wireless-card",
  SpcFlexCWirelessCard,
  "SPC FlexC Wireless",
  "The panel's wireless detectors: zone, last heard, signal, battery and problems; administrators link detectors to zones."
);
