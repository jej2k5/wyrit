"use strict";

const page = document.body.dataset.page;
const workletLabel = "worklet";
const titles = {overview: "Overview", servers: "Servers", credentials: "Credentials", mcpxy: "MCPxy pairing",
  capabilities: "Tools and writes", policy: "Tools and writes",
  monitor: "Runs", worklets: workletLabel[0].toUpperCase() + workletLabel.slice(1) + "s"};
const token = document.querySelector('meta[name="wyrit-token"]').content;
const editor = document.getElementById("editor");
const theme = document.getElementById("theme");
let state = {servers: [], limits: {}, overrides: {}};
let previous = null;
let edited = {};
let editorRevision;
let editorTrigger;
let busy = false;

function node(tag, text, className) {
  const element = document.createElement(tag);
  if (text !== undefined) element.textContent = text;
  if (className) element.className = className;
  return element;
}

function button(label, action, className) {
  const element = node("button", label, className);
  element.type = "button";
  element.addEventListener("click", action);
  return element;
}

function emptyState(text, className) {
  return node("p", text, className);
}

const operatorSelector = "a, button, summary, details, input, select, textarea, [tabindex]";

function operatorControls(root) {
  const occurrences = new Map();
  return Array.from(root.querySelectorAll(operatorSelector), element => {
    if (!element.dataset.key) {
      const group = element.closest("[data-row-key], [id]");
      const row = element.closest("tr");
      const label = element.id || element.name || element.getAttribute("aria-label") ||
        element.querySelector("summary")?.textContent || element.textContent;
      const identity = JSON.stringify([group?.dataset.rowKey || group?.id,
        row?.firstElementChild?.textContent, element.tagName, label]);
      const index = occurrences.get(identity) ?? 0;
      occurrences.set(identity, index + 1);
      element.dataset.key = identity + ":" + index;
    }
    return element;
  });
}

function keepOperatorPlace(root, render) {
  const before = operatorControls(root);
  const focused = before.find(element => element === document.activeElement);
  const saved = new Map(before.map(element => [element.dataset.key, element]));
  const x = window.scrollX;
  const y = window.scrollY;
  render();
  for (const element of operatorControls(root)) {
    const old = saved.get(element.dataset.key);
    if (!old || old === element || old.tagName !== element.tagName) continue;
    if (element.tagName === "DETAILS") element.open = old.open;
    if (element.type === "checkbox" && !element.dataset.resetOnRender) {
      element.checked = old.checked;
      if (old.checked !== element.defaultChecked) element.dispatchEvent(new Event("change"));
    } else if (["INPUT", "TEXTAREA"].includes(element.tagName) &&
               element.type !== "file" && element.type !== "checkbox" && old.value !== old.defaultValue) {
      element.value = old.value;
    }
    if (old === focused) {
      element.focus({preventScroll: true});
      if (old.selectionStart != null) {
        element.setSelectionRange(old.selectionStart, old.selectionEnd, old.selectionDirection);
      }
    }
  }
  if (window.scrollX !== x || window.scrollY !== y) window.scrollTo(x, y);
}

function replaceView(root, ...children) {
  keepOperatorPlace(root, () => root.replaceChildren(...children));
}

function table(headers, rows, empty) {
  if (!rows.length) return emptyState(empty, "prose muted");
  const table = node("table");
  table.setAttribute("role", "table");
  const header = table.createTHead();
  header.setAttribute("role", "rowgroup");
  const head = header.insertRow();
  head.setAttribute("role", "row");
  for (const label of headers) {
    const cell = node("th", label);
    cell.scope = "col";
    cell.setAttribute("role", "columnheader");
    head.append(cell);
  }
  const body = table.createTBody();
  body.setAttribute("role", "rowgroup");
  for (const row of rows) {
    const tr = body.insertRow();
    tr.setAttribute("role", "row");
    for (const [index, item] of row.entries()) {
      const cell = tr.insertCell();
      cell.dataset.label = headers[index];
      cell.setAttribute("role", "cell");
      if (item instanceof Node) cell.append(item);
      else if (typeof item === "number") cell.append(node("span", item, "mono"));
      else cell.textContent = item;
    }
  }
  return table;
}

function liveRegion() {
  const region = node("p", undefined, "visually-hidden");
  region.setAttribute("role", "status");
  return region;
}

function message(text, target = "message", announce = true) {
  const element = document.getElementById(target);
  element.textContent = text;
  element.hidden = !text;
  if (!text || !announce) return;
  const region = element.closest("dialog")?.querySelector("[role=status]") ?? document.getElementById("announcement");
  region.textContent = text;
}

async function request(path, payload) {
  const options = payload ? {
    method: "POST",
    headers: {"Content-Type": "application/json", "X-Wyrit-Token": token},
    body: JSON.stringify(payload),
  } : {};
  let response, result;
  try {
    response = await fetch(path, options);
    result = await response.json();
  } catch {
    throw new Error("Could not reach the console. Try again.");
  }
  if (!response.ok) throw new Error(result.error || "The console could not finish the request.");
  return result;
}

async function refresh() {
  if (page === "overview") return refreshOverview();
  if (page === "credentials") return renderCredentials();
  if (page === "mcpxy") return renderMCPxy();
  if (page === "worklets") return renderWorklets();
  if (page === "monitor") {
    await refreshMonitoring(true);
    await renderCaptureSettings();
    return;
  }
  state = await request("/api/state");
  renderHealth();
  if (page === "servers") renderServers();
  else {
    renderCatalog();
    renderPolicy();
  }
}

async function renderMCPxy() {
  const data = await request("/api/mcpxy");
  const pairing = data.pairing || {};
  const reload = document.getElementById("refresh-mcpxy");
  reload.disabled = !data.pairing;
  if (data.pairing) reload.removeAttribute("aria-describedby");
  else reload.setAttribute("aria-describedby", "refresh-mcpxy-reason");
  document.getElementById("refresh-mcpxy-reason").hidden = Boolean(data.pairing);
  const pairForm = document.getElementById("mcpxy-pair");
  const checkForm = document.getElementById("mcpxy-check");

  function field(label, input, value, hint) {
    const wrapper = node("label", label);
    if (value !== undefined) {
      input.value = value;
      if (input.tagName !== "SELECT") input.defaultValue = value;
    }
    wrapper.append(input);
    if (hint) {
      const description = node("small", hint, "muted");
      description.id = "hint-" + label.toLowerCase().replaceAll(" ", "-");
      input.setAttribute("aria-label", label);
      input.setAttribute("aria-describedby", description.id);
      wrapper.append(description);
    }
    return wrapper;
  }

  async function submit(event, payload, progress) {
    event.preventDefault();
    if (busy) return;
    busy = true;
    const form = event.currentTarget;
    const submitButton = form.querySelector("[type=submit]");
    submitButton.disabled = true;
    message(progress, "message", false);
    try {
      await request("/api/mcpxy", {revision: data.revision, ...payload()});
      await renderMCPxy();
      message(form.id === "mcpxy-pair" ? "Pairing saved." : "", "message");
    } catch (error) {
      message(error.message);
    } finally {
      busy = false;
      submitButton.disabled = false;
    }
  }

  const base = node("input");
  const upstream = node("input");
  const secret = node("input");
  const store = node("select");
  for (const alias of data.stores) store.append(new Option(alias, alias));
  base.required = upstream.required = secret.required = store.required = true;
  base.type = "url";
  const save = node("button", "Save pairing", "primary");
  save.type = "submit";
  save.disabled = !data.stores.length;
  const fields = node("div", undefined, "fields");
  fields.append(field("MCPxy address", base, pairing.base_url || "", "Enter the HTTPS address of your MCPxy instance."),
    field("Upstream name", upstream, pairing.upstream || "", "Use the name shown in MCPxy."),
    field("Credential store", store, pairing.store, "Choose the store that holds the credential."),
    field("Credential for MCPxy", secret, pairing.secret || "", "Enter the name of the saved credential."));
  replaceView(pairForm, node("h2", "Pair MCPxy"),
    fields, save);
  if (!data.stores.length) pairForm.append(node("p", "Set up a credential store before pairing MCPxy.", "muted"));
  pairForm.onsubmit = event => submit(event, () => ({action: "pair",
    base_url: base.value.trim(), upstream: upstream.value.trim(), store: store.value, secret: secret.value.trim(),
  }), "Saving pairing…");

  replaceView(document.getElementById("mcpxy-tools"), table(["Tool", "Classification"],
    data.tools.map(tool => [tool.name, labelFor(tool.classification)]),
    data.pairing ? "No tools found. " + labelFor(data.health) + ". Use Reload to check again." : "Save a pairing to discover tools."));

  function probe(classification) {
    const tool = node("select");
    tool.append(new Option("Skip this step", ""));
    const options = data.tools.filter(item => item.classification === classification);
    for (const option of options) tool.append(new Option(option.name, option.name));
    const args = node("textarea");
    const schema = node("pre");
    const fields = node("fieldset");
    const inputs = node("div", undefined, "fields");
    inputs.append(field("Tool", tool), field("Arguments (JSON object)", args, "{}"));
    fields.append(node("legend", classification === "read" ? "Check a read" : "Check that writes are blocked"), inputs, schema);
    function showSchema() {
      const item = options.find(option => option.name === tool.value);
      schema.hidden = !item;
      schema.textContent = item ? JSON.stringify(item.input_schema, null, 2) : "";
      args.disabled = !item;
    }
    tool.addEventListener("change", showSchema);
    showSchema();
    return {fields, payload() {
      if (!tool.value) return null;
      let value;
      try {
        value = JSON.parse(args.value);
      } catch {
        throw new Error("Enter valid JSON arguments for each selected tool.");
      }
      if (!value || typeof value !== "object" || Array.isArray(value)) {
        throw new Error("Tool arguments must be a JSON object.");
      }
      return {tool: tool.value, args: value};
    }};
  }

  checkForm.hidden = !data.pairing;
  if (data.pairing) {
    const read = probe("read");
    const write = probe("write");
    const confirm = node("input");
    confirm.type = "checkbox";
    confirm.required = true;
    confirm.dataset.resetOnRender = "true";
    checkForm.oninput = event => {
      if (event.target !== confirm) confirm.checked = false;
    };
    const confirmation = field("I have verified that the selected write can safely be dispatched once.", confirm);
    confirmation.className = "check";
    const check = node("button", "Run live check", "primary");
    check.type = "submit";
    replaceView(checkForm, node("h2", "Run a live check"),
      node("p", "Use a test upstream with read-only credentials. Keep writes blocked in MCPxy. Wyrit sends the selected write once. It may take effect if MCPxy allows it.", "prose"),
      read.fields, write.fields,
      confirmation, check);
    checkForm.onsubmit = event => submit(event, () => ({action: "check",
      read: read.payload(), write: write.payload(), confirm: confirm.checked,
    }), "Running the live check…");
  }

  const report = document.getElementById("mcpxy-report");
  const latest = data.latest;
  const rows = [];
  if (!latest) rows.push(emptyState(data.pairing
    ? "No live checks recorded. Use the live check above to run one."
    : "No live checks recorded. Save a pairing to run a live check.", "muted"));
  if (data.pairing && !data.passed) {
    rows.push(node("p", "MCPxy pairing has not been checked live."));
  }
  if (latest) {
    const checked = node("p");
    checked.append(localMinute(latest.time), " · ", node("span", latest.url, "mono"), " · ",
      node("span", latest.upstream, "mono"));
    rows.push(checked);
    const names = ["Find tools", "Run a read through Wyrit", "Check that MCPxy blocks writes", "Check the sandbox"];
    rows.push(table(["Step", "Status", "Evidence", "Wyrit run ID"],
      latest.steps.map((step, index) => {
        const id = latest.run_ids[["discovery", "read", "write", "guest"][index]];
        const evidence = step.evidence
          .replace("Wyrit recorded a dispatched DENIED / WRITE_POLICY response.", "MCPxy blocked the write.")
          .replace("Wyrit did not confirm a downstream WRITE_POLICY denial.", "Wyrit could not confirm that MCPxy blocked the write.")
          .replace(/The selected tool is classified as (read|write)\./,
            (_, value) => "Selected tool type: " + labelFor(value) + ".");
        return [names[index] ?? step.name, labelFor(step.status), evidence,
          id ? runLink(id.slice(0, 8), {q: id}, "View run " + id.slice(0, 8)) : "—"];
      }), "Run a live check to see its steps."));
  }
  replaceView(report, ...rows);
}

async function change(payload, target = "message") {
  if (busy) return false;
  busy = true;
  message(payload.action === "test" ? "Testing connection…" : "Applying configuration…", target, false);
  try {
    const result = await request("/api/config", {revision: state.revision, ...payload});
    if (payload.action !== "test") {
      try {
        await Promise.all([refresh(), refreshOverview()]);
      } catch (error) {
        if (payload.action !== "remove") throw error;
        message("Server removed. Reload the page to see the change.");
      }
    }
    message(result.message, target, !["test", "reload", "remove"].includes(payload.action));
    return true;
  } catch (error) {
    message(error.message, target);
    return false;
  } finally {
    busy = false;
  }
}

