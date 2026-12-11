import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { Script, runInNewContext } from "node:vm";
import test from "node:test";

const read = (path) => readFileSync(new URL(path, import.meta.url), "utf8");
const packageInfo = JSON.parse(read("../frontend/package.json"));
const frontend = read("../custom_components/spc_flexc/www/ha-spc-flexc-card.js");
const source = read("../frontend/src/ha-spc-flexc-card.js");
const registration = read("../custom_components/spc_flexc/frontend.py");

test("bundled Lovelace card is valid JavaScript", () => {
  assert.doesNotThrow(() => new Script(frontend));
});

test("bundled card version matches frontend package", () => {
  assert.match(frontend, new RegExp('^const CARD_VERSION = "' + packageInfo.version.replaceAll(".", "\\.") + '";'));
});

test("bundled card exposes its custom element", () => {
  assert.match(frontend, /customElements\.define\(/);
  assert.match(frontend, /spc-flexc-card/);
});

test("bundled card preserves panel-specific registry scoping", () => {
  assert.match(source, /_scopedStates\(includeIntegration = false\)/);
  assert.match(source, /_scopeEntityIds\(/);
});

test("bundled card includes existing communication and X-BUS diagnostics", () => {
  assert.match(frontend, /_renderFlexcCommunication/);
  assert.match(frontend, /_getXBusDevices/);
});

test("bundled resource is registered from the integration", () => {
  assert.match(registration, /\/spc_flexc\/ha-spc-flexc-card\.js/);
  assert.match(registration, /www" \/ "ha-spc-flexc-card\.js"/);
});

test("bundled card does not depend on standalone HACS resource", () => {
  assert.match(registration, /_LEGACY_PATHS/);
  assert.match(registration, /Migrated standalone SPC FlexC Card Lovelace resource/);
});

function cardClass() {
  const registered = new Map();
  class MockElement {
    constructor() { this.innerHTML = ""; this.style = { minHeight: "" }; }
    getBoundingClientRect() { return { height: 0 }; }
    querySelector() { return null; }
    querySelectorAll() { return []; }
    addEventListener() {}
    removeEventListener() {}
  }
  const document = {
    createElement(tag) {
      if (tag === "template") {
        return {
          set innerHTML(html) {
            this.content = { querySelector: () => ({
              innerHTML: html,
              querySelector: () => null,
              querySelectorAll: () => [],
            }) };
          },
        };
      }
      return new MockElement();
    },
  };
  const context = {
    HTMLElement: MockElement,
    customElements: {
      define(name, klass) { registered.set(name, klass); },
      get(name) { return registered.get(name); },
    },
    document,
    navigator: { language: "en" },
    window: { customCards: [], setTimeout(callback) { callback(); return 0; }, clearTimeout() {} },
    console,
    Intl,
    Date,
    Map,
    Set,
    Promise,
    setTimeout() { return 0; },
    clearTimeout() {},
  };
  runInNewContext(frontend, context);
  const Card = registered.get("spc-flexc-card");
  assert.ok(Card, "bundled card must register its custom element");
  return Card;
}

test("card selects a system alarm entity for its default config", () => {
  const Card = cardClass();
  const config = Card.getStubConfig({ states: {
    "alarm_control_panel.garage": { attributes: {} },
    "alarm_control_panel.spc": { attributes: { areas: { 1: {} } } },
  } });
  assert.equal(config.entity, "alarm_control_panel.spc");
});

test("card rejects configuration without an alarm entity", () => {
  const Card = cardClass();
  const card = new Card();
  assert.throws(() => card.setConfig({}), /requires an alarm_control_panel entity/);
});

test("card escapes untrusted text before HTML rendering", () => {
  const Card = cardClass();
  const card = new Card();
  assert.equal(card._escapeHtml('<script a="x">&</script>'), "&lt;script a=&quot;x&quot;&gt;&amp;&lt;/script&gt;");
});

test("card treats missing alarm entity as an error rather than arming another panel", () => {
  const Card = cardClass();
  const card = new Card();
  card._config = { entity: "alarm_control_panel.missing" };
  card._hass = { states: {}, locale: { language: "en" } };
  card._t = (key) => key;
  card._render();
  assert.match(card.innerHTML, /card\.entity_not_found/);
});

test("card state labels distinguish triggered and disarmed", () => {
  const Card = cardClass();
  const card = new Card();
  card._t = (key) => key;
  assert.equal(card._stateLabel("triggered"), "state.alarm");
  assert.equal(card._stateLabel("disarmed"), "state.disarmed");
  assert.equal(card._stateClass("triggered"), "danger");
  assert.equal(card._stateClass("disarmed"), "ok");
});

test("card does not show empty technical diagnostic fields", () => {
  const Card = cardClass();
  const card = new Card();
  assert.equal(card._technicalLine("Battery", null), "");
  assert.equal(card._technicalLine("Battery", "  "), "");
  assert.match(card._technicalLine("Battery", "<5"), /&lt;5/);
});

test("system diagnostics never include faults from a different panel", () => {
  const Card = cardClass();
  const card = new Card();
  card._hass = { states: {
    "binary_sensor.panel_fault": { state: "on", attributes: { device_class: "problem", friendly_name: "Panel fault" } },
    "binary_sensor.other_fault": { state: "on", attributes: { device_class: "problem", friendly_name: "Other fault" } },
  }, locale: { language: "en" } };
  card._diagnosticScope = {
    entityIds: new Set(["binary_sensor.panel_fault"]),
    entryMap: new Map(),
  };
  const diagnostics = card._getSystemDiagnostics();
  assert.equal(diagnostics.scopeAvailable, true);
  assert.equal(diagnostics.faults.length, 1);
  assert.equal(diagnostics.faults[0].entityId, "binary_sensor.panel_fault");
});

test("missing registry scope is not interpreted as a healthy system", () => {
  const Card = cardClass();
  const card = new Card();
  card._hass = { states: {}, locale: { language: "en" } };
  const diagnostics = card._getSystemDiagnostics();
  assert.equal(diagnostics.scopeAvailable, false);
  assert.equal(diagnostics.connection, null);
  assert.equal(diagnostics.engineerMode, null);
  assert.equal(diagnostics.faults.length, 0);
});

test("technical diagnostic lines escape both labels and values", () => {
  const Card = cardClass();
  const card = new Card();
  const html = card._technicalLine("<Panel>", '"><img>');
  assert.match(html, /&lt;Panel&gt;/);
  assert.match(html, /&quot;&gt;&lt;img&gt;/);
  assert.doesNotMatch(html, /<img>/);
});

test("unknown alarm states never receive the armed or disarmed styling", () => {
  const Card = cardClass();
  const card = new Card();
  assert.equal(card._stateClass("unknown"), "muted");
  assert.equal(card._stateClass("unavailable"), "muted");
  assert.equal(card._stateClass("triggered"), "danger");
});

test("release metadata keeps bundled card and integration versions synchronized", () => {
  const manifest = JSON.parse(read("../custom_components/spc_flexc/manifest.json"));
  const lock = JSON.parse(read("../frontend/package-lock.json"));
  assert.match(manifest.version, /^[0-9]+[.][0-9]+[.][0-9]+(?:-beta[.][0-9]+)?$/);
  assert.equal(lock.version, packageInfo.version);
  assert.equal(lock.packages[""].version, packageInfo.version);
  assert.match(registration, /_CARD_VERSION = _bundled_card_version\(\)/);
  assert.match(registration, /_CARD_FILE\.open\(encoding="utf-8"\)/);
});

test("recent FlexC events render reception time and discovered area/zone names", () => {
  assert.match(frontend, /event\.received_at \? this\._formatEventDateTime\(event\.received_at\)/);
  assert.match(frontend, /_formatEventDateTime\(value\)/);
  assert.match(frontend, /timeStyle: "medium"/);
  assert.match(frontend, /class="technical-line event-history-row"/);
  assert.match(frontend, /\.event-history-row \{/);
  assert.match(frontend, /event\.area_name \? ` — \$\{event\.area_name\}`/);
  assert.match(frontend, /event\.zone_name \? ` — \$\{event\.zone_name\}`/);
  assert.match(frontend, /this\._escapeHtml\(String\(metadata\)\)/);
});

test("disabled event sensor has a localized activation hint", () => {
  const translations = read("../frontend/src/spc-flexc-i18n.js");
  assert.match(frontend, /eventSensor && eventSensor\.stateObj\.state !== "unavailable"/);
  assert.match(frontend, /this\._t\("system\.event_enable_hint"\)/);
  assert.match(translations, /"system\.event_enable_hint": "Pour afficher/);
  assert.match(translations, /"system\.event_enable_hint": "To display/);
});

test("Ethernet counters use panel-scoped registry IDs, preserve zero and distinguish missing and unavailable", () => {
  const card = new (cardClass())();
  card._t = (key, vars = {}) => key + (vars.count === undefined ? "" : ":" + vars.count);
  const local = ["sensor.renamed_tx", "sensor.local_rx", "sensor.local_data"];
  card._panelEntityIds = () => new Set(local);
  card._scopedStates = () => [
    { entityId: local[0], registryEntry: { unique_id: "panel_a_ethernet_tx_packets" }, stateObj: { state: "0", attributes: { unit_of_measurement: "packets" } } },
    { entityId: local[1], registryEntry: { unique_id: "panel_a_ethernet_rx_packets" }, stateObj: { state: "unavailable", attributes: {} } },
    { entityId: local[2], registryEntry: { unique_id: "panel_a_ethernet_rx_bytes" }, stateObj: { state: "12.5", attributes: { unit_of_measurement: "MB" } } },
    { entityId: "sensor.other_panel", registryEntry: { unique_id: "panel_b_ethernet_tx_bytes" }, stateObj: { state: "999999", attributes: { unit_of_measurement: "B" } } },
  ];
  const html = card._renderEthernetCounters();
  assert.match(html, /data-system-detail-key="ethernet-counters"/);
  assert.match(html, /network.available_count:2/);
  assert.match(html, /0 network\.unit\.packet\.other/);
  assert.match(html, /12\.5 network\.unit\.MB/);
  assert.match(html, /system.state_unknown/);
  assert.match(html, /system.entity_missing/);
  assert.match(html, /network.enable_hint/);
  assert.doesNotMatch(html, /999999/);
});

test("Ethernet counters show activation guidance when absent, not when scope is unknown", () => {
  const card = new (cardClass())();
  card._t = (key, vars = {}) => key + (vars.count === undefined ? "" : ":" + vars.count);
  card._scopedStates = () => [];
  card._panelEntityIds = () => new Set();
  assert.match(card._renderEthernetCounters(), /network.available_count:0/);
  assert.match(card._renderEthernetCounters(), /network.enable_hint/);
  card._panelEntityIds = () => null;
  assert.match(card._renderEthernetCounters(), /system.state_unknown/);
  assert.doesNotMatch(card._renderEthernetCounters(), /network.enable_hint/);
});


test("Ethernet packet counts are localized exactly in the three card languages", () => {
  const card = new (cardClass())();
  for (const [language, one, many] of [
    ["fr-FR", "paquet", "paquets"],
    ["en-US", "packet", "packets"],
    ["sv-SE", "paket", "paket"],
  ]) {
    card._hass = { locale: { language } };
    for (const count of ["0", "1", "85482561", "9007199254740993"]) {
      const expected = new Intl.NumberFormat(language).format(BigInt(count));
      assert.equal(card._formatEthernetCounter("tx_packets", {
        state: count, attributes: { unit_of_measurement: "packets" },
      }), expected + " " + (count === "1" ? one : many));
    }
  }
});

test("Ethernet data sizes respect actual SI and IEC units without double conversion", () => {
  const card = new (cardClass())();
  const format = (state, unit) => card._formatEthernetCounter("rx_bytes", {
    state, attributes: { unit_of_measurement: unit },
  });
  card._hass = { locale: { language: "fr-FR" } };
  assert.equal(format("924606397", "B"), "924,61 Mo");
  assert.equal(format("385624543", "B"), "385,62 Mo");
  assert.equal(format("1000000000", "B"), "1 Go");
  assert.equal(format("999", "B"), "999 o");
  assert.equal(format("1000", "B"), "1 ko");
  assert.equal(format("999999", "B"), "1 Mo");
  assert.equal(format("12.5", "MB"), "12,5 Mo");
  assert.equal(format("0.5", "GB"), "500 Mo");
  assert.equal(format("1024", "MiB"), "1 Gio");
  assert.equal(format("1.5", "GiB"), "1,5 Gio");
  assert.equal(format("0.5", "KiB"), "512 o");
  assert.equal(format("0", "MiB"), "0 o");
  for (const language of ["en-US", "sv-SE"]) {
    card._hass = { locale: { language } };
    const number = new Intl.NumberFormat(language, { maximumFractionDigits: 2 }).format(924.606397);
    assert.equal(format("924606397", "B"), number + " MB");
    assert.equal(format("1024", "MiB"), "1 GiB");
  }
  card._hass = { locale: { language: "pt-PT" } };
  assert.equal(format("1000000", "B"), "1 MB");
  card._hass = { locale: { language: "fr_FR" } };
  assert.equal(format("1500000", "B"), "1,5 Mo");
  card._hass = { locale: { language: "fr-!" } };
  assert.equal(format("1500000", "B"), "1,5 Mo");
});

test("Ethernet formatting preserves unknown units and rejects invalid numeric states", () => {
  const card = new (cardClass())();
  card._hass = { locale: { language: "en" } };
  const format = (key, state, unit) => card._formatEthernetCounter(key, {
    state, attributes: { unit_of_measurement: unit },
  });
  assert.equal(card._formatEthernetCounter("rx_bytes", undefined), null);
  for (const state of ["", "unknown", "unavailable", "NaN", "Infinity", "-1", "0x10", "1e999"]) {
    assert.equal(format("rx_bytes", state, "B"), null);
  }
  assert.equal(format("rx_packets", "1.5", "packets"), null);
  assert.equal(format("rx_bytes", "12", "custom"), "12 custom");
  assert.equal(format("rx_bytes", "12", ""), "12");
  assert.equal(format("rx_packets", "12", "custom"), "12 custom");
});
