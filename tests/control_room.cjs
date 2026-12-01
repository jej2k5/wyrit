const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");

const code = fs.readFileSync(process.argv[2], "utf8");
const slice = (start, end) => code.slice(code.indexOf(start), code.indexOf(end));

class Element {
  constructor(tag) { this.tagName = tag.toUpperCase(); }
  children = [];
  dataset = {};
  listeners = {};
  defaultChecked = false;
  defaultValue = "";
  append(...children) { this.children.push(...children); }
  replaceChildren(...children) { this.children = children; }
  querySelectorAll() { return this.controls ?? []; }
  setAttribute(name, value) { this[name] = value; }
  addEventListener(name, listener) { this.listeners[name] = listener; }
  dispatchEvent(event) { this.listeners[event.type]?.(); }
  focus() { document.activeElement = this; }
}

const panels = new Map();
const document = {
  documentElement: {dataset: {}},
  createElement: tag => new Element(tag),
  getElementById(id) {
    if (!panels.has(id)) panels.set(id, new Element("div"));
    return panels.get(id);
  },
};
const window = {
  scrollX: 2, scrollY: 180,
  scrollTo(x, y) { this.scrollX = x; this.scrollY = y; },
};
const localStorage = {
  getItem() { throw new Error("Read blocked"); },
  setItem() { throw new Error("Write blocked"); },
};
const context = vm.createContext({document, window, localStorage, URLSearchParams, Event, timeLabel: String});
vm.runInContext(
  slice("function node(", "function message(") +
  'let state = {servers: [], app_servers: []};' +
  slice("const healthStates =", "async function changeCredential(") +
  slice("function runsUrl(", "let overviewSnapshot") +
  slice("function setupTheme(", "document.querySelector('[data-target=\"worklets\"]')"), context);

const theme = new Element("select");
context.setupTheme(theme);
assert.equal(document.documentElement.dataset.theme, "system");
theme.value = "dark";
theme.dispatchEvent({type: "change"});
assert.equal(document.documentElement.dataset.theme, "dark");

const data = {headlines: {runs: 0, writes_denied: 0}, attention: [], servers: [], last_runs: [], activity: []};
const pill = (data, lost) => context.overallState(data, lost).slice(1).join(" ");
assert.equal(pill(undefined), "Checking… muted");
assert.equal(pill(data), "All clear ok");
data.attention.push({kind: "worklet", name: "review-me"});
assert.equal(pill(data), "1 thing needs you warn");
data.attention.push({kind: "credential", name: "service", store: null, state: "Never tested"});
assert.equal(pill(data), "2 things need you warn");
data.servers.push({name: "peer", health: "down", tools: 0});
assert.equal(pill(data), "1 server down error");
data.servers.push({name: "app-server", source: "Codex", health: "down", tools: 0});
assert.equal(pill(data), "2 servers down error");
assert.equal(pill(data, true), "Lost contact with Wyrit error");

data.servers.push(
  {name: "write", health: "connected", tools: 1, writable: ["edit"], write_tools: 1},
  {name: "read", health: "connected", tools: 2, writable: []},
  {name: "disabled", health: "disabled", tools: 1, writable: ["edit"]},
);
context.renderStatus(data);
assert.deepEqual(panels.get("status-facts").children.slice(0, 3)
  .map(fact => fact.children.map(child => child.textContent).join("")),
["2 servers connected", "1 of 2 can write", "2 waiting for you"]);
assert.equal(panels.get("status-facts").children.at(-1).textContent, "No runs yet");
context.renderOverview(data);
const entries = panels.get("needs-you").children[0].children;
assert.deepEqual(entries.map(row => row.children[1].textContent), ["Review worklet", "Test credential"]);
assert.equal(entries[0].children[1].href, "/worklets#worklet-review-me");
assert.match(entries[1].children[1].href, /^\/credentials#credential-/);
assert.equal(entries[1].children[0].textContent, "The service credential has never been tested.");
const serverCards = panels.get("overview-servers").children;
assert.equal(serverCards[1].children[1].children[1].children[0].textContent, "Writes allowed");
assert.equal(serverCards.at(-1).children[0].textContent, "From your apps · 1 server");
context.renderActivity(data);
for (const [id, value] of [
  ["overview-runs", "No recent calls."],
  ["needs-you", "Nothing needs your attention."],
  ["overview-servers", "No servers configured."],
]) {
  context.renderOverview({...data, attention: [], servers: []});
  const empty = panels.get(id).children[0];
  assert.equal(empty.textContent, value);
  assert.equal(empty.role, "status");
}

vm.runInContext('state.app_servers = [{health: "connected"}, {health: "down"}, {health: "not_running"}]', context);
context.renderHealth();
const labels = () => panels.get("health").children.map(item => item.children[1]?.textContent ?? item.textContent);
assert.deepEqual(labels(), ["Connected 1", "Down 1", "Not running 1"]);
vm.runInContext('state.app_servers = [{health: "not_used"}]', context);
context.renderHealth();
assert.deepEqual(labels(), ["Not used yet 1", "Nothing is down"]);
const stopped = context.health("not_running", undefined, 100);
assert.equal(stopped["aria-label"], "Not running (last seen 100)");
assert.equal(stopped.children[0]["aria-hidden"], "true");

const makeControls = () => [
  Object.assign(new Element("details"), {dataset: {key: "details"}}),
  Object.assign(new Element("input"), {dataset: {key: "check"}, type: "checkbox"}),
  Object.assign(new Element("input"), {dataset: {key: "text"}, type: "text"}),
];
const root = new Element("div");
root.controls = makeControls();
root.controls[0].open = true;
root.controls[1].checked = true;
root.controls[2].value = "in progress";
root.controls[2].focus();
let checkboxChanges = 0;
context.keepOperatorPlace(root, () => {
  root.controls = makeControls();
  root.controls[1].addEventListener("change", () => checkboxChanges++);
  window.scrollTo(0, 0);
});
assert.equal(root.controls[0].open, true);
assert.equal(root.controls[1].checked, true);
assert.equal(checkboxChanges, 1);
assert.equal(root.controls[2].value, "in progress");
assert.equal(document.activeElement, root.controls[2]);
assert.deepEqual([window.scrollX, window.scrollY], [2, 180]);