const labels = {
  SUCCESS: "Succeeded", SUCCEEDED: "Succeeded", FAILED: "Failed", DENIED: "Blocked",
  UNKNOWN: "Outcome unknown", WRITE_DENIED: "Write blocked", TIMED_OUT: "Timed out", CANCELLED: "Cancelled",
  runnable: "Approved", pending: "Pending", unapproved: "Unapproved", stale: "Stale",
  rejected: "Rejected", retired: "Retired", connected: "Connected", connecting: "Connecting",
  down: "Down", disabled: "Disabled", not_used: "Not used yet", not_running: "Not running",
  http: "Web address", stdio: "Local program", read: "Read-only", write: "Can change things",
  file: "File", env: "Environment", auto: "Automatic", keychain: "Keychain",
  libsecret: "Secret Service", wincred: "Windows Credential Manager", systemd: "systemd",
  aws: "AWS Secrets Manager", gcp: "Google Secret Manager", azure: "Azure Key Vault",
  vault: "HashiCorp Vault", "1password": "1Password",
  pass: "Passed", fail: "Failed", skipped: "Skipped", approved: "Approved",
  approve: "Approved", reject: "Rejected", retire: "Retired", restore: "Restored to review", revoke: "Approval revoked",
  CONNECTION_DROP: "The connection dropped", QUEUE_TIMEOUT: "The call timed out while waiting",
  WRITE_POLICY: "Blocked by write policy", TOOL_ERROR: "Tool reported an error",
  DISPATCH_UNAVAILABLE: "Tool unavailable", INVALID_ARGUMENTS: "Invalid tool arguments",
  WORKLET_UNDECLARED: "Tool missing from the worklet declaration", OUTCOME_UNKNOWN: "Outcome unknown",
  INVALID_RESULT: "Invalid tool result", CALL_TIMEOUT: "Tool call timed out",
  RESULT_TOO_LARGE: "Tool result was too large",
  "FAILED actions": "Failed calls",
  "DENIED actions": "Blocked calls",
  "UNKNOWN actions": "Calls with an unknown outcome",
  "FAILED action rate above": "The share of failed calls rose compared with",
  "DENIED action rate above": "The share of blocked calls rose compared with",
  "Runs with writes denied": "Runs with writes blocked",
  "Runs that hit run_deadline": "Runs that hit the time limit",
  "Runs that hit call_timeout": "Runs that hit the call time limit",
  "Runs that hit max_calls": "Runs that hit the tool call limit",
  "Runs that hit max_output_bytes": "Runs that hit the result size limit",
};
function labelFor(value) {
  return Object.hasOwn(labels, value) ? labels[value] : "Unrecognized";
}
const healthStates = {
  connected: ["●", "ok"], connecting: ["◐", "warn"], pending: ["◐", "warn"],
  down: ["×", "error"], disabled: ["–", "denied"], not_used: ["–", "muted"],
  not_running: ["–", "muted"],
};

const iconPaths = {
  shield: "M12 3l8 3v6c0 5-3.5 8-8 9-4.5-1-8-4-8-9V6z",
  key: "M12 15a4 4 0 1 1-8 0 4 4 0 0 1 8 0z M11 12l9-9M17 6l3 3M15 8l2 2",
  ledger: "M4 4h16v16H4z M8 9h8M8 13h8M8 17h5",
  system: "M3 4h18v12H3z M8 21h8 M12 16v5",
  light: "M16 12a4 4 0 1 1-8 0 4 4 0 0 1 8 0z M12 2v2m0 16v2M2 12h2m16 0h2M5 5l1.5 1.5m11 11L19 19M5 19l1.5-1.5m11-11L19 5",
  dark: "M20 15A9 9 0 0 1 9 4a9 9 0 1 0 11 11z",
  screen: "M5 4h14a2 2 0 0 1 2 2v10a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2z M8 21h8",
  terminal: "M4 17l6-6-6-6M12 19h8",
  play: "M5 4l14 8-14 8z",
  braces: "M20 12a8 8 0 1 1-16 0 8 8 0 0 1 16 0z M9 10l-2 2 2 2M15 10l2 2-2 2",
};
function icon(name) {
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  svg.setAttribute("viewBox", "0 0 24 24");
  svg.setAttribute("aria-hidden", "true");
  svg.setAttribute("class", "stroke-icon");
  const path = document.createElementNS("http://www.w3.org/2000/svg", "path");
  path.setAttribute("d", iconPaths[name]);
  svg.append(path);
  return svg;
}

function health(status, count, lastSeen) {
  const [glyph, color] = healthStates[status] || healthStates.pending;
  const label = labelFor(status);
  const text = lastSeen != null ? label + " (last seen " + timeLabel(lastSeen) + ")" :
    count === undefined ? label : label + " " + count;
  const element = node("span");
  if (status === "not_running") {
    element.setAttribute("role", "group");
    element.setAttribute("aria-label", text);
  }
  const mark = node("span", glyph, "glyph " + color);
  mark.setAttribute("aria-hidden", "true");
  element.append(mark, node("span", text,
    status === "connected" ? "live" : ""));
  return element;
}

function renderHealth() {
  const counts = {};
  for (const server of [...state.servers, ...(state.app_servers ?? [])]) {
    counts[server.health] = (counts[server.health] || 0) + 1;
  }
  const strip = document.getElementById("health");
  replaceView(strip, ...Object.keys(healthStates).filter(status => counts[status])
    .map(status => health(status, counts[status])),
    ...(counts.down ? [] : [node("span", "Nothing is down", "muted")]));
}

function rowButton(label, name, key, action, className) {
  const control = button(label, action, className);
  control.dataset.key = key;
  control.setAttribute("aria-label", label + " " + name);
  return control;
}

function writeState(names, total, changeControl, server) {
  if (server.health !== "connected") {
    const policy = server.settings?.deny_writes ?? server.deny_writes;
    const block = node("div", undefined, "write-state muted");
    const text = policy == null ? "Write state unknown until it connects" :
      "Writes " + (policy ? "blocked" : "allowed") + " (from settings) · not connected";
    block.append(icon("shield"), node("strong", text));
    if (changeControl) block.append(changeControl);
    return block;
  }
  const block = node("div", undefined, "write-state " + (names.length ? "warn" : "ok"));
  const shield = icon("shield");
  const words = node("div");
  const title = !names.length ? "Writes blocked" :
    names.length === total ? "Writes allowed" :
    "Writes allowed on " + names.length + " " + (names.length === 1 ? "tool" : "tools");
  words.append(node("strong", title));
  if (!names.length) words.append(node("small", "Read-only for every agent"));
  else if (names.length <= 3) words.append(node("small", names.join(", "), "mono"));
  block.append(shield, words);
  if (changeControl) block.append(changeControl);
  return block;
}

function serverCard(server, key, facts, headingTag = "h3") {
  const card = node("section", undefined, "server-card");
  card.dataset.rowKey = key;
  card.setAttribute("aria-label", server.name);
  const main = node("div");
  const value = server.transport ?? server.settings?.transport;
  const transport = value ? labelFor(value) : "";
  const connection = [server.source ? "from " + server.source : null, transport].filter(Boolean).join(" · ");
  const heading = node("div", undefined, "actions");
  heading.append(node(headingTag, server.name, "mono"), health(server.health, undefined, server.last_seen),
    node("span", connection, "muted"));
  const appIcon = {"Claude Code": "terminal", "Claude Desktop": "screen", Cursor: "play", Codex: "braces"}[server.source];
  if (appIcon) heading.lastElementChild.prepend(icon(appIcon));
  main.append(heading);
  if (facts) main.append(node("p", facts, "muted"));
  if (server.reason) main.append(node("p", server.reason));
  card.append(main);
  return {card, main};
}

function showDialog(dialog, trigger, initial, fallback = "content") {
  const key = trigger?.dataset.key;
  dialog.onclose = () => {
    dialog.replaceChildren();
    const controls = operatorControls(document.getElementById("content"));
    const current = key && controls.find(control => control.dataset.key === key);
    (current || document.getElementById(fallback)).focus({preventScroll: true});
  };
  initial.autofocus = true;
  dialog.showModal();
  initial.focus();
}

function removeDialog(name, dependants, trigger, apply, fallback) {
  if (busy) return;
  const dialog = document.getElementById("remove-dialog");
  const title = node("h2", "Remove " + name + "?");
  title.id = "remove-dialog-title";
  const notice = node("p");
  notice.id = "remove-dialog-message";
  notice.hidden = true;
  const cancel = button("Cancel", () => dialog.close());
  const remove = button("Remove " + name, async () => {
    if (busy) return;
    cancel.disabled = remove.disabled = true;
    if (await apply(notice.id)) {
      dialog.close();
      message("Removed " + name + ".");
    }
    cancel.disabled = remove.disabled = false;
  }, "destructive");
  dialog.oncancel = event => {
    if (remove.disabled) event.preventDefault();
  };
  const actions = node("div", undefined, "actions");
  actions.append(cancel, remove);
  dialog.replaceChildren(title, ...dependants, actions, notice, liveRegion());
  showDialog(dialog, trigger, cancel, fallback);
}

function removeServer(server, trigger) {
  const names = server.tools.filter(tool => tool.exposed).map(tool => tool.name);
  const dependants = [node("p", "Agents will lose access to " + server.name + ".")];
  if (names.length) dependants.push(toolList(names));
  removeDialog(server.name, dependants, trigger,
    target => change({action: "remove", name: server.name}, target), "add");
}

function toolList(names) {
  const list = node("ul");
  list.append(...names.map(name => node("li", name, "mono")));
  return list;
}

let writeUndoTimer;
function writeStatus(text, undo, triggerKey) {
  const status = document.getElementById("write-status");
  clearTimeout(writeUndoTimer);
  status.replaceChildren(node("span", text));
  if (!undo) return;
  const expires = Date.now() + 10000;
  const removeUndo = () => {
    if (document.activeElement === control) {
      operatorControls(document.getElementById("content"))
        .find(element => element.dataset.key === triggerKey)?.focus({preventScroll: true});
    }
    control.remove();
  };
  const control = rowButton("Undo", "write settings for " + undo.name, triggerKey + ":undo", async () => {
    if (Date.now() >= expires) {
      removeUndo();
      return;
    }
    if (busy) return;
    const {unlocked, unlockDefault, ...payload} = undo;
    const restore = async (target, dialog) => {
      if (!await saveWriteSettings(payload, target)) return;
      dialog?.close();
      removeUndo();
      writeStatus("Restored write settings for " + undo.name + ".");
    };
    if (unlockDefault || unlocked.length) {
      const dialog = document.getElementById("write-dialog");
      const notice = node("p");
      notice.id = "write-dialog-message";
      notice.hidden = true;
      const cancel = button("Cancel", () => dialog.close());
      showWriteConfirmation(dialog, undo.name, unlocked, unlockDefault, cancel, notice,
        () => restore(notice.id, dialog));
      showDialog(dialog, control, cancel);
    } else {
      await restore("message");
    }
  });
  status.append(control);
  writeUndoTimer = setTimeout(removeUndo, 10000);
}

async function saveWriteSettings(payload, target, afterSave) {
  if (busy) return false;
  busy = true;
  message("Saving write settings…", target, false);
  try {
    const result = await request("/api/config", {action: "write_policies", ...payload});
    message("", target);
    afterSave?.(result.revision);
    try {
      await Promise.all([refresh(), refreshOverview()]);
    } catch {
      message("Write settings saved. Reload the page to see them.");
    }
    return true;
  } catch (error) {
    message(error.message, target);
    return false;
  } finally {
    busy = false;
  }
}

function writeChoice(label, key, selected, options) {
  const field = node("fieldset", undefined, "write-choice");
  field.append(node("legend", label));
  const controls = options.map(([value, text]) => {
    const option = node("label", undefined, "check");
    const input = node("input");
    const caption = node("span", text);
    input.type = "radio";
    input.name = key;
    input.value = value;
    input.checked = value === selected;
    option.append(input, caption);
    field.append(option);
    return {input, caption};
  });
  return {field, controls, selected, get value() {
    return controls.find(({input}) => input.checked).input.value;
  }};
}

function showWriteConfirmation(dialog, name, unlocked, unlockDefault, cancel, notice, apply) {
  const title = node("h2", "Allow writes on " + name + "?");
  title.id = "write-dialog-title";
  const allTools = "Allow writes on every tool " + name + " has, including tools it adds later";
  const label = unlockDefault && !unlocked.length ? allTools :
    "Allow writes on " + unlocked.length + (unlocked.length === 1 ? " tool" : " tools");
  const confirm = button(label, async () => {
    if (busy) return;
    confirm.disabled = cancel.disabled = true;
    try { await apply(); } finally { confirm.disabled = cancel.disabled = false; }
  }, "warn-action");
  dialog.oncancel = event => {
    if (confirm.disabled) event.preventDefault();
  };
  const actions = node("div", undefined, "actions");
  actions.append(cancel, confirm);
  dialog.replaceChildren(title, node("p", "This applies to the agents’ next request."),
    ...(unlocked.length ? [toolList(unlocked)] : []),
    ...(unlockDefault && unlocked.length ? [node("p", "The server default also allows writes for future tools without their own setting.")] : []),
    actions, notice, liveRegion());
}

