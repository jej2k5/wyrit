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
  append(...children) {
    for (const child of children) child.parent = this;
    this.children.push(...children);
  }
  replaceChildren(...children) { this.children = []; this.append(...children); }
  get lastElementChild() { return this.children.at(-1); }
  prepend(...children) { this.children.unshift(...children); }
  get firstElementChild() { return this.children[0]; }
  showModal() { this.open = true; }
  close() { this.open = false; this.onclose?.(); }
  remove() { this.parent.children = this.parent.children.filter(child => child !== this); }
  querySelectorAll() { return this.controls ?? []; }
  setAttribute(name, value) { this[name] = value; }
  addEventListener(name, listener) { this.listeners[name] = listener; }
  dispatchEvent(event) { return this.listeners[event.type]?.(event); }
  focus() { document.activeElement = this; }
}

const panels = new Map();
const document = {
  documentElement: {dataset: {}},
  createElement: tag => new Element(tag),
  createElementNS: (_, tag) => new Element(tag),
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
  slice("const labels =", "async function changeCredential(") +
  slice("function runsUrl(", "let overviewSnapshot") +
  slice("function setupTheme(", "document.querySelector('[data-target=\"worklets\"]')"), context);

for (const [value, text] of Object.entries({
  SUCCESS: "Succeeded", SUCCEEDED: "Succeeded", FAILED: "Failed", DENIED: "Blocked",
  UNKNOWN: "Outcome unknown", TIMED_OUT: "Timed out", CANCELLED: "Cancelled",
  runnable: "Approved", pending: "Pending", unapproved: "Unapproved", stale: "Stale",
  rejected: "Rejected", retired: "Retired", connected: "Connected", connecting: "Connecting",
  down: "Down", disabled: "Disabled", not_used: "Not used yet", not_running: "Not running",
  http: "Web address", stdio: "Local program",
})) assert.equal(context.labelFor(value), text);
const theme = new Element("div");
context.setupTheme(theme);
assert.equal(document.documentElement.dataset.theme, "system");
assert.deepEqual(theme.children.map(item => item["aria-label"]),
  ["Use system theme", "Use light theme", "Use dark theme"]);
assert(theme.children.every(item => item.tagName === "BUTTON"));
theme.children[0].dispatchEvent({type: "keydown", key: "ArrowLeft", preventDefault() {}});
assert.equal(document.activeElement, theme.children[2]);
assert.deepEqual(theme.children.map(item => item["aria-checked"]), ["false", "false", "true"]);
assert.equal(document.documentElement.dataset.theme, "dark");