function openWriteDialog(server, revision, trigger) {
  if (busy) return;
  const dialog = document.getElementById("write-dialog");
  const title = node("h2", "Change writes for " + server.name);
  title.id = "write-dialog-title";
  const notice = node("p");
  notice.id = "write-dialog-message";
  notice.hidden = true;
  const actions = node("div", undefined, "actions");
  const cancel = button("Cancel", () => dialog.close());
  const options = [["deny", "Block writes"], ["allow", "Allow writes"]];
  const defaultAllowed = server.settings.deny_writes === false;
  const defaultChoice = writeChoice("Server default", "server-default", defaultAllowed ? "allow" : "deny", options);
  const entries = [defaultChoice];
  const rows = node("ul", undefined, "write-choices");
  const writable = new Map();
  for (const tool of server.tools) {
    const row = node("li");
    row.append(node("strong", tool.name, "mono"));
    if (tool.classification === "read") {
      row.append(node("p", "Read-only tool"));
    } else if (tool.classification === "write" &&
        (server.settings.expose === "all" || server.settings.expose?.includes(tool.name))) {
      const override = server.settings.capabilities?.[tool.name]?.deny_writes;
      const selected = override === undefined ? "inherit" : override ? "deny" : "allow";
      const choice = writeChoice("Writes for " + tool.name, "writes:" + tool.name, selected, [["inherit", ""], ...options]);
      choice.tool = tool.name;
      choice.denied = override;
      entries.push(choice);
      writable.set(tool.name, choice);
      const allowed = override === undefined ? defaultAllowed : !override;
      row.append(node("p", "Current setting: " + (allowed ? "Writes allowed" : "Writes blocked")), choice.field);
    } else {
      row.append(node("p", "Write setting unavailable"));
    }
    rows.append(row);
  }
  const update = () => {
    const inherited = defaultChoice.value === "allow" ? "allowed" : "blocked";
    for (const choice of writable.values()) {
      choice.controls[0].caption.textContent = "Same as server (" + inherited + ")";
    }
    save.disabled = entries.every(entry => entry.selected === entry.value);
  };
  const deniedValue = value => value === "inherit" ? null : value === "deny";
  const allows = (value, fallback) => value === "allow" || (value === "inherit" && fallback);
  const save = button("Save write settings", () => {
    const edited = entries.filter(entry => entry.selected !== entry.value);
    if (!edited.length || busy) return;
    const allowDefault = defaultChoice.value === "allow";
    const unlockDefault = allowDefault && !defaultAllowed;
    const unlocked = [...writable].filter(([, choice]) =>
      allows(choice.value, allowDefault) && !allows(choice.selected, defaultAllowed)).map(([name]) => name);
    const blocked = [...writable].filter(([, choice]) =>
      !allows(choice.value, allowDefault) && allows(choice.selected, defaultAllowed)).map(([name]) => name);
    const sameEffect = edited.filter(entry => entry.tool !== undefined &&
      !unlocked.includes(entry.tool) && !blocked.includes(entry.tool)).map(entry => entry.tool);
    const summary = [
      unlocked.length ? "Allowed writes on " + unlocked.join(", ") + "." : "",
      blocked.length ? "Blocked writes on " + blocked.join(", ") + "." : "",
      sameEffect.length ? "Changed the write setting for " + sameEffect.join(", ") + "." : "",
      allowDefault !== defaultAllowed ? "Changed the server default to " + (allowDefault ? "allow" : "block") + " writes." : "",
    ].filter(Boolean).join(" ");
    const changes = edited.map(entry => ({tool: entry.tool, deny_writes: deniedValue(entry.value)}));
    const previous = edited.map(entry => ({tool: entry.tool,
      deny_writes: (entry.tool === undefined ? server.settings.deny_writes : entry.denied) ?? null}));
    const apply = async () => {
      if (busy) return;
      const controls = [...actions.children];
      controls.forEach(control => { control.disabled = true; });
      await saveWriteSettings({name: server.name, revision, changes}, notice.id, savedRevision => {
        dialog.close();
        writeStatus(server.name + ". " + summary,
          {name: server.name, revision: savedRevision, changes: previous,
            unlocked: blocked, unlockDefault: defaultAllowed && !allowDefault}, trigger.dataset.key);
      });
      controls.forEach(control => { control.disabled = false; });
    };
    if (unlocked.length || unlockDefault) {
      showWriteConfirmation(dialog, server.name, unlocked, unlockDefault, cancel, notice, apply);
      cancel.focus();
    } else {
      return apply();
    }
  }, "primary");
  dialog.oncancel = event => {
    if (cancel.disabled) event.preventDefault();
  };
  actions.append(cancel, save);
  for (const entry of entries) {
    for (const {input} of entry.controls) input.addEventListener("change", update);
  }
  update();
  dialog.replaceChildren(title, node("p", "The server default applies to tools without their own setting."), defaultChoice.field,
    ...(server.tools.length ? [rows] : [node("p", "No tools discovered. Test the server connection to check what tools it offers.")]), actions, notice, liveRegion());
  showDialog(dialog, trigger, cancel);
}

function serverWriteBlock(server, key) {
  const revision = state.revision;
  const control = rowButton("Change", "writes for " + server.name, key + ":change",
    () => openWriteDialog(server, revision, control));
  control.setAttribute("aria-haspopup", "dialog");
  const names = server.tools.filter(tool => tool.can_write).map(tool => tool.name);
  return writeState(names, server.write_tools, control, server);
}

function configuredServerCard(server) {
  const key = "server:" + server.name;
  const exposed = server.tools.filter(tool => tool.exposed);
  const visible = exposed.length === server.tools.length && exposed.length
    ? "all " + exposed.length : exposed.length + " of " + server.tools.length;
  const count = server.tools.length === 1 ? " tool" : " tools";
  const {card, main} = serverCard(server, key, "Agents see " + visible + count, "h2");
  card.id = "server-" + server.name;
  for (const credential of server.credentials) {
    const link = node("a", credential.name + " · " + credential.state);
    link.href = "/credentials";
    main.append(link, node("br"));
  }
  const actions = node("div", undefined, "actions");
  const more = node("details", undefined, "server-more");
  const summary = node("summary", "More");
  summary.setAttribute("aria-label", "More actions for " + server.name);
  const enabled = server.settings.enabled !== false;
  const remove = rowButton("Remove", server.name, key + ":remove", () => removeServer(server, remove), "destructive");
  remove.setAttribute("aria-haspopup", "dialog");
  more.append(summary, rowButton(enabled ? "Disable" : "Enable", server.name, key + ":enabled",
    () => change({action: "enabled", name: server.name, enabled: !enabled})),
    node("hr"), remove);
  actions.append(rowButton("Edit", server.name, key + ":edit", () => openEditor(server)), more);
  main.append(actions);
  const writes = serverWriteBlock(server, key);
  writes.id = "writes-for-" + server.name;
  card.append(writes);
  return card;
}

function appServerCard(server, headingTag = "h3") {
  const key = JSON.stringify(["app-server", server.source, server.name]);
  const {card, main} = serverCard(server, key, "Change it in " + server.source + ".", headingTag);
  card.id = "app-server-" + server.source + "-" + server.name;
  if (server.credentials_in_app) main.append(node("p", "Credentials set in " + server.source + ".", "muted"));
  const controls = node("details", undefined, "server-tools");
  controls.dataset.key = key + ":tools";
  const controlTitle = node("summary", "Tools for " + server.name);
  controls.append(controlTitle);
  const markRead = tools => change({action: "app_tools_read", name: server.name, source: server.source, tools});
  const selected = new Set();
  const bulk = rowButton("Mark the selected tools read-only", "on " + server.name, key + ":bulk",
    () => markRead([...selected]));
  bulk.disabled = true;
  let selectable = false;
  for (const tool of server.tools) {
    const row = node("div", undefined, "actions");
    const label = node("label", undefined, "check");
    label.append(node("span", tool.name + " · " + (tool.classification === "read" ? "Read-only tool" :
      tool.marked_read && !tool.destructive ? "Read-only after the app loads the change" :
      tool.can_write ? "Writes allowed" : "Writes blocked")));
    if (tool.classification === "write" && !tool.destructive && !tool.marked_read) {
      selectable = true;
      const checkbox = node("input");
      checkbox.type = "checkbox";
      checkbox.dataset.key = key + ":select:" + tool.name;
      checkbox.addEventListener("change", () => {
        if (checkbox.checked) selected.add(tool.name);
        else selected.delete(tool.name);
        bulk.disabled = selected.size === 0;
      });
      label.append(checkbox);
      row.append(label, rowButton("Mark read-only", tool.name + " on " + server.name, key + ":read:" + tool.name,
        () => markRead([tool.name])));
    } else row.append(label);
    controls.append(row);
  }
  if (selectable) controls.append(bulk);
  const writable = server.tools.filter(tool => tool.can_write).map(tool => tool.name);
  card.append(writeState(writable, server.tools.filter(tool => tool.classification === "write").length, undefined, server));
  if (server.tools.length) card.append(controls);
  return card;
}

function appGroup(cards) {
  const group = node("details", undefined, "app-servers");
  group.dataset.key = "app-servers";
  group.append(node("summary", "From your apps · " + cards.length + " " + (cards.length === 1 ? "server" : "servers")), ...cards);
  return group;
}

let serverLinkHandled = false;
function renderServers() {
  const cards = state.servers.map(configuredServerCard);
  const apps = (state.app_servers ?? []).map(server => appServerCard(server, "h2"));
  if (apps.length) {
    const group = appGroup(apps);
    group.open = apps.some(card => "#" + encodeURIComponent(card.id) === window.location.hash);
    cards.push(group);
  }
  for (const policy of state.unused_app_policy ?? []) {
    cards.push(node("p", policy.server + " · " + policy.tool + " has an unused tool setting.", "muted"));
  }
  replaceView(document.getElementById("server-list"), ...(cards.length ? cards : [
    emptyState("No servers configured. Open Servers to add a server.", "muted"),
  ]));
  if (!serverLinkHandled) {
    const target = [...document.querySelectorAll("#server-list .server-card, #server-list .write-state[id]")].find(
      card => "#" + encodeURIComponent(card.id) === window.location.hash);
    target?.scrollIntoView();
    serverLinkHandled = Boolean(target);
  }
}

async function changeCredential(revision, payload, target = "message") {
  if (busy) return false;
  busy = true;
  message("Applying credential action…", target, false);
  try {
    const pending = request("/api/credentials", {revision, ...payload});
    delete payload.value;
    const result = await pending;
    try {
      await renderCredentials();
    } catch (error) {
      if (payload.action !== "remove") throw error;
      message("Credential removed. Reload the page to see the change.");
    }
    message(result.message, target, payload.action !== "remove");
    return true;
  } catch (error) {
    message(error.message, target);
    return false;
  } finally {
    busy = false;
  }
}

function credentialForm(revision, payload, stores = []) {
  if (busy) return;
  const trigger = operatorControls(document.getElementById("content")).find(control => control === document.activeElement);
  const dialog = document.getElementById("credential-dialog");
  const form = node("form");
  const title = {add: "Add credential", rotate: "Rotate credential", move: "Move credential"}[payload.action];
  const heading = node("h2", title);
  heading.id = "credential-dialog-title";
  form.append(heading);
  if (payload.name !== undefined) form.append(node("p", payload.name));
  if (payload.server) form.append(node("p", payload.server + " · " + payload.header));
  const fields = node("div", undefined, "fields");
  function field(label, input) {
    const wrapper = node("label", label);
    wrapper.append(input);
    fields.append(wrapper);
    return input;
  }
  let store, name, password;
  if (stores.length) {
    store = field("Destination store", node("select"));
    for (const item of stores) store.append(new Option(item.alias, item.alias));
  }
  if (payload.name === undefined) {
    name = field("Credential name", node("input"));
    name.required = true;
  }
  if (payload.action !== "move") {
    password = field("Credential value", node("input"));
    password.type = "password";
    password.autocomplete = "new-password";
    password.required = true;
  }
  const submit = node("button", title, "primary");
  submit.type = "submit";
  const actions = node("div", undefined, "actions");
  actions.append(submit, button("Cancel", () => dialog.close()));
  form.append(fields, actions);
  form.addEventListener("submit", event => {
    event.preventDefault();
    if (busy) return;
    const input = {...payload, store: store?.value ?? payload.store, name: name?.value ?? payload.name};
    if (password) {
      input.value = password.value;
      password.value = "";
    }
    dialog.close();
    changeCredential(revision, input);
  });
  dialog.replaceChildren(form);
  showDialog(dialog, trigger, store ?? name ?? password ?? submit, "refresh-credentials");
}

let credentialLinkHandled = false;
async function renderCredentials() {
  const data = await request("/api/credentials");
  const change = payload => changeCredential(data.revision, payload);
  const stores = new Map(data.stores.map(store => [store.alias, store]));
  const writable = data.stores.filter(store => store.writable && store.available);
  const storesTable = table(["Store", "Type", "Access", "Availability", "Actions"], data.stores.map(store => {
    const actions = node("div", undefined, "actions");
    if (store.writable && store.available) {
      actions.append(rowButton("Add", "credential to " + store.alias, "store:" + store.alias + ":add",
        () => credentialForm(data.revision, {action: "add", store: store.alias})));
    }
    if (store.managed) actions.append(node("span", "Manage in " + store.managed + "."));
    actions.append(rowButton("Reload", store.alias, "store:" + store.alias + ":reload",
      () => change({action: "reload", store: store.alias})));
    return [store.alias, labelFor(store.type), store.writable ? "Writable" : "Read-only",
      store.available ? "Available" : store.reason, actions];
  }), "No credential stores configured. Set up a credential store in wyrit.toml.");
  replaceView(document.getElementById("credential-stores"), storesTable);
  const rows = data.credentials.map(row => {
    const target = {store: row.store, name: row.name, field: row.field};
    const actions = node("div", undefined, "actions");
    const rowName = data.credentials.filter(item => item.name === row.name).length > 1
      ? [row.name, row.store ?? "Environment", row.field].filter(Boolean).join(" · ") : row.name;
    const test = rowButton("Test", rowName, credentialFragment(row), () => change({action: "test", ...target}));
    actions.append(test);
    const store = stores.get(row.store);
    if (store?.writable && store.available) {
      const key = credentialFragment(row);
      const more = node("details", undefined, "server-more");
      const summary = node("summary", "More");
      summary.setAttribute("aria-label", "More actions for " + rowName);
      summary.dataset.key = key + ":more";
      more.dataset.key = key + ":menu";
      const remove = rowButton("Remove", rowName, key + ":remove", () => {
        const dependants = row.uses.map(use => node("p", use.server + " uses this credential for its " + use.header + " header."));
        dependants.push(node("p", row.uses.length
          ? "Change those server references before removing this credential."
          : "No server references are listed for this credential."));
        removeDialog(row.name, dependants, remove,
          targetId => changeCredential(data.revision, {action: "remove", ...target}, targetId), "refresh-credentials");
      }, "destructive");
      remove.setAttribute("aria-haspopup", "dialog");
      more.append(summary, remove);
      actions.append(rowButton("Rotate", rowName, key + ":rotate",
        () => credentialForm(data.revision, {action: "rotate", ...target})), more);
    }
    const uses = node("div");
    for (const use of row.uses) {
      const line = node("div", use.server + " · " + use.header);
      if (row.store === null && row.state !== "Unavailable" && writable.length) {
        line.append(rowButton("Move", rowName + " for " + use.server + " " + use.header,
          JSON.stringify(["move", row.store, row.name, row.field, use.server, use.header]),
          () => credentialForm(data.revision, {action: "move", ...use}, writable)));
      }
      uses.append(line);
    }
    if (!row.uses.length) uses.textContent = "—";
    const status = node("div", row.state);
    if (row.present !== null) status.append(node("div", row.present ? "Variable set" : "Variable unset"));
    const tested = row.test ? row.test.result + " · " + timeLabel(row.test.time) : "—";
    return [row.field ? row.name + " · " + row.field : row.name, row.store ?? "Environment",
      uses, row.fingerprint ?? "—", row.updated ? timeLabel(Date.parse(row.updated) / 1000) : "—",
      status, tested, actions];
  });
  replaceView(document.getElementById("credential-list"),
    table(["Credential", "Store", "Referencing servers", "Fingerprint", "Updated", "State", "Last test", "Actions"],
      rows, "No credentials found. Use a store above to add a credential."));
  if (!credentialLinkHandled && window.location.hash.startsWith("#credential-")) {
    const link = operatorControls(document.getElementById("credential-list"))
      .find(control => control.dataset.key === window.location.hash);
    link?.focus();
    credentialLinkHandled = Boolean(link);
  }
}

let nextHeaderRow = 0;
function addHeader(name = "", reference = {}, presence = "") {
  const row = node("div", undefined, "fields");
  function field(label, value, required) {
    const wrapper = node("label", label);
    const input = node("input");
    input.value = value;
    input.required = required;
    input.spellcheck = false;
    wrapper.append(input);
    row.append(wrapper);
    return input;
  }
  const header = field("Header name", name, true);
  const modeLabel = node("label", "Reference source");
  const mode = document.createElement("select");
  for (const [value, label] of [["env", "Environment variable"], ["secret", "Credential store"]]) {
    const option = node("option", label);
    option.value = value;
    mode.append(option);
  }
  mode.value = "secret" in reference ? "secret" : "env";
  modeLabel.append(mode);
  row.append(modeLabel);
  const env = field("Variable or credential name", reference.env ?? reference.secret ?? "", true);
  const store = field("Store (optional)", reference.store ?? "", false);
  field("Prefix (optional)", reference.prefix ?? "", false);
  const jsonField = field("AWS JSON field (optional)", reference.field ?? "", false);
  const status = node("span", presence);
  function syncReference() {
    store.parentElement.hidden = mode.value !== "secret";
    jsonField.parentElement.hidden = mode.value !== "secret";
  }
  mode.addEventListener("change", () => {
    status.textContent = "";
    syncReference();
  });
  syncReference();
  env.addEventListener("input", () => { status.textContent = ""; });
  env.addEventListener("change", async () => {
    const value = env.value;
    if (mode.value !== "env" || !/^[A-Za-z_][A-Za-z0-9_]*$/.test(value.trim())) return;
    try {
      const result = await request("/api/config", {action: "header_status", env: value.trim()});
      if (env.value === value) status.textContent = result.present ? "Set" : "Missing";
    } catch (error) {
      if (env.value === value) {
        status.textContent = error.message;
        document.getElementById("announcement").textContent = error.message;
      }
    }
  });
  const actions = node("div", undefined, "actions");
  const remove = button("Remove header", () => row.remove());
  const number = ++nextHeaderRow;
  const nameRemove = () => remove.setAttribute("aria-label", "Remove header " + number +
    (header.value.trim() ? ": " + header.value.trim() : ""));
  header.addEventListener("input", nameRemove);
  nameRemove();
  actions.append(remove, status);
  row.append(actions);
  document.getElementById("header-rows").append(row);
  if (!name) header.focus();
}

function syncTransport() {
  const http = editor.elements.transport.value === "http";
  for (const field of editor.querySelectorAll(".http")) field.hidden = !http;
  document.getElementById("header-rows").closest("fieldset").disabled = !http;
  for (const field of editor.querySelectorAll(".stdio")) field.hidden = http;
  editor.elements.url.required = http;
  editor.elements.command.required = !http;
  editor.elements.url.disabled = !http;
  editor.elements.command.disabled = http;
}

function openEditor(server) {
  editorTrigger = document.activeElement.dataset.key;
  previous = server?.name ?? null;
  edited = server?.settings ?? {};
  editorRevision = state.revision;
  const fields = editor.elements;
  fields.name.value = previous ?? "";
  fields.namespace.value = edited.namespace ?? "";
  fields.transport.value = edited.transport ?? "http";
  fields.url.value = edited.url ?? "";
  fields.command.value = edited.command ?? "";
  fields.args.value = JSON.stringify(edited.args ?? []);
  document.getElementById("header-rows").replaceChildren();
  for (const [name, reference] of Object.entries(edited.headers ?? {})) {
    const present = server.headers[name];
    addHeader(name, reference, present === null ? "" : (present ? "Set" : "Missing"));
  }
  fields.expose.value = JSON.stringify(edited.expose ?? "all");
  fields.enabled.checked = edited.enabled !== false;
  syncTransport();
  document.getElementById("editor-title").textContent = previous ? "Edit " + previous : "Add server";
  message("", "editor-message");
  editor.hidden = false;
  fields.name.focus();
}

function serverRequest(action) {
  const fields = editor.elements;
  const settings = {
    ...edited,
    namespace: fields.namespace.value.trim(),
    transport: fields.transport.value,
    expose: JSON.parse(fields.expose.value),
    enabled: fields.enabled.checked,
  };
  for (const key of ["url", "headers", "command", "args"]) delete settings[key];
  if (settings.transport === "http") {
    settings.url = fields.url.value.trim();
    const headers = [];
    const names = new Set();
    for (const row of document.querySelectorAll("#header-rows > div")) {
      const [name, variable, store, prefix, jsonField] = row.querySelectorAll("input");
      const source = row.querySelector("select").value;
      const key = name.value.trim();
      if (names.has(key.toLowerCase())) throw new Error("Use each header name once.");
      names.add(key.toLowerCase());
      const reference = {[source]: variable.value.trim()};
      if (source === "secret" && store.value.trim()) reference.store = store.value.trim();
      if (prefix.value) reference.prefix = prefix.value;
      if (source === "secret" && jsonField.value) reference.field = jsonField.value;
      headers.push([key, reference]);
    }
    settings.headers = Object.fromEntries(headers);
  } else {
    settings.command = fields.command.value;
    settings.args = JSON.parse(fields.args.value || "[]");
  }
  return {action, name: fields.name.value.trim(), previous, settings, revision: editorRevision};
}

async function submitServer(action) {
  if (!editor.reportValidity() || busy) return;
  let payload;
  try {
    payload = serverRequest(action);
  } catch (error) {
    message(error instanceof SyntaxError ? "Check the JSON in Tools agents see or Arguments." : error.message, "editor-message");
    return;
  }
  if (await change(payload, "editor-message") && action === "save") {
    editor.hidden = true;
    message("Configuration saved.");
    document.getElementById("add").focus();
  }
}

function renderCatalog() {
  const query = document.getElementById("query").value.trim().toLowerCase();
  const rows = [];
  for (const server of state.servers) {
    for (const tool of server.tools) {
      if (![server.name, tool.name, tool.id, tool.description, tool.classification]
        .join(" ").toLowerCase().includes(query)) continue;
      const descriptor = node("div");
      descriptor.append(capabilityName(tool.id || server.name + " / " + tool.name));
      if (tool.id) {
        const details = node("details");
        details.append(node("summary", "Schema"),
          node("p", tool.description, "prose"),
          node("pre", JSON.stringify({input: tool.input_schema, output: tool.output_schema}, null, 2)));
        descriptor.append(details);
      }
      const toggle = rowButton(tool.exposed ? "Hide" : "Show", tool.name,
        JSON.stringify(["visibility", server.name, tool.name]), () => change({
        action: "exposure", name: server.name, tool: tool.name, exposed: !tool.exposed,
      }));
      toggle.setAttribute("aria-label", toggle.textContent + " " + tool.name + (tool.exposed ? " from " : " on ") + server.name);
      toggle.setAttribute("aria-pressed", String(tool.exposed));
      toggle.title = toggle.textContent + " " + tool.name;
      rows.push([descriptor, labelFor(tool.classification), toggle]);
    }
  }
  replaceView(document.getElementById("catalog"),
    table(["Tool", "Type", "Visibility"], rows, "No tools match. Clear the search to see all tools.")
  );
}

function renderWriteBlocks() {
  const sections = state.servers.map(server => {
    const key = "policy:" + server.name;
    const section = node("section", undefined, "server-card");
    section.dataset.rowKey = key;
    section.append(node("h3", server.name, "mono"), serverWriteBlock(server, key));
    return section;
  });
  const apps = (state.app_servers ?? []).map(server => appServerCard(server));
  if (apps.length) sections.push(appGroup(apps));
  replaceView(document.getElementById("policies"), ...(sections.length ? sections : [
    emptyState("No servers configured. Open Servers to add a server.", "muted"),
  ]));
}

function renderPolicy() {
  renderWriteBlocks();
  const limits = document.getElementById("limits");
  const blocks = state.servers.map(server => limitBlock(server.name, server.name,
    state.limits.servers[server.settings.namespace] ?? state.limits.global, server.settings.limits ?? {}));
  replaceView(limits, limitBlock("All servers", null, state.limits.global, state.overrides), ...blocks);
}

const limitNames = {
  run_deadline: "Time limit per run (seconds)",
  call_timeout: "Time limit per call (seconds)",
  max_calls: "Most tool calls per run",
  max_output_bytes: "Largest result (KB)",
};