const data = {headlines: {runs: 0, writes_denied: 0}, attention: [], servers: [], last_runs: [], activity: []};
const pill = (data, lost) => context.overallState(data, lost).slice(1).join(" ");
assert.equal(pill(undefined), "Checking… muted");
assert.equal(pill(data), "All clear ok");
data.attention.push({kind: "worklet", name: "review-me"});
assert.equal(pill(data), "1 thing needs you warn");
context.renderStatus(data);
assert.equal(document.getElementById("status-facts").children.length, 4);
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
  {name: "disabled", health: "disabled", tools: 0, deny_writes: false},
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
assert.equal(serverCards[3].children[1].children[1].textContent, "Writes allowed (from settings) · not connected");
assert.equal(serverCards[3].children[1].className, "write-state muted");
assert.equal(serverCards.at(-1).children[0].textContent, "From your apps · 1 server");
context.renderActivity(data);
for (const [id, value] of [
  ["overview-runs", "No recent calls. Open Runs to check older calls."],
  ["needs-you", "Nothing needs your attention. Check Live activity for recent calls."],
  ["overview-servers", "No servers configured. Open Servers to add a server."],
]) {
  context.renderOverview({...data, attention: [], servers: []});
  const empty = panels.get(id).children[0];
  assert.equal(empty.textContent, value);
  assert.equal(empty.role, undefined);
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

async function deliberateWrites() {
  let now = 100;
  let timer;
  const writes = [];
  Object.assign(context, {
    Date: {now: () => now},
    setTimeout(run, delay) { assert.equal(delay, 10000); timer = run; },
    clearTimeout() { timer = undefined; },
    Option: class extends Element {
      constructor(text, value) {
        super("option");
        Object.assign(this, {textContent: text, value});
      }
    },
    message() {},
    request: async (path, payload) => {
      assert.equal(path, "/api/config");
      writes.push(JSON.parse(JSON.stringify(payload)));
      return {revision: "saved-" + writes.length};
    },
    refresh: async () => {},
    refreshOverview: async () => {},
    change: async () => { throw new Error("Removal must wait for confirmation"); },
  });
  vm.runInContext("let busy = false;", context);
  const content = document.getElementById("content");
  const trigger = Object.assign(new Element("button"), {dataset: {key: "server:peer:change"}});
  content.controls = [trigger];
  const server = {
    name: "peer", settings: {expose: "all", capabilities: {update: {deny_writes: true}}},
    tools: [
      {name: "lookup", classification: "read", exposed: true},
      {name: "update", classification: "write", exposed: true},
      {name: "delete", classification: "write", exposed: true},
    ],
  };
  const writeDialog = document.getElementById("write-dialog");
  const descendants = element => [element, ...element.children.flatMap(descendants)];
  const control = (root, name) => descendants(root).find(item => item.tagName === "BUTTON" && item.textContent === name);
  const click = (root, name) => control(root, name).dispatchEvent({type: "click"});
  const choose = (name, value) => {
    const field = descendants(writeDialog).find(item => item.tagName === "FIELDSET" && item.firstElementChild.textContent === name);
    for (const label of field.children.slice(1)) {
      const input = label.firstElementChild;
      input.checked = input.value === value;
      if (input.checked) input.dispatchEvent({type: "change"});
    }
  };

  context.openWriteDialog(server, "original", trigger);
  assert.equal(document.activeElement, control(writeDialog, "Cancel"));
  const lookup = descendants(writeDialog).find(item => item.tagName === "LI" && item.firstElementChild.textContent === "lookup");
  assert.deepEqual(descendants(lookup).slice(1).map(item => item.textContent), ["lookup", "Read-only tool"]);
  choose("Writes for update", "allow");
  choose("Writes for delete", "allow");
  await click(writeDialog, "Save write settings");
  assert.equal(writes.length, 0);
  assert.equal(document.activeElement, control(writeDialog, "Cancel"));
  const copy = descendants(writeDialog).map(item => item.textContent).filter(Boolean);
  assert(copy.includes("Allow writes on peer?"));
  assert(copy.includes("update") && copy.includes("delete"));
  assert(copy.includes("This applies to the agents’ next request."));
  assert.equal(control(writeDialog, "Allow writes on 2 tools").className, "warn-action");

  const refreshed = Object.assign(new Element("button"), {dataset: {...trigger.dataset}});
  content.controls = [refreshed];
  await click(writeDialog, "Allow writes on 2 tools");
  assert.equal(document.activeElement, refreshed);
  assert.deepEqual(writes[0], {action: "write_policies", name: "peer", revision: "original",
    changes: [{tool: "update", deny_writes: false}, {tool: "delete", deny_writes: false}]});
  const status = document.getElementById("write-status");
  now += 9999;
  await click(status, "Undo");
  assert.deepEqual(writes[1], {action: "write_policies", name: "peer", revision: "saved-1",
    changes: [{tool: "update", deny_writes: true}, {tool: "delete", deny_writes: null}]});

  server.settings.capabilities.update.deny_writes = false;
  context.openWriteDialog(server, "saved-2", refreshed);
  choose("Writes for update", "deny");
  await click(writeDialog, "Save write settings");
  assert.equal(writeDialog.open, false);
  assert.deepEqual(writes[2].changes, [{tool: "update", deny_writes: true}]);
  await click(status, "Undo");
  assert.equal(writes.length, 3);
  await click(writeDialog, "Cancel");
  assert.equal(writes.length, 3);
  await click(status, "Undo");
  await click(writeDialog, "Allow writes on 1 tool");
  assert.deepEqual(writes[3].changes, [{tool: "update", deny_writes: false}]);
  assert.equal(control(status, "Undo"), undefined);

  context.openWriteDialog(server, "saved-3", refreshed);
  choose("Writes for update", "allow");
  await click(writeDialog, "Cancel");
  assert.equal(writes.length, 4);
  assert.equal(document.activeElement, refreshed);

  context.openWriteDialog(server, "saved-3", refreshed);
  choose("Writes for delete", "allow");
  let prevented = false;
  writeDialog.oncancel({preventDefault() { prevented = true; }});
  assert.equal(prevented, false);
  writeDialog.close();
  assert.equal(writes.length, 4);
  assert.equal(document.activeElement, refreshed);

  context.openWriteDialog({...server, tools: []}, "saved-4", refreshed);
  choose("Server default", "allow");
  await click(writeDialog, "Save write settings");
  assert.equal(writes.length, 4);
  assert.equal(control(writeDialog, "Allow writes on every tool peer has, including tools it adds later").className, "warn-action");
  await click(writeDialog, "Cancel");

  const card = context.configuredServerCard({...server, health: "down", credentials: [],
    settings: {...server.settings, deny_writes: false}});
  const more = descendants(card).find(item => item.className === "server-more");
  assert.deepEqual(more.children.map(item => item.tagName), ["SUMMARY", "BUTTON", "HR", "BUTTON"]);
  assert.equal(more.children.at(-1).textContent, "Remove");
  assert.equal(more.children.at(-1).className, "destructive");

  const removal = document.getElementById("remove-dialog");
  context.removeServer(server, refreshed);
  assert.equal(document.activeElement, control(removal, "Cancel"));
  assert.equal(control(removal, "Remove peer").className, "destructive");
  assert(descendants(removal).some(item => item.tagName === "LI" && item.textContent === "lookup"));
  await click(removal, "Cancel");
  assert.equal(removal.open, false);
  assert.equal(document.activeElement, refreshed);
  vm.runInContext(slice("async function changeCredential(", "function addHeader("), context);
  context.table = (_headers, rows) => {
    const result = new Element("div");
    for (const row of rows) result.append(row.at(-1));
    return result;
  };
  let writable = true;
  context.request = async (path, payload) => {
    assert.equal(path, "/api/credentials");
    assert.equal(payload, undefined);
    return {revision: "credential-revision",
      stores: [{alias: "local", writable, available: true}],
      credentials: [{store: "local", name: "harbor-reference", updated: null,
        present: null, uses: [{server: "harbor-tickets", header: "Authorization"}]}]};
  };
  window.location = {hash: ""};
  await context.renderCredentials();
  const list = document.getElementById("credential-list");
  const removeCredential = control(list, "Remove");
  assert.equal(removeCredential.parent.tagName, "DETAILS");
  content.controls = [removeCredential];
  await click(list, "Remove");
  assert.equal(document.activeElement, control(removal, "Cancel"));
  assert.equal(control(removal, "Remove harbor-reference").className, "destructive");
  assert(descendants(removal).some(item => item.textContent?.includes("harbor-tickets uses this credential for its Authorization header.")));
  await click(removal, "Cancel");
  assert.equal(document.activeElement, removeCredential);
  writable = false;
  await context.renderCredentials();
  assert.equal(control(document.getElementById("credential-stores"), "Add"), undefined);
  assert.equal(control(list, "Rotate"), undefined);
  assert.equal(control(list, "Remove"), undefined);
  assert.equal(control(list, "Test")["aria-label"], "Test harbor-reference");
  assert(!/\bconfirm\s*\(/.test(code));
}
deliberateWrites().catch(error => { process.exitCode = 1; console.error(error); });