function limitBlock(title, name, effective, overrides) {
  const form = node("form", undefined, "limit-block");
  form.dataset.rowKey = JSON.stringify(["limits", name]);
  form.append(node("h3", title));
  const fields = {};
  const rows = Object.entries(effective).map(([key, limit]) => {
    const input = node("input");
    input.type = "number";
    input.min = "0";
    const scale = key === "max_output_bytes" ? 1024 : 1;
    input.step = key === "max_calls" ? "1" : "any";
    input.name = key;
    input.value = overrides[key] === undefined ? "" : overrides[key] / scale;
    input.defaultValue = input.value;
    input.placeholder = "Use default";
    input.setAttribute("aria-label", limitNames[key] + " for " + title);
    fields[key] = input;
    input.classList.add("mono");
    return [limitNames[key], node("span", limit.value / scale, "mono"),
      {default: "Built-in default", global: "All servers", server: "This server"}[limit.source], input];
  });
  const actions = node("div", undefined, "actions");
  const save = node("button", "Save limits", "primary");
  save.setAttribute("aria-label", "Save limits for " + title);
  actions.append(save);
  form.append(table(["Limit", "In use", "Set by", "New value"], rows, ""), actions);
  form.addEventListener("submit", event => {
    event.preventDefault();
    const values = Object.entries(fields).filter(([, field]) => field.value !== "");
    change({action: "limits", name, limits: Object.fromEntries(values.map(([key, field]) =>
      [key, key === "max_output_bytes" ? Math.round(field.valueAsNumber * 1024) : field.valueAsNumber]))});
  });
  return form;
}

let feedCursor = 0;
let monitorEpoch = "";
let sourceRevision = "";
let scopeRevision = "";
let feedStart = 0;
const feedSourceUpdates = new Map();
let monitorBusy = false;
let monitorRepeat = false;
let feedPaused = false;
const monitorWindow = document.getElementById("monitor-window");
const activeRunFilters = {};
function renderOutcomeFilter() {
  const select = document.getElementById("run-filters").elements.outcome;
  for (const [title, prefix, values] of [
    ["Run outcomes", "run", ["SUCCESS", "FAILED", "TIMED_OUT", "CANCELLED"]],
    ["Call outcomes", "call", ["SUCCEEDED", "FAILED", "DENIED", "WRITE_DENIED", "UNKNOWN"]],
  ]) {
    const group = node("optgroup");
    group.label = title;
    for (const value of values) group.append(new Option(labelFor(value), prefix + ":" + value));
    select.append(group);
  }
  for (const value of ["SUCCESS", "FAILED", "TIMED_OUT", "CANCELLED", "SUCCEEDED", "DENIED", "WRITE_DENIED", "UNKNOWN"]) {
    const legacy = new Option(labelFor(value), value);
    legacy.hidden = true;
    select.append(legacy);
  }
}
const marks = {SUCCEEDED: ["✓", "ok"], FAILED: ["×", "error"], DENIED: ["⊘", "denied"], UNKNOWN: ["?", "warn"]};

function outcome(value) {
  const label = node("span");
  const runMarks = {SUCCESS: marks.SUCCEEDED, TIMED_OUT: ["◷", "warn"], CANCELLED: ["⊘", "muted"]};
  const [glyph, style] = marks[value] ?? runMarks[value] ?? ["·", "muted"];
  const mark = node("span", glyph, "glyph " + style);
  mark.setAttribute("aria-hidden", "true");
  label.append(mark, node("span", labelFor(value)));
  return label;
}

function recordReason(value) {
  if (Object.hasOwn(labels, value)) return labelFor(value);
  return /^[A-Z][A-Z0-9_]+$/.test(value) ? "No details recorded" : value;
}

function callChip(call, writeBlocked) {
  const text = writeBlocked ? "write · blocked" : call.outcome === "SUCCEEDED" && call.classification === "read"
    ? "read · ok" : call.outcome === "SUCCEEDED" && call.classification === "write"
    ? "write · ok" : labelFor(call.outcome);
  const color = writeBlocked ? "denied" : call.outcome === "SUCCEEDED" && call.classification === "write"
    ? "warn" : marks[call.outcome]?.[1] ?? "muted";
  return node("span", text, "call-chip " + color);
}

function monitorUrl(path, query) {
  return "/api/" + path + "?" + new URLSearchParams({epoch: monitorEpoch, ...query});
}

function sourceLink(ref) {
  const label = /^[a-f0-9]{64}$/i.test(ref) ? ref.slice(0, 8) : ref;
  const link = node("a", label, "mono record-link");
  link.href = monitorUrl("source", {ref});
  link.setAttribute("aria-label", "Run record " + label);
  link.target = "_blank";
  link.rel = "noopener";
  return link;
}

function sources(refs, label = "Run record") {
  if (!refs.length) return "—";
  const details = node("details");
  details.append(node("summary", label));
  details.addEventListener("toggle", () => {
    if (!details.open || details.childElementCount > 1) return;
    const list = node("div", undefined, "actions");
    for (const ref of refs) list.append(sourceLink(ref));
    details.append(list);
  });
  return details;
}

function elapsed(seconds) {
  if (seconds == null) return "—";
  const duration = Math.max(0, seconds);
  return duration >= 1 ? Number(duration.toFixed(1)) + " s" :
    Number((duration * 1000).toFixed(1)) + " ms";
}

function timeLabel(seconds) {
  return new Date(seconds * 1000).toLocaleString();
}

function relativeTimeText(seconds) {
  const age = Math.max(0, Math.floor(Date.now() / 1000 - seconds));
  const [scale, unit] = [[86400, "day"], [3600, "hour"], [60, "min"], [1, "s"]]
    .find(([scale]) => age >= scale) ?? [1, "s"];
  const count = Math.floor(age / scale);
  return age < 5 ? "Now" : count + " " + unit + (count > 1 && scale >= 3600 ? "s" : "") + " ago";
}

function relativeTime(seconds) {
  const time = node("time", relativeTimeText(seconds), "mono");
  time.dateTime = time.title = new Date(seconds * 1000).toISOString();
  time.setAttribute("aria-label", time.textContent + ". " + time.title);
  return time;
}

function localMinute(value) {
  if (value == null) return node("span", "—");
  const date = new Date(typeof value === "number" ? value * 1000 : value);
  const time = node("time", date.toLocaleString(undefined, {dateStyle: "short", timeStyle: "short"}));
  time.title = String(value);
  return time;
}

function capabilityName(name) {
  if (name == null) return "—";
  const label = node("span", undefined, "capability-name tool-chip");
  name.split(/(?<=[._])/u).forEach((part, index) => {
    if (index) label.append(node("wbr"));
    label.append(document.createTextNode(part));
  });
  return label;
}

function saveSourceForm(source, reference, close) {
  const form = node("form");
  const fields = node("div", undefined, "fields");
  const addField = (title, control, wide = false) => {
    const label = node("label", title, wide ? "wide" : undefined);
    control.required = true;
    label.append(control);
    fields.append(label);
    return control;
  };
  const name = addField("Name", node("input"));
  name.pattern = "[a-z][a-z0-9\\-]{0,63}";
  const description = addField("Description", node("input"));
  const operator = addField("Proposed by", node("input"));
  operator.maxLength = 200;
  const schema = addField("Argument schema", node("textarea"), true);
  schema.value = JSON.stringify({type: "object", properties: {}, additionalProperties: false}, null, 2);
  fields.append(node("p", "Leave the schema as an empty object when the source leaves args unused. You can edit the source and schema to add arguments.", "wide prose muted"));
  const code = addField("Source", node("textarea"), true);
  code.value = source;
  code.rows = 6;
  const actions = node("div", undefined, "actions");
  const submit = node("button", "Submit for review", "primary");
  submit.type = "submit";
  actions.append(submit, button("Cancel", close));
  const feedback = node("p");
  feedback.setAttribute("role", "status");
  form.append(fields, actions, feedback);
  form.addEventListener("submit", async event => {
    event.preventDefault();
    submit.disabled = true;
    try {
      const result = await request("/api/config", {
        action: "save_captured_source", ...reference, name: name.value, description: description.value,
        operator: operator.value,
        input_schema: JSON.parse(schema.value), ...(code.value === source && !reference.recording ? {} : {source: code.value}),
      });
      message(result.name + " is pending review in " + titles.worklets + ".");
      close();
    } catch (error) {
      feedback.textContent = error.message;
    } finally {
      submit.disabled = false;
    }
  });
  return form;
}

function showRecording({recording, draft}) {
  const panel = document.getElementById("recording-draft");
  panel.hidden = false;
  const close = () => {
    panel.replaceChildren();
    panel.hidden = true;
  };
  const data = node("details");
  const missing = recording.missing_runs?.map(id => id.slice(0, 8));
  const steps = recording.steps.map(step => ({...step, run_id: step.run_id.slice(0, 8), outcome: labelFor(step.outcome),
    calls: step.calls.map(call => ({...call, outcome: labelFor(call.outcome),
      code: call.code && recordReason(call.code), class: call.class && labelFor(call.class)}))}));
  const details = {
    recording: {...recording, steps, missing_runs: missing},
    draft: {...draft, missing_runs: draft.missing_runs?.map(id => id.slice(0, 8))},
  };
  data.append(node("summary", "Show recording details"), node("pre", JSON.stringify(details, null, 2), "run-source"));
  const started = node("p", "Started ");
  started.append(localMinute(recording.started_at));
  const stopped = node("p", "Stopped ");
  stopped.append(localMinute(recording.closed_at));
  const script = node("pre", undefined, "run-source");
  script.append(sourceCode(draft.source));
  panel.replaceChildren(node("h3", recording.name), node("p", recording.goal), started, stopped,
    node("p", recording.incomplete ? "Incomplete" : recording.closed_at == null ? "In progress" : "Complete"),
    node("h4", "Recorded steps"), table(["Step", "Run", "Calls", "Draft"],
      recording.steps.map((step, index) => {
        const run = node("div", labelFor(step.outcome));
        run.append(node("div", step.run_id.slice(0, 8), "mono"));
        return [index + 1, run, recordedCalls(step.calls),
          draft.dropped_steps.includes(index + 1) ? "Dropped" : "Kept"];
      }), "No recorded steps. Run a tool while recording to collect steps."),
    node("h4", "Candidate inputs"), table(["Name", "Values seen", "Steps"],
      draft.candidate_inputs.map(input => [
        input.name, input.values.map(value => JSON.stringify(value)).join(", "), input.steps.join(", "),
      ]), "No candidate inputs. Edit the draft to add inputs."),
    node("h4", "Worklet draft"), script,
    data, saveSourceForm(draft.source, {action: "propose_recording", recording: recording.id}, close));
  if (recording.notice) panel.insertBefore(node("p", recording.notice), data);
  if (recording.incomplete) panel.insertBefore(node("p",
    "Recording is incomplete. Missing runs " + missing.join(", ") + "."), data);
  panel.scrollIntoView({block: "nearest"});
}

function recordedCalls(calls) {
  if (!calls.length) return "No calls";
  const list = node("div");
  for (const call of calls) {
    const result = labelFor(call.outcome);
    list.append(node("div", (call.capability ?? "Redacted") + " " + result +
      (call.redacted ? " (redacted)" : "")));
  }
  return list;
}

let sessionList = "";
function renderRecordingControls(sessions, recordings) {
  const controls = document.getElementById("recording-controls");
  const submit = async (action, parameters) => {
    try {
      const result = await request("/api/config", {action, ...parameters});
      const saved = Boolean(result.draft) && action !== "read_recording";
      message(saved ? "Recording saved." : result.draft ? "" : "Recording started.", "monitor-message", saved);
      if (result.draft) showRecording(result);
    } catch (error) {
      message(error.message, "monitor-message");
    }
  };
  const signature = JSON.stringify([sessions, recordings]);
  if (controls.childElementCount && signature === sessionList) return;
  sessionList = signature;
  const choose = node("select");
  choose.setAttribute("aria-label", "MCP session");
  for (const session of sessions) {
    const option = node("option", session.id.slice(0, 8) + (session.recording ? " (recording)" : ""));
    option.value = session.id;
    choose.append(option);
  }
  const name = node("input");
  name.placeholder = "Recording name";
  name.setAttribute("aria-label", "Recording name");
  const goal = node("input");
  goal.placeholder = "Recording goal";
  goal.setAttribute("aria-label", "Recording goal");
  const children = [button("Make a worklet", () => submit("record_selected", {
    refs: [...document.querySelectorAll("#run-feed .run-select:checked")]
      .map(input => input.closest(".run-entry").dataset.ref),
    epoch: monitorEpoch,
  }))];
  if (sessions.length) children.push(choose, name, goal,
    button("Start recording", () => submit("start_recording", {
      session: choose.value, name: name.value, goal: goal.value,
    })), button("Stop recording", () => submit("stop_recording", {session: choose.value})));
  if (recordings.length) {
    const finished = node("select");
    finished.setAttribute("aria-label", "Finished recordings");
    for (const recording of recordings) {
      const option = node("option", recording.name);
      option.value = recording.id;
      finished.append(option);
    }
    children.push(finished, button("Open recording", () => submit("read_recording", {
      recording: finished.value,
    })));
  }
  replaceView(controls, ...children);
}

function runCard(row) {
  const run = row.record;
  const card = node("div", undefined, "run-entry");
  const article = node("details", undefined, "run-row");
  card.dataset.rowKey = "run:" + row.ref;
  card.dataset.ended = run.ended_at;
  card.dataset.ref = row.ref;
  const summary = node("summary");
  const fields = node("span", undefined, "run-fields");
  const sequence = run.actions.map(action => action.capability?.split(".").at(-1) ?? "—");
  const shortNames = run.worklet ?? sequence.join(" → ");
  const calls = node("span", shortNames || "No calls", shortNames ? "run-sequence tool-chip" : "run-sequence");
  calls.title = shortNames;
  const time = relativeTime(run.ended_at);
  const duration = elapsed(run.ended_at - run.started_at);
  summary.setAttribute("aria-label", [time.title, labelFor(run.outcome), calls.textContent,
    duration, "run " + run.run_id.slice(0, 8)].join(", "));
  fields.append(time, outcome(run.outcome), calls,
    node("span", duration, "mono"), node("span", run.run_id.slice(0, 8), "mono"));
  const select = node("input", undefined, "run-select");
  select.type = "checkbox";
  select.setAttribute("aria-label", "Select run " + run.run_id.slice(0, 8));
  summary.append(fields);
  card.append(select, article);
  article.addEventListener("click", event => {
    if (event.defaultPrevented || event.target.closest("a, button, input, label, select, textarea") ||
        (event.target.closest("summary") && !summary.contains(event.target))) return;
    if (summary.contains(event.target)) {
      event.preventDefault();
      article.open = !article.open;
    } else if (!article.open) {
      article.open = true;
    }
  });
  const source = node("pre", undefined, "run-source");
  const save = node("div");
  const unavailable = run.source_status === "withheld" ?
    "Source was withheld because it appeared to contain a credential. Check the calls below." :
    "No retained source for this run. Check capture settings for future runs.";
  let sourceExpiry;

  const deniedIndex = run.actions.findIndex(action => action.outcome === "DENIED");
  const denied = run.actions[deniedIndex];
  const deadline = (run.limit_hits ?? [run.limit_hit]).some(hit => hit?.name === "run_deadline");
  const reason = run.reason ? recordReason(run.reason) : (run.outcome === "TIMED_OUT" && deadline ? "The run reached its time limit" :
    denied ? "Call " + (denied.call_id ?? deniedIndex + 1) + " blocked" + (denied.reason === "WRITE_POLICY" ? " by write policy" : "") : null);
  const id = node("div", undefined, "run-id");
  const session = run.context_id && /^[a-f0-9]{32}$/.test(run.context_id)
    ? node("p", "Session " + run.context_id.slice(0, 8), "mono muted") : null;
  if (/^[a-f0-9]{64}$/i.test(run.run_id)) {
    id.append(revisionDisplay(run.run_id, row.ref, "Run ID ", "run ID"), sourceLink(row.ref));
  } else {
    id.append(document.createTextNode("Run " + run.run_id + " · "), sourceLink(row.ref));
  }
  article.append(summary, id);
  if (run.worklet) article.append(node("p", "Worklet " + run.worklet));
  if (reason) article.append(node("p", reason, "run-reason"));
  if (run.notice) article.append(node("p", run.notice, "run-reason"));
  article.append(source, save);
  article.append(table(["Call", "Tool", "Outcome", "Duration", "Result size"],
    run.actions.map((action, index) => {
      const status = node("div");
      status.append(callChip(action, action.reason === "WRITE_POLICY"));
      const code = action.code ??
        (run.actions.length === 1 && action.outcome === "FAILED" && run.reason === "TOOL_ERROR" ? run.reason : null);
      if (code && code !== action.outcome && labelFor(code) !== labelFor(action.outcome)) {
        status.append(node("div", recordReason(code), "prose"));
      }
      if (action.reason && action.reason !== code && action.reason !== "WRITE_POLICY") {
        status.append(node("div", recordReason(action.reason), "prose"));
      }
      if (action.outcome === "UNKNOWN") status.append(node("div", "Check the system the tool called.", "prose"));
      return [action.call_id ?? index + 1, capabilityName(action.capability), status,
        elapsed(action.duration_seconds), action.result_size_bytes == null ? "—" : action.result_size_bytes + " B"];
    }), "No recorded calls. Check the run outcome for details."));
  const capture = node("details");
  const payload = node("pre");
  const url = monitorUrl("captures", {ref: row.ref});
  const reference = {ref: row.ref, epoch: monitorEpoch, run_id: run.run_id};
  capture.append(node("summary", "Captured payloads"), payload);
  let requestVersion = 0;
  async function loadCapture() {
    const version = ++requestVersion;
    clearTimeout(sourceExpiry);
    payload.textContent = "";
    source.textContent = "";
    save.replaceChildren();
    if (!article.open) return;
    source.textContent = "Loading source…";
    try {
      const data = await request(url);
      if (version !== requestVersion || !article.open) return;
      if (data.source) source.replaceChildren(sourceCode(data.source.text));
      else source.textContent = unavailable;
      if (data.source) {
        sourceExpiry = setTimeout(() => {
          source.textContent = unavailable;
          save.replaceChildren();
        }, data.source.remaining_seconds * 1000);
        if (data.can_save) {
          const open = rowButton("Save as " + workletLabel, "from run " + run.run_id.slice(0, 8), row.ref + ":save-worklet", () => {
            const form = saveSourceForm(data.source.text, reference, () => {
              if (form.parentNode === save) save.replaceChildren(open);
            });
            save.replaceChildren(form);
            form.querySelector("input").focus();
          });
          save.append(open);
        }
      }
      payload.textContent = data.payloads.length ? JSON.stringify(data.payloads, null, 2) :
        "No retained payloads for this run. Check capture settings for future runs.";
    } catch (error) {
      if (version === requestVersion && article.open) source.textContent = error.message;
    }
  }
  article.addEventListener("toggle", loadCapture);
  feedSourceUpdates.set(row.ref, {
    update() {
      if (article.open) loadCapture();
    },
    dispose() {
      ++requestVersion;
      clearTimeout(sourceExpiry);
    },
  });
  if (session) article.append(session);
  article.append(capture);
  return card;
}

function attentionLabel(text) {
  return text.replace(/^((?:FAILED|DENIED|UNKNOWN) actions|(?:FAILED|DENIED) action rate above|Runs with writes denied|Runs that hit \w+)/,
    (_, key) => labelFor(key));
}

function renderMonitoring(data, requestedPaused, force) {
  const reset = data.epoch !== monitorEpoch || data.feed_reset;
  const feed = document.getElementById("run-feed");
  if (data.feed_reset && (feed.contains(document.activeElement) || feed.querySelector("details[open]"))) return;
  if (reset) {
    for (const entry of feedSourceUpdates.values()) entry.dispose();
    replaceView(feed);
    feedStart = data.feed_start;
    feedCursor = feedStart;
    feedSourceUpdates.clear();
  }
  if (sourceRevision !== data.source_revision) {
    for (const entry of feedSourceUpdates.values()) entry.update();
    sourceRevision = data.source_revision;
  }
  monitorEpoch = data.epoch;
  renderRecordingControls(data.recording_sessions ?? [], data.finished_recordings ?? []);
  if (!feedPaused && !requestedPaused) {
    scopeRevision = data.scope_revision;
    feed.querySelector(".empty-feed")?.remove();
    if (data.feed_since != null) {
      for (const card of [...feed.children]) {
        const ended = Number(card.dataset.ended);
        const inPeriod = ended > data.feed_since || (ended === data.feed_since && activeRunFilters.period === "today");
        if (inPeriod || card.querySelector("details[open]") || card.contains(document.activeElement)) continue;
        feedSourceUpdates.get(card.dataset.ref)?.dispose();
        feedSourceUpdates.delete(card.dataset.ref);
        card.remove();
      }
    }
    let existing = feed.firstElementChild;
    for (const row of data.feed) {
      while (existing && Number(existing.dataset.ended) > row.record.ended_at) {
        existing = existing.nextElementSibling;
      }
      feed.insertBefore(runCard(row), existing);
    }
    if (!feed.childElementCount) {
      const empty = Object.keys(activeRunFilters).length ? "No runs match these filters. Clear filters to see all runs." : "No recorded runs. Run a tool from your agent to see it here.";
      feed.append(node("p", empty, "prose muted empty-feed"));
    }
    feedCursor = data.cursor;
    for (const time of feed.querySelectorAll(".run-fields time")) {
      const text = relativeTimeText(Date.parse(time.dateTime) / 1000);
      if (time.textContent === text) continue;
      time.textContent = text;
      time.setAttribute("aria-label", text + ". " + time.title);
    }
  }
  if (!reset && !force && (document.activeElement.closest("#monitor table, #health") ||
      document.querySelector("#health details[open], #capability-stats details[open], #server-history details[open]"))) return;
  const strip = data.health;
  const status = document.getElementById("health");
  const attention = node("div", undefined, "attention");
  attention.append(node("strong", "Needs attention"));
  if (!strip.attention.length && !data.health_record_error) attention.append(node("span", "None"));
  for (const item of strip.attention) {
    attention.append(sources(item.refs, attentionLabel(item.label)));
  }
  if (data.health_record_error) attention.append(node("span", "Some health records could not be written.", "warn"));
  replaceView(status,
    attention,
    strip.refs.length ? sources(strip.refs, serverHealthSummary(strip)) :
      node("span", serverHealthSummary(strip)),
    strip.run_refs.length ? sources(strip.run_refs, strip.runs + " runs in the last hour") :
      node("span", "0 runs in the last hour"),
  );
  const capture = data.capture_enabled;
  document.getElementById("capture-summary").textContent =
    "Generated code is on by default for 7 days. Arguments and results are off by default. " +
    (capture.source_overrides ? capture.source_overrides + " source retention overrides. " : "") +
    (capture.payload_servers ? "Arguments and results on for " + capture.payload_servers + " servers." : "");
  const rate = value => (value * 100).toFixed(1) + "%";
  replaceView(document.getElementById("capability-stats"), table(
    ["Tool", "Calls", ...Object.keys(marks).map(labelFor), "Typical", "Slowest", "Run record"],
    data.capabilities.map(stats => [capabilityName(stats.capability), stats.calls, ...Object.keys(marks)
      .map(key => node("span", rate(stats.rates[key]), "mono")),
      node("span", elapsed(stats.p50), "mono"), node("span", elapsed(stats.p95), "mono"), sources(stats.refs)]),
    "No named calls in this window. Try a longer activity window to find calls."
  ));
  replaceView(document.getElementById("server-history"), table(
    ["Server", "Connection history", "Reconnects", "Calls lost to drops"],
    Object.entries(data.servers).map(([name, server]) => {
      const history = node("details");
      history.append(node("summary", "Recorded health transitions"));
      history.addEventListener("toggle", () => {
        if (!history.open || history.childElementCount > 1) return;
        history.append(table(["Time", "Status", "Host", "Reason", "Source"],
          [...server.history].reverse().map(row => [timeLabel(row.record.at),
            labelFor(row.record.status), node("span", row.record.host, "mono"), row.record.reason ?? "—", sourceLink(row.ref)]), "Run a tool to check its server connection."));
      });
      const reconnects = node("div");
      reconnects.append(node("span", server.reconnects.length, "mono"));
      if (server.reconnects.length) reconnects.append(sources(server.reconnects));
      const drops = node("div");
      drops.append(node("span", server.drops.length, "mono"));
      if (server.drops.length) drops.append(sources([...new Set(server.drops.map(drop => drop.ref))]));
      return [name, history, reconnects, drops];
    }), "No recorded server history. Run a tool to check its server connection."
  ));
  const limits = data.limits.map(limit => [
    "Limit hit", limitNames[limit.name] ?? "Limit", limit.namespace ?? "All servers",
    limit.value == null ? "—" : (limit.name === "max_output_bytes" ? limit.value / 1024 + " KB" :
      ["run_deadline", "call_timeout"].includes(limit.name) ? limit.value + " s" : limit.value + " calls"), sourceLink(limit.ref),
  ]);
  const denials = data.denials.map(denial => [
    "Write blocked", capabilityName(denial.capability), node("span", "Call " + denial.call, "mono"), "—", sourceLink(denial.ref),
  ]);
  replaceView(document.getElementById("policy-history"), table(
    ["Event", "Limit or tool", "Scope", "Limit value", "Source"],
    [...limits, ...denials], "No runs hit a limit or had a write blocked in this period. Change the activity window to check earlier runs for limits or blocked writes."
  ));
}

async function refreshMonitoring(force = false) {
  if (monitorBusy) {
    monitorRepeat ||= force;
    return;
  }
  if (!force && document.hidden) return;
  monitorBusy = true;
  const requestedPaused = feedPaused;
  try {
    const data = await request(monitorUrl("monitor", {
      window: monitorWindow.value, after: feedCursor, paused: requestedPaused ? "1" : "0",
      start: feedStart, source_revision: sourceRevision, scope_revision: scopeRevision,
      ...activeRunFilters,
    }));
    renderMonitoring(data, requestedPaused, force);
    message("", "monitor-message");
  } catch (error) {
    message(error.message, "monitor-message");
  } finally {
    monitorBusy = false;
    if (monitorRepeat) {
      monitorRepeat = false;
      refreshMonitoring(true);
    }
  }
}

async function renderCaptureSettings() {
  const data = await request("/api/config", {action: "capture_status"});
  replaceView(document.getElementById("capture-settings"), table(
    ["Server", "Generated code", "Arguments and results"],
    data.servers.map(server => {
      function controls(action, seconds, defaultMinutes, label) {
        const minutes = node("input");
        minutes.type = "number";
        minutes.min = "1";
        minutes.max = "10080";
        minutes.step = "any";
        minutes.required = true;
        minutes.value = seconds ? seconds / 60 : defaultMinutes;
        minutes.setAttribute("aria-label", server.name + " " + label + " retention in minutes");
        const actions = node("div", undefined, "actions");
        async function save(nextSeconds) {
          if (busy) return;
          busy = true;
          try {
            await request("/api/config", {
              action, name: server.name, namespace: server.namespace, seconds: nextSeconds,
            });
            await refreshMonitoring(true);
            await renderCaptureSettings();
            message("Capture settings saved.");
          } catch (error) {
            message(error.message);
          } finally {
            busy = false;
          }
        }
        const retention = node("label", seconds ? "On · retention in minutes" : "Off · retention in minutes");
        retention.append(minutes);
        const name = label + " capture for " + server.name;
        actions.append(retention, rowButton(seconds ? "Update retention" : "Turn on", name, action + ":" + server.name + ":save", () => {
          if (minutes.reportValidity()) save(Math.round(60 * minutes.valueAsNumber));
        }));
        if (seconds) actions.append(rowButton("Turn off and purge", name, action + ":" + server.name + ":purge", () => save(0)));
        return actions;
      }
      return [server.name, controls("capture_source", server.source_seconds, 10080, "generated code"),
        controls("capture", server.seconds, 60, "arguments and results")];
    }), "Add a server to configure capture."
  ));
}

function runsUrl(filters) {
  const query = new URLSearchParams(filters).toString();
  return query ? "/runs?" + query : "/runs";
}

function runLink(label, filters, accessibleName) {
  const link = node("a", label);
  link.href = runsUrl(filters);
  if (accessibleName) link.setAttribute("aria-label", accessibleName);
  return link;
}

function serverHealthSummary(counts) {
  if (counts.not_used && counts.not_used === counts.total) return "Not used yet";
  return counts.connected + " connected · " + (counts.exposed ?? 0) + " tools agents can see" +
    (counts.not_used ? " · " + counts.not_used + " not used yet" : "") +
    (counts.not_running ? " · " + counts.not_running + " not running" : "");
}

function overallState(data, lost) {
  if (lost) return ["×", "Lost contact with Wyrit", "error"];
  const down = data?.servers.filter(server => server.health === "down").length ?? 0;
  if (down) return ["×", down + (down === 1 ? " server down" : " servers down"), "error"];
  const waiting = data?.attention.length ?? 0;
  if (waiting) return ["◐", waiting === 1 ? "1 thing needs you" : waiting + " things need you", "warn"];
  if (!data) return ["◐", "Checking…", "muted"];
  return ["●", "All clear", "ok"];
}

function serverUrl({name, source}) {
  const id = source ? "app-server-" + source + "-" + name : "server-" + name;
  return "/servers#" + encodeURIComponent(id);
}

function credentialFragment({store, name, field}) {
  return "#credential-" + encodeURIComponent(JSON.stringify([store, name, field ?? null]));
}

function renderStatus(data, lost = false) {
  const [glyph, text, color] = overallState(data, lost);
  const pill = document.getElementById("overall-state");
  if (pill.dataset.state !== text) {
    const icon = node("span", glyph, "glyph");
    icon.setAttribute("aria-hidden", "true");
    pill.className = "state-pill " + color;
    pill.dataset.state = text;
    pill.replaceChildren(icon, node("span", " " + text));
  }
  if (!data) return;
  const connected = data.servers.filter(server => server.health === "connected");
  const writable = connected.filter(server => server.writable?.length).length;
  const facts = [
    [connected.length, " servers connected"], [writable, " of " + connected.length + " can write"],
    ...(data.attention.length ? [[data.attention.length, " waiting for you"]] : []),
  ].map(([count, label]) => {
    const fact = node("span", undefined, "muted");
    fact.append(node("strong", count, "mono"), node("span", label));
    return fact;
  });
  const last = data.last_runs[0]?.ended_at;
  const lastRun = node("span", last == null ? "No runs yet" : "Last run ", "muted last-run");
  if (last != null) lastRun.append(relativeTime(last));
  replaceView(document.getElementById("status-facts"), ...facts, lastRun);
}

function attentionAction(item, values) {
  const count = item.refs?.length;
  const runs = count === 1 ? "run" : "runs";
  switch (item.kind) {
    case "server":
      return [item.name + " is down.", "View server", serverUrl(item)];
    case "credential":
      return [item.state === "Never tested" ? "The " + item.name + " credential has never been tested." :
        "The " + item.name + " credential needs attention.", "Test credential", "/credentials" + credentialFragment(item)];
    case "mcpxy":
      return ["MCPxy pairing has not been checked live.", "Check pairing", "/mcpxy"];
    case "worklet":
      return [item.name + " is waiting for review.", "Review worklet", "/worklets#worklet-" + encodeURIComponent(item.name)];
    case "writes":
      return [values.writes_denied + (values.writes_denied === 1 ? " write was blocked today." :
        " writes were blocked today."), "View runs", runsUrl({period: "today", outcome: "WRITE_DENIED"})];
    case "failure":
      return [count + " " + runs + " had failures in the last hour.", "View runs", runsUrl({period: "hour", outcome: "FAILED"})];
    case "unknown":
      return [count + " " + runs + " had unknown outcomes in the last hour.", "View runs",
        runsUrl({period: "hour", outcome: "UNKNOWN"})];
    default:
      return null;
  }
}

function renderOverview(data) {
  const list = node("ul", undefined, "needs-list");
  document.getElementById("overview-intro").hidden = Boolean(data.last_runs.length);
  for (const item of data.attention) {
    const action = attentionAction(item, data.headlines);
    if (!action) continue;
    const [sentence, label, href] = action;
    const row = node("li");
    const link = node("a", label);
    link.href = href;
    link.setAttribute("aria-label", label + ". " + sentence);
    row.append(node("p", sentence), link);
    list.append(row);
  }
  replaceView(document.getElementById("needs-you"), data.attention.length ? list :
    emptyState("Nothing needs your attention. Check Live activity for recent calls.", "muted"));

  const values = data.headlines;
  const metrics = [
    ["Runs today", values.runs, {period: "today"}],
    ["Writes blocked today", values.writes_denied, {period: "today", outcome: "WRITE_DENIED"}],
  ];
  replaceView(document.getElementById("headlines"), ...metrics.map(([label, value, filters]) => {
    const card = node("div");
    const number = node("dd", undefined, "metric-value mono");
    number.append(runLink(value, filters, label + ": " + value));
    card.append(node("dt", label), number);
    return card;
  }));

  const cards = [];
  const apps = [];
  for (const server of data.servers) {
    const {card, main} = serverCard(server, server.name,
      server.health === "connected" ? server.tools + (server.tools === 1 ? " tool agents can see" : " tools agents can see") : "");
    const link = node("a", "View server");
    link.href = serverUrl(server);
    link.setAttribute("aria-label", "View server " + server.name + (server.source ? " from " + server.source : ""));
    main.append(link);
    let changeWrites;
    if (!server.source) {
      changeWrites = node("a", "Change", "control-link");
      changeWrites.href = "/servers#" + encodeURIComponent("writes-for-" + server.name);
      changeWrites.setAttribute("aria-label", "Change writes for " + server.name);
    }
    card.append(writeState(server.writable ?? [], server.write_tools, changeWrites, server));
    (server.source ? apps : cards).push(card);
  }
  if (apps.length) cards.push(appGroup(apps));
  replaceView(document.getElementById("overview-servers"), ...(cards.length ? cards :
    [emptyState("No servers configured. Open Servers to add a server.", "muted")]));
}

let activityPaused = false;
function renderActivity(data) {
  if (activityPaused) return;
  const rows = data.activity.map(call => {
    const row = node("div", undefined, "activity-row");
    const date = new Date(call.time * 1000);
    const time = node("time", date.toLocaleTimeString([], {hour: "2-digit", minute: "2-digit", hourCycle: "h23"}), "mono muted");
    time.dateTime = time.title = date.toISOString();
    time.setAttribute("aria-label", time.title);
    const tool = node("span", call.tool, "tool-chip");
    tool.setAttribute("role", "img");
    tool.setAttribute("aria-label", call.tool);
    tool.title = call.tool;
    row.append(time, tool, callChip(call, call.write_blocked));
    return row;
  });
  replaceView(document.getElementById("overview-runs"), ...(rows.length ? rows :
    [emptyState("No recent calls. Open Runs to check older calls.", "muted")]));
}

let overviewSnapshot;
let overviewData;
let overviewRequest;
function refreshOverview() {
  if (overviewRequest) return overviewRequest;
  overviewRequest = (async () => {
    try {
      const data = await request("/api/overview");
      if (!overviewData && page === "overview") message("");
      overviewData = data;
      renderStatus(data);
      const snapshot = JSON.stringify(data);
      if (snapshot === overviewSnapshot) return;
      if (page === "overview") renderOverview(data);
      if (page === "overview" || page === "servers") renderActivity(data);
      overviewSnapshot = snapshot;
    } catch (error) {
      renderStatus(overviewData, true);
      if (!overviewData && page === "overview") message(error.message);
    } finally {
      overviewRequest = null;
    }
  })();
  return overviewRequest;
}

let workletLinkHandled = false;
async function renderWorklets() {
  const {worklets} = await request("/api/worklets");
  const panel = document.getElementById("worklets");
  let linkedReview;
  keepOperatorPlace(panel, () => { linkedReview = renderWorkletRows(panel, worklets); });
  if (linkedReview && !workletLinkHandled) {
    linkedReview.scrollIntoView();
    workletLinkHandled = true;
  }
}

function revisionDisplay(revision, name, prefix, kind = "revision") {
  const line = node("p", prefix);
  line.append(node("code", revision.slice(0, 8)), rowButton("Copy", kind + " for " + name,
    prefix + name, async () => {
      try {
        await navigator.clipboard.writeText(revision);
        message("Copied the " + kind + " for " + name + ".", "message", false);
      } catch {
        message("Could not copy the " + kind + ".");
      }
    }));
  return line;
}

function sourceCode(text) {
  const code = node("code");
  const syntax = /\/\/[^\r\n]*|\/\*[\s\S]*?\*\/|"(?:\\[\s\S]|[^"\\])*"|'(?:\\[\s\S]|[^'\\])*'|\`(?:\\[\s\S]|[^\`\\])*\`|\b(?:await|async|const|else|for|function|if|let|of|return|throw|try|catch|true|false|null|undefined)\b/g;
  let end = 0;
  for (const match of text.matchAll(syntax)) {
    const word = match[0];
    code.append(document.createTextNode(text.slice(end, match.index)),
      node("span", word, word.startsWith("/") ? "source-comment" :
        ["'", '"', "\`"].includes(word[0]) ? "source-string" : "source-keyword"));
    end = match.index + word.length;
  }
  code.append(document.createTextNode(text.slice(end)));
  return code;
}

function renderWorkletRows(panel, worklets) {
  panel.replaceChildren();
  const statuses = ["runnable", "pending", "unapproved", "stale", "rejected", "retired"];
  const waiting = new Set(["pending", "unapproved", "stale"]);
  const counts = Object.fromEntries(statuses.map(status => [status, 0]));
  for (const worklet of worklets) counts[worklet.state]++;
  const needsReview = worklets.filter(worklet => waiting.has(worklet.state)).length;
  const strip = document.getElementById("health");
  strip.setAttribute("aria-label", titles.worklets + " summary");
  strip.replaceChildren(...statuses.filter(status => counts[status]).map(status =>
    node("span", labelFor(status) + " " + counts[status])));
  if (needsReview) strip.append(node("strong", "Needs review " + needsReview, "warn"));
  const queue = node("section");
  queue.append(node("h2", "Review queue"));
  if (!needsReview) queue.append(node("p", "No worklets waiting for review. Open Runs to save a worklet from a run.", "muted"));
  const library = node("section");
  library.append(node("h2", "Library"));
  if (worklets.length === needsReview) library.append(node("p", "No worklets in the library. Approve a worklet to add it here.", "muted"));
  panel.append(queue, library);
  let linkedReview;
  for (const worklet of worklets) {
    const row = node("article", undefined, "worklet-row");
    const detail = node("details");
    row.id = "worklet-" + worklet.name;
    row.append(detail);
    const inQueue = waiting.has(worklet.state);
    if ("#" + encodeURIComponent(row.id) === window.location.hash) {
      detail.open = true;
      linkedReview = row;
    }
    const summary = node("summary");
    const fields = node("span", undefined, "worklet-fields");
    fields.append(node("strong", worklet.name),
      node("span", labelFor(worklet.state), worklet.state === "runnable" ? "ok" : "warn"));
    if (worklet.reason || worklet.state === "stale") {
      const next = worklet.state === "stale" ? " Review the changes before approving it again." : "";
      const reason = worklet.reason?.replace(/Capability (\S+) classification changed from (read|write) to (read|write)\./g,
        (_, tool, _from, to) => "Tool " + tool + (to === "write" ? " can now change things." : " is now read-only.")).replace(/Capability (\S+)/g, "Tool $1");
      fields.append(node("span", (reason || "This worklet changed since approval.") + next, "prose muted wide"));
    }
    if (worklet.description) fields.append(node("span", worklet.description, "prose wide"));
    if (inQueue && worklet.revision) {
      const proposal = worklet.proposal;
      const sourceRun = proposal?.source_run;
      const proposed = node("span", proposal ?
        "Proposed by " + proposal.proposed_by + " on " : "Proposal details unavailable.", "wide muted");
      if (proposal) proposed.append(localMinute(proposal.proposed_at));
      fields.append(proposed);
      const capabilities = Object.entries(worklet.capabilities).map(([id, record]) => {
        const current = worklet.current_capabilities[id]?.class;
        const classification = current ? labelFor(current) : labelFor(record.class) + ", unavailable";
        return id + " (" + classification + ")";
      });
      fields.append(node("span", capabilities.length ? capabilities.join(" · ") : "No tool calls. Check the worklet source to see what it does.", "wide mono"));
      const origin = node("span", sourceRun ? "Source run " + labelFor(sourceRun.outcome) + " · " : proposal?.recording ?
        "Recording " + proposal.recording : "No source run recorded. Check the worklet source below.", "wide muted");
      if (sourceRun) origin.append(localMinute(sourceRun.ended_at),
        " · " + elapsed(Math.max(0, sourceRun.ended_at - sourceRun.started_at)));
      fields.append(origin);
    }
    if (!inQueue) {
      const {runs, success_rate, last_run, average_duration} = worklet.stats;
      const lastRun = node("span", "Last run ", "last-run");
      lastRun.append(localMinute(last_run));
      fields.append(node("span", runs + (runs === 1 ? " run" : " runs") + " · " +
        (success_rate == null ? "Success rate —" : (success_rate * 100).toFixed(1) + "% succeeded")),
      lastRun, node("span", "Average duration " + (average_duration == null ? "—" : elapsed(average_duration))));
    }
    summary.append(fields);
    detail.append(summary);
    if (worklet.revision) {
      detail.append(revisionDisplay(worklet.revision, worklet.name, "Revision "));
      const review = Array.isArray(worklet.reviews) ? worklet.reviews.at(-1) : null;
      if (review?.action) {
        const {action, operator, revision, at} = review;
        const reviewed = node("p", labelFor(action) + " by " + operator + " on ");
        reviewed.append(localMinute(at));
        detail.append(reviewed,
          ...(typeof revision === "string" ? [revisionDisplay(revision, worklet.name, "Reviewed revision ", "reviewed revision")] : []));
      } else if (worklet.approval) {
        const approved = node("p", "Approval recorded by " + worklet.approval.approved_by + " on ");
        approved.append(localMinute(worklet.approval.approved_at));
        detail.append(approved);
      }
      const sourcePanel = node("pre", undefined, "run-source");
      sourcePanel.append(sourceCode(worklet.source ?? ""));
      detail.append(node("h3", "Source"), sourcePanel);
      if (worklet.proposal?.proposer_note) {
        detail.append(node("h3", "Proposer's note"), node("p", worklet.proposal.proposer_note, "prose"));
      }
      if (worklet.missing_recording_runs?.length) {
        detail.append(node("p", "Recording is incomplete. Missing runs " +
          worklet.missing_recording_runs.map(id => id.slice(0, 8)).join(", ") + "."));
      }
      if (worklet.recording_steps) {
        detail.append(node("h3", "Recorded steps"), table(
          ["Step", "Run", "Calls", "Proposed source"],
          worklet.recording_steps.map(step => [
            String(step.number), labelFor(step.outcome),
            recordedCalls(step.calls),
            step.dropped ? "Dropped" : "Referenced",
          ]), "No recorded steps. Run a tool while recording to collect steps."));
      }
      if (worklet.recording_message) {
        detail.append(node("p", worklet.recording_message));
      }
      detail.append(node("h3", "Input schema"), node("pre", JSON.stringify(worklet.input_schema, null, 2), "run-source"));
      detail.append(node("h3", "Tools"), table(["Tool", "Type when recorded", "Current type"],
        Object.entries(worklet.capabilities).map(([id, record]) =>
          [capabilityName(id), labelFor(record.class), worklet.current_capabilities[id] ? labelFor(worklet.current_capabilities[id].class) : "Unavailable"]), "No tool calls. Check the worklet source to see what it does."));
      if (worklet.diff) detail.append(node("h3", "Changes since approval"),
        node("pre", worklet.diff.replace(/("schema_digest":\s*")([a-f0-9]{8})[a-f0-9]{56}"/g, '$1$2…"'), "run-source"));
      if (inQueue) detail.append(node("p",
        "After approval, agents can run this worklet by name. The same sandbox, limits and write settings apply.",
        "prose"));
      const actions = node("div", undefined, "actions");
      const operator = node("input");
      operator.required = true;
      operator.maxLength = 200;
      const label = node("label", "Your name for the record");
      operator.setAttribute("aria-label", "Your name for the record for " + worklet.name);
      operator.dataset.key = "worklet:" + worklet.name + ":operator";
      try { operator.value = localStorage.getItem("wyrit-operator") ?? ""; } catch {}
      operator.defaultValue = operator.value;
      operator.addEventListener("input", () => {
        try { localStorage.setItem("wyrit-operator", operator.value); } catch {}
        for (const other of panel.querySelectorAll("input[data-operator]")) {
          if (other !== operator) other.value = operator.value;
        }
      });
      operator.dataset.operator = "";
      label.append(operator);
      const update = async action => {
        if (busy || !operator.reportValidity()) return;
        busy = true;
        try {
          const result = await request("/api/config", {
            action, name: worklet.name, revision: worklet.revision, operator: operator.value,
          });
          await renderWorklets();
          message(result.message);
        } catch (error) {
          message(error.message);
        } finally {
          busy = false;
        }
      };
      actions.append(label);
      if (inQueue) {
        const approve = rowButton("Approve", worklet.name, row.id + ":approve", () => update("approve_worklet"), "primary");
        approve.setAttribute("data-worklet-action", "approve");
        approve.disabled = Object.values(worklet.current_capabilities).includes(null);
        actions.append(approve, rowButton("Reject", worklet.name, row.id + ":reject", () => update("reject_worklet")));
        if (approve.disabled) {
          const reason = node("span", "A tool this worklet needs is not available.");
          reason.id = row.id + "-approve-reason";
          approve.setAttribute("aria-describedby", reason.id);
          actions.append(reason);
        }
      } else if (worklet.state === "runnable") {
        actions.append(rowButton("Retire", worklet.name, row.id + ":retire", () => update("retire_worklet")));
      } else {
        actions.append(rowButton("Restore to review", worklet.name, row.id + ":restore", () => update("restore_worklet")));
      }
      (inQueue ? row : detail).append(actions);
    }
    (inQueue ? queue : library).append(row);
  }
  return linkedReview;
}

function setupTheme(group) {
  const choices = ["system", "light", "dark"];
  let initial = "system";
  try {
    const saved = localStorage.getItem("wyrit-theme");
    if (choices.includes(saved)) initial = saved;
  } catch {
    // The theme still works without storage.
  }
  const controls = choices.map((choice, index) => {
    const control = button("", () => select(choice));
    control.setAttribute("role", "radio");
    control.title = "Use " + choice + " theme";
    control.setAttribute("aria-label", control.title);
    control.append(icon(choice));
    control.addEventListener("keydown", event => {
      const offset = {ArrowLeft: -1, ArrowUp: -1, ArrowRight: 1, ArrowDown: 1}[event.key];
      if (!offset) return;
      event.preventDefault();
      const next = (index + offset + choices.length) % choices.length;
      select(choices[next]);
      controls[next].focus();
    });
    return control;
  });
  function select(choice) {
    document.documentElement.dataset.theme = choice;
    controls.forEach((control, index) => {
      const checked = choices[index] === choice;
      control.setAttribute("aria-checked", String(checked));
      control.tabIndex = checked ? 0 : -1;
    });
    try {
      localStorage.setItem("wyrit-theme", choice);
    } catch {
      // The theme still works without storage.
    }
  }
  group.append(...controls);
  select(initial);
}

document.querySelector('[data-target="worklets"]').textContent = titles.worklets;
const titleElement = document.getElementById("title");
titleElement.textContent = titles[page];
const titleIcon = {credentials: "key", capabilities: "shield", policy: "shield", monitor: "ledger"}[page];
if (titleIcon) titleElement.prepend(icon(titleIcon));
document.title = titles[page] + " · Wyrit";
document.getElementById(page).hidden = false;
const configPage = ["servers", "capabilities", "policy"].includes(page);
if (page === "capabilities" || page === "policy") {
  document.getElementById("capabilities").hidden = false;
  document.getElementById("policy").hidden = false;
}
document.getElementById("health").hidden = !(configPage || page === "worklets" || page === "monitor");
document.getElementById("reload").hidden = !configPage;
const currentTab = document.querySelector('[data-target="' + (page === "policy" ? "capabilities" : page) + '"]');
currentTab.setAttribute("aria-current", "page");
const pageMenu = document.getElementById("console-page");
for (const link of document.querySelectorAll("nav a")) {
  pageMenu.append(new Option(link.textContent, link.getAttribute("href")));
}
pageMenu.value = currentTab.getAttribute("href");
pageMenu.addEventListener("change", () => { window.location.href = pageMenu.value; });
setupTheme(theme);
if (page === "monitor") renderOutcomeFilter();
document.getElementById("reload").addEventListener("click", () => change({action: "reload"}));
document.getElementById("refresh-mcpxy").addEventListener("click", () => {
  if (!busy) renderMCPxy().catch(error => message(error.message));
});

document.getElementById("refresh-credentials").addEventListener("click", () => {
  if (!busy) renderCredentials().catch(error => message(error.message));
});
document.getElementById("control-room").hidden = !["overview", "servers"].includes(page);
document.getElementById("add").hidden = page !== "servers";
document.getElementById("pause-activity").addEventListener("click", event => {
  activityPaused = !activityPaused;
  event.currentTarget.setAttribute("aria-pressed", String(activityPaused));
  if (!activityPaused && overviewData) renderActivity(overviewData);
});
document.getElementById("add").addEventListener("click", () => openEditor());
document.getElementById("cancel").addEventListener("click", () => {
  editor.hidden = true;
  const trigger = operatorControls(document.getElementById("server-list"))
    .find(control => control.dataset.key === editorTrigger);
  (trigger ?? document.getElementById("add")).focus();
});
document.getElementById("test").addEventListener("click", () => submitServer("test"));
editor.elements.transport.addEventListener("change", syncTransport);
document.getElementById("add-header").addEventListener("click", () => addHeader());
editor.addEventListener("submit", event => {
  event.preventDefault();
  submitServer("save");
});
document.getElementById("query").addEventListener("input", renderCatalog);
monitorWindow.addEventListener("change", () => refreshMonitoring(true));
const runFilters = document.getElementById("run-filters");
const runQuery = new URLSearchParams(location.search);
for (const input of runFilters.querySelectorAll("[name]")) {
  input.value = runQuery.get(input.name) ?? "";
  if (input.value) activeRunFilters[input.name] = input.value;
}
runFilters.addEventListener("submit", event => {
  event.preventDefault();
  const filters = {};
  for (const [name, value] of new FormData(runFilters)) {
    if (value.trim()) filters[name] = value.trim();
  }
  location.assign(runsUrl(filters));
});
document.getElementById("pause-feed").addEventListener("click", event => {
  feedPaused = !feedPaused;
  event.currentTarget.setAttribute("aria-pressed", String(feedPaused));
  if (!feedPaused) refreshMonitoring(true);
});
refresh().catch(error => message(error.message));
if (page !== "overview") refreshOverview();
setInterval(async () => {
  if (document.hidden) return;
  const status = refreshOverview();
  if (page === "monitor") await refreshMonitoring();
  if (configPage && !busy) {
    try {
      const next = await request("/api/state");
      if (!busy && next.revision === state.revision && JSON.stringify(next) !== JSON.stringify(state)) {
        state = next;
        renderHealth();
        if (page === "servers") renderServers();
        else {
          renderWriteBlocks();
          renderCatalog();
        }
      }
    } catch {
      // The status line reports contact changes independently of this view.
    }
  }
  await status;
}, 5000);
