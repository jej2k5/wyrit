"use strict";

const page = document.body.dataset.page;
const workletLabel = "worklet";
const titles = {overview: "Overview", servers: "Servers", credentials: "Credentials", mcpxy: "MCPxy",
  capabilities: "Capabilities and policy", policy: "Capabilities and policy",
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
  const element = node("p", text, className);
  element.setAttribute("role", "status");
  element.setAttribute("aria-label", text);
  return element;
}

function table(headers, rows, empty) {
  if (!rows.length) return emptyState(empty, "prose muted");
  const table = node("table");
  const head = table.createTHead().insertRow();
  for (const label of headers) {
    const cell = node("th", label);
    cell.scope = "col";
    head.append(cell);
  }
  const body = table.createTBody();
  for (const row of rows) {
    const tr = body.insertRow();
    for (const item of row) {
      const cell = tr.insertCell();
      if (item instanceof Node) cell.append(item);
      else if (typeof item === "number") cell.append(node("span", item, "mono"));
      else cell.textContent = item;
    }
  }
  return table;
}

function message(text, target = "message") {
  const element = document.getElementById(target);
  element.textContent = text;
  element.hidden = !text;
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
  setNavCount("server-count", state.servers.length + (state.app_servers?.length ?? 0));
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
  const pairForm = document.getElementById("mcpxy-pair");
  const checkForm = document.getElementById("mcpxy-check");

  function field(label, input, value) {
    const wrapper = node("label", label);
    if (value !== undefined) input.value = value;
    wrapper.append(input);
    return wrapper;
  }

  async function submit(event, payload, progress) {
    event.preventDefault();
    if (busy) return;
    busy = true;
    const form = event.currentTarget;
    const submitButton = form.querySelector("[type=submit]");
    submitButton.disabled = true;
    message(progress);
    try {
      await request("/api/mcpxy", {revision: data.revision, ...payload()});
      await renderMCPxy();
      message("");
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
  fields.append(field("HTTPS base URL", base, pairing.base_url || ""),
    field("Upstream slug", upstream, pairing.upstream || ""),
    field("Credential store", store, pairing.store),
    field("Proxy credential name", secret, pairing.secret || ""));
  pairForm.replaceChildren(node("h2", "Pair MCPxy"),
    fields, save);
  if (!data.stores.length) pairForm.append(node("p", "Configure a credential store to pair MCPxy.", "muted"));
  pairForm.onsubmit = event => submit(event, () => ({action: "pair",
    base_url: base.value.trim(), upstream: upstream.value.trim(), store: store.value, secret: secret.value.trim(),
  }), "Saving pairing…");

  document.getElementById("mcpxy-tools").replaceChildren(table(["Tool", "Classification"],
    data.tools.map(tool => [tool.name, tool.classification]),
    data.pairing ? "No tools discovered. Connection status is " + data.health + "." : "Save a pairing to discover tools."));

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
    fields.append(node("legend", classification === "read" ? "Read probe" : "Write denial probe"), inputs, schema);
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
    const confirmation = field("I have verified that the selected write can safely be dispatched once.", confirm);
    confirmation.className = "check";
    const check = node("button", "Run live check", "primary");
    check.type = "submit";
    checkForm.replaceChildren(node("h2", "Run a live check"),
      node("p", "Use a test upstream with read-only upstream credentials. Keep MCPxy's write deny policy enabled. Wyrit dispatches the selected write once and it may take effect if MCPxy allows it.", "prose"),
      read.fields, write.fields,
      confirmation, check);
    checkForm.onsubmit = event => submit(event, () => ({action: "check",
      read: read.payload(), write: write.payload(), confirm: confirm.checked,
    }), "Running the live check…");
  }

  const report = document.getElementById("mcpxy-report");
  const latest = data.latest;
  report.replaceChildren();
  if (!latest) report.append(node("p", "No live checks recorded.", "muted"));
  if (data.pairing && !data.passed) {
    report.append(node("p", "MCPxy pairing has not been checked live."));
  }
  if (latest) {
    report.append(node("p", new Date(latest.time * 1000).toLocaleString() + " · " + latest.url + " · " + latest.upstream));
    report.append(table(["Step", "Status", "Evidence", "Wyrit run ID"],
      latest.steps.map((step, index) => {
        const id = latest.run_ids[["discovery", "read", "write", "guest"][index]];
        return [step.name, step.status, step.evidence, id ? runLink(id, {q: id}) : "—"];
      }), ""));
  }
}

async function change(payload, target = "message") {
  if (busy) return false;
  busy = true;
  message(payload.action === "test" ? "Testing connection…" : "Applying configuration…", target);
  try {
    const result = await request("/api/config", {revision: state.revision, ...payload});
    if (payload.action !== "test") await refresh();
    message(result.message, target);
    return true;
  } catch (error) {
    message(error.message, target);
    return false;
  } finally {
    busy = false;
  }
}

const healthStates = {
  connected: ["●", "Connected", "ok"],
  connecting: ["◐", "Connecting", "warn"],
  pending: ["◐", "Pending reload", "warn"],
  down: ["×", "Down", "error"],
  disabled: ["–", "Disabled", "denied"],
  not_used: ["–", "Not used yet", "muted"],
  not_running: ["–", "Not running", "muted"],
};

function health(status, count, lastSeen) {
  const [glyph, label, color] = healthStates[status] || healthStates.pending;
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
  document.getElementById("health").replaceChildren(
    ...Object.keys(healthStates).filter(status =>
      !["not_used", "not_running"].includes(status) || counts[status])
      .map(status => health(status, counts[status] ?? (counts.not_used ? undefined : 0)))
  );
}

function renderServers() {
  const rows = state.servers.map(server => {
    const connection = node("div");
    connection.append(health(server.health));
    if (server.reason) connection.append(node("div", server.reason, "prose"));
    const credentials = node("div");
    for (const row of server.credentials) {
      const link = node("a", (row.store ?? "Environment") + " · " + row.state);
      link.href = "/credentials";
      link.title = row.name;
      credentials.append(node("div"));
      credentials.lastChild.append(link);
    }
    if (!server.credentials.length) credentials.textContent = "—";
    const tools = node("div", server.tools.map(tool => tool.name).join(", ") || "—", "mono");
    const actions = node("div", undefined, "actions");
    const enabled = server.settings.enabled !== false;
    actions.append(
      button("Edit", () => openEditor(server)),
      button(enabled ? "Disable" : "Enable", () => change({action: "enabled", name: server.name, enabled: !enabled})),
      button("Remove", () => {
        if (confirm("Remove " + server.name + "?")) change({action: "remove", name: server.name});
      }),
    );
    return [server.name, connection, credentials, tools, actions];
  });
  for (const server of state.app_servers ?? []) {
    const name = node("div", server.name);
    name.append(node("div", "from " + server.source, "muted"));
    const connection = node("div");
    connection.append(health(server.health, undefined, server.last_seen));
    if (server.reason) connection.append(node("div", server.reason, "prose"));
    const tools = node("div");
    const actions = node("div");
    const markRead = names => change({action: "app_tools_read", name: server.name,
      source: server.source, tools: names});
    const selected = new Set();
    const bulk = button("Mark the selected tools read-only", () => markRead([...selected]));
    bulk.disabled = true;
    let selectable = false;
    for (const tool of server.tools) {
      const row = node("div");
      const label = node("label");
      const canMark = tool.classification === "write" && !tool.destructive && !tool.marked_read;
      if (canMark) {
        selectable = true;
        const checkbox = node("input");
        checkbox.type = "checkbox";
        checkbox.addEventListener("change", () => {
          if (checkbox.checked) selected.add(tool.name);
          else selected.delete(tool.name);
          bulk.disabled = selected.size === 0;
        });
        label.append(checkbox);
      }
      const description = tool.classification === "read" ? "read-only" :
        tool.marked_read && !tool.destructive ? "read-only after the app loads the change" : "write denied";
      label.append(node("span", tool.name + " (" + description + ")"));
      row.append(label);
      if (canMark) row.append(button("Mark read-only", () => markRead([tool.name])));
      tools.append(row);
    }
    if (selectable) actions.append(bulk);
    if (!server.tools.length) tools.textContent = "—";
    rows.push([name, connection, server.credentials_in_app ? "Set in " + server.source : "—", tools, actions]);
  }
  for (const policy of state.unused_app_policy ?? []) {
    rows.push([policy.server, "Unused policy", "—",
      policy.tool + (policy.classification === "read" ? " (read-only)" : " (write denied)"), "—"]);
  }
  document.getElementById("server-list").replaceChildren(
    table(["Server", "Health", "Credential", "Tools", "Actions"], rows, "No downstream servers configured.")
  );
}

async function changeCredential(revision, payload) {
  if (busy) return;
  busy = true;
  message("Applying credential action…");
  try {
    const pending = request("/api/credentials", {revision, ...payload});
    delete payload.value;
    const result = await pending;
    await renderCredentials();
    message(result.message);
  } catch (error) {
    message(error.message);
  } finally {
    busy = false;
  }
}

function credentialForm(revision, payload, stores = []) {
  if (busy) return;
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
  dialog.onclose = () => dialog.replaceChildren();
  dialog.replaceChildren(form);
  dialog.showModal();
}

async function renderCredentials() {
  const data = await request("/api/credentials");
  const change = payload => changeCredential(data.revision, payload);
  const stores = new Map(data.stores.map(store => [store.alias, store]));
  const writable = data.stores.filter(store => store.writable && store.available);
  const storesTable = table(["Store", "Type", "Access", "Availability", "Actions"], data.stores.map(store => {
    const actions = node("div", undefined, "actions");
    if (store.writable && store.available) {
      actions.append(button("Add", () => credentialForm(data.revision, {action: "add", store: store.alias})));
    }
    if (store.managed) actions.append(node("span", "Manage in " + store.managed + "."));
    actions.append(button("Reload", () => change({action: "reload", store: store.alias})));
    return [store.alias, store.type, store.writable ? "Writable" : "Read-only",
      store.available ? "Available" : store.reason, actions];
  }), "No credential stores configured.");
  document.getElementById("credential-stores").replaceChildren(storesTable);
  const rows = data.credentials.map(row => {
    const target = {store: row.store, name: row.name, field: row.field};
    const actions = node("div", undefined, "actions");
    actions.append(button("Test", () => change({action: "test", ...target})));
    const store = stores.get(row.store);
    if (store?.writable && store.available) {
      actions.append(button("Rotate", () => credentialForm(data.revision, {action: "rotate", ...target})),
        button("Remove", () => {
          if (confirm("Remove " + row.name + "?")) change({action: "remove", ...target});
        }));
    }
    const uses = node("div");
    for (const use of row.uses) {
      const line = node("div", use.server + " · " + use.header);
      if (row.store === null && row.state !== "Unavailable" && writable.length) {
        line.append(button("Move", () => credentialForm(data.revision, {action: "move", ...use}, writable)));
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
  document.getElementById("credential-list").replaceChildren(
    table(["Credential", "Store", "Referencing servers", "Fingerprint", "Updated", "State", "Last test", "Actions"],
      rows, "No credentials found."));
}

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
  status.setAttribute("role", "status");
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
      if (env.value === value) status.textContent = error.message;
    }
  });
  const actions = node("div", undefined, "actions");
  actions.append(button("Remove header", () => row.remove()), status);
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
  editorTrigger = document.activeElement;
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
  document.getElementById("editor-title").textContent = previous ? "Edit " + previous : "Add downstream server";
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
    message(error instanceof SyntaxError ? "Check the JSON in Exposure or Arguments." : error.message, "editor-message");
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
      descriptor.append(node("span", tool.id || server.name + " / " + tool.name, "mono"));
      if (tool.id) {
        const details = node("details");
        details.append(node("summary", "Schema"),
          node("p", tool.description, "prose"),
          node("pre", JSON.stringify({input: tool.input_schema, output: tool.output_schema}, null, 2)));
        descriptor.append(details);
      }
      const toggle = button(tool.exposed ? "Hide" : "Expose", () => change({
        action: "exposure", name: server.name, tool: tool.name, exposed: !tool.exposed,
      }));
      toggle.setAttribute("aria-label", toggle.textContent + " " + tool.name);
      rows.push([descriptor, tool.classification || "Unknown", toggle]);
    }
  }
  document.getElementById("catalog").replaceChildren(
    table(["Capability", "Class", "Exposure"], rows, "No capabilities match.")
  );
}

function policySelect(label, options, value, payload) {
  const select = node("select");
  select.setAttribute("aria-label", label);
  for (const [key, text] of options) select.add(new Option(text, key));
  select.value = value;
  select.addEventListener("change", async () => {
    const denied = select.value === "inherit" ? null : select.value === "deny";
    if (!await change({...payload, action: "policy", deny_writes: denied})) select.value = value;
  });
  return select;
}

function renderPolicy() {
  const options = [["deny", "Deny"], ["allow", "Allow"]];
  const rows = [];
  for (const server of state.servers) {
    const denied = server.settings.deny_writes !== false;
    rows.push([server.name, "All writes", policySelect(server.name + " writes", options,
      denied ? "deny" : "allow", {name: server.name})]);
    for (const tool of server.tools) {
      const selected = server.settings.expose === "all" || server.settings.expose.includes(tool.name);
      if (!selected) continue;
      const override = server.settings.capabilities?.[tool.name]?.deny_writes;
      rows.push([server.name, capabilityName(tool.name), policySelect(server.name + " " + tool.name + " writes",
        [["inherit", "Inherit · " + (denied ? "deny" : "allow")], ...options],
        override === undefined ? "inherit" : override ? "deny" : "allow",
        {name: server.name, tool: tool.name})]);
    }
  }
  document.getElementById("policies").replaceChildren(
    table(["Server", "Scope", "Writes"], rows, "Add a server to configure write allowances.")
  );
  const limits = document.getElementById("limits");
  limits.replaceChildren(limitBlock("Global", null, state.limits.global, state.overrides));
  for (const server of state.servers) {
    limits.append(limitBlock(server.name, server.name, state.limits.servers[server.settings.namespace],
      server.settings.limits ?? {}));
  }
}

function limitBlock(title, name, effective, overrides) {
  const form = node("form", undefined, "limit-block");
  form.append(node("h3", title));
  const fields = {};
  const rows = Object.entries(effective).map(([key, limit]) => {
    const input = node("input");
    input.type = "number";
    input.min = "0";
    input.step = key.endsWith("timeout") || key.endsWith("deadline") ? "any" : "1";
    input.value = overrides[key] ?? "";
    input.placeholder = "Inherit";
    input.setAttribute("aria-label", title + " " + key + " override");
    fields[key] = input;
    input.classList.add("mono");
    return [node("code", key, "mono"), node("span", limit.value, "mono"), limit.source, input];
  });
  const actions = node("div", undefined, "actions");
  actions.append(node("button", "Save limits", "primary"));
  form.append(table(["Limit", "Effective", "Source", "Override"], rows, ""), actions);
  form.addEventListener("submit", event => {
    event.preventDefault();
    const values = Object.entries(fields).filter(([, field]) => field.value !== "");
    change({action: "limits", name, limits: Object.fromEntries(values.map(([key, field]) => [key, field.valueAsNumber]))});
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
const marks = {SUCCEEDED: ["✓", "ok"], FAILED: ["×", "error"], DENIED: ["⊘", "denied"], UNKNOWN: ["?", "warn"]};

function outcome(value) {
  const label = node("span");
  const runMarks = {SUCCESS: marks.SUCCEEDED, TIMED_OUT: ["◷", "warn"], CANCELLED: ["⊘", "muted"]};
  const [glyph, style] = marks[value] ?? runMarks[value] ?? ["·", "muted"];
  const mark = node("span", glyph, "glyph " + style);
  mark.setAttribute("aria-hidden", "true");
  label.append(mark, node("span", value));
  return label;
}

function monitorUrl(path, query) {
  return "/api/" + path + "?" + new URLSearchParams({epoch: monitorEpoch, ...query});
}

function sourceLink(ref) {
  const link = node("a", ref, "mono");
  link.href = monitorUrl("source", {ref});
  link.setAttribute("aria-label", "Open ledger record " + ref);
  link.target = "_blank";
  link.rel = "noopener";
  return link;
}

function sources(refs, label = "Ledger sources") {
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
  return seconds == null ? "—" : (seconds * 1000).toFixed(2) + " ms";
}

function timeLabel(seconds) {
  return new Date(seconds * 1000).toLocaleString();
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
  const label = node("span", undefined, "capability-name mono");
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
  data.append(node("summary", "Show raw data"),
    node("pre", JSON.stringify({recording, draft}, null, 2), "run-source"));
  const started = node("p", "Started ");
  started.append(localMinute(recording.started_at));
  const stopped = node("p", "Stopped ");
  stopped.append(localMinute(recording.closed_at));
  const script = node("pre", undefined, "run-source");
  script.append(node("code", draft.source));
  panel.replaceChildren(node("h3", recording.name), node("p", recording.goal), started, stopped,
    node("p", recording.incomplete ? "Incomplete" : recording.closed_at == null ? "In progress" : "Complete"),
    node("h4", "Recorded steps"), table(["Step", "Run", "Calls", "Draft"],
      recording.steps.map((step, index) => {
        const run = node("div", step.outcome);
        run.append(node("div", step.run_id, "mono prose"));
        return [index + 1, run, recordedCalls(step.calls),
          draft.dropped_steps.includes(index + 1) ? "Dropped" : "Kept"];
      }), "No recorded steps."),
    node("h4", "Candidate inputs"), table(["Name", "Values seen", "Steps"],
      draft.candidate_inputs.map(input => [
        input.name, input.values.map(value => JSON.stringify(value)).join(", "), input.steps.join(", "),
      ]), "No candidate inputs."),
    node("h4", "Worklet draft"), script,
    data, saveSourceForm(draft.source, {action: "propose_recording", recording: recording.id}, close));
  if (recording.notice) panel.insertBefore(node("p", recording.notice), data);
  if (recording.incomplete) panel.insertBefore(node("p",
    "Recording is incomplete. Missing runs " + recording.missing_runs.join(", ") + "."), data);
  panel.scrollIntoView({block: "nearest"});
}

function recordedCalls(calls) {
  if (!calls.length) return "No calls";
  const list = node("div");
  for (const call of calls) {
    const result = call.code && call.code !== call.outcome ? call.outcome + " · " + call.code : call.outcome;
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
      message(result.draft ? "" : "Recording started.", "monitor-message");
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
  controls.replaceChildren(button("Make a worklet", () => submit("record_selected", {
    refs: [...document.querySelectorAll("#run-feed .run-select:checked")]
      .map(input => input.closest(".run-row").dataset.ref),
    epoch: monitorEpoch,
  })));
  if (sessions.length) controls.append(choose, name, goal,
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
    controls.append(finished, button("Open recording", () => submit("read_recording", {
      recording: finished.value,
    })));
  }
}

function runCard(row, preview) {
  const run = row.record;
  const article = node("details", undefined, "run-row");
  article.dataset.ended = run.ended_at;
  article.dataset.ref = row.ref;
  const summary = node("summary");
  const fields = node("span", undefined, "run-fields");
  const sequence = run.actions.map(action => action.capability?.split(".").at(-1) ?? "—");
  const shortNames = sequence.join(" → ");
  const calls = node("span", shortNames || "No calls", shortNames ? "run-sequence mono" : "run-sequence");
  calls.title = shortNames;
  const firstLine = node("code", undefined, "source-preview");
  fields.append(node("time", timeLabel(run.ended_at)), outcome(run.outcome), calls,
    node("span", elapsed(run.ended_at - run.started_at), "mono"), node("span", run.run_id.slice(0, 8), "mono"), firstLine);
  const select = node("input", undefined, "run-select");
  select.type = "checkbox";
  select.setAttribute("aria-label", "Select run " + run.run_id.slice(0, 8));
  summary.append(fields, select);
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
    "Source was withheld because it appeared to contain a credential." : "No retained source for this run.";
  let previewExpiry;
  let sourceExpiry;
  function showPreview(value) {
    clearTimeout(previewExpiry);
    firstLine.textContent = value ? value.text : unavailable;
    if (value) previewExpiry = setTimeout(() => showPreview(null), value.remaining_seconds * 1000);
  }
  showPreview(preview);

  const deniedIndex = run.actions.findIndex(action => action.outcome === "DENIED");
  const denied = run.actions[deniedIndex];
  const deadline = (run.limit_hits ?? [run.limit_hit]).some(hit => hit?.name === "run_deadline");
  const reason = run.reason ?? (run.outcome === "TIMED_OUT" && deadline ? "Run deadline exceeded" :
    denied ? "Call " + (denied.call_id ?? deniedIndex + 1) + " denied" + (denied.reason === "WRITE_POLICY" ? " by write policy" : "") : null);
  const id = node("p", undefined, "run-id");
  const session = run.context_id && /^[a-f0-9]{32}$/.test(run.context_id)
    ? node("p", "Session " + run.context_id.slice(0, 8), "mono muted") : null;
  id.append(document.createTextNode("Run " + run.run_id + " · Ledger "), sourceLink(row.ref));
  article.append(summary, id);
  if (reason) article.append(node("p", reason, "run-reason"));
  if (run.notice) article.append(node("p", run.notice, "run-reason"));
  article.append(source, save);
  article.append(table(["Call", "Capability", "Outcome", "Duration", "Result size"],
    run.actions.map((action, index) => {
      const status = outcome(action.outcome);
      const code = action.code ??
        (run.actions.length === 1 && action.outcome === "FAILED" && run.reason === "TOOL_ERROR" ? run.reason : null);
      if (code && code !== action.outcome) status.append(node("div", code, "mono"));
      const messages = {
        DENIED: "Capability call denied.",
        DISPATCH_UNAVAILABLE: "Capability dispatch unavailable.",
        INVALID_ARGUMENTS: "Invalid capability arguments.",
        WORKLET_UNDECLARED: "Capability is missing from the worklet declaration.",
        TOOL_ERROR: "Capability tool reported an error.",
        OUTCOME_UNKNOWN: "Capability outcome unknown.",
        INVALID_RESULT: "Invalid capability response.",
        CALL_TIMEOUT: "Capability call timed out.",
        RESULT_TOO_LARGE: "Capability response too large.",
      };
      if (Object.hasOwn(messages, code)) status.append(node("div", messages[code], "prose"));
      if (action.reason && action.reason !== code) status.append(node("div", action.reason, "prose"));
      if (action.outcome === "UNKNOWN") status.append(node("div", "Check the downstream system.", "prose"));
      return [action.call_id ?? index + 1, capabilityName(action.capability), status,
        elapsed(action.duration_seconds), action.result_size_bytes == null ? "—" : action.result_size_bytes + " B"];
    }), "No recorded calls."));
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
      source.textContent = data.source?.text ?? unavailable;
      if (data.source) {
        sourceExpiry = setTimeout(() => {
          source.textContent = unavailable;
          save.replaceChildren();
        }, data.source.remaining_seconds * 1000);
        if (data.can_save) {
          const open = button("Save as " + workletLabel, () => {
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
        "No retained payloads for this run.";
    } catch (error) {
      if (version === requestVersion && article.open) source.textContent = error.message;
    }
  }
  article.addEventListener("toggle", loadCapture);
  feedSourceUpdates.set(row.ref, {
    update(value) {
      showPreview(value);
      if (article.open) loadCapture();
    },
    dispose() {
      ++requestVersion;
      clearTimeout(previewExpiry);
      clearTimeout(sourceExpiry);
    },
  });
  if (session) article.append(session);
  article.append(capture);
  return article;
}

function renderMonitoring(data, requestedPaused, force) {
  const reset = data.epoch !== monitorEpoch || data.feed_reset;
  const feed = document.getElementById("run-feed");
  if (data.feed_reset && (feed.contains(document.activeElement) || feed.querySelector("details[open]"))) return;
  if (reset) {
    for (const entry of feedSourceUpdates.values()) entry.dispose();
    feed.replaceChildren();
    feedStart = data.feed_start;
    feedCursor = feedStart;
    feedSourceUpdates.clear();
  }
  if (sourceRevision !== data.source_revision) {
    for (const [ref, entry] of feedSourceUpdates) entry.update(data.previews[ref]);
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
        if (inPeriod || card.open || card.contains(document.activeElement)) continue;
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
      feed.insertBefore(runCard(row, data.previews[row.ref]), existing);
    }
    if (!feed.childElementCount) {
      const empty = Object.keys(activeRunFilters).length ? "No runs match these filters." : "No recorded runs.";
      feed.append(node("p", empty, "prose muted empty-feed"));
    }
    feedCursor = data.cursor;
  }
  if (!reset && !force && (document.activeElement.closest("#monitor table, #health") ||
      document.querySelector("#health details[open], #capability-stats details[open], #server-history details[open]"))) return;
  const strip = data.health;
  const status = document.getElementById("health");
  const attention = node("div", undefined, "attention");
  attention.append(node("strong", "Needs attention"));
  if (!strip.attention.length && !data.health_record_error) attention.append(node("span", "None"));
  for (const item of strip.attention) {
    attention.append(sources(item.refs, item.label));
  }
  if (data.health_record_error) attention.append(node("span", "Some health records could not be written.", "warn"));
  status.replaceChildren(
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
  document.getElementById("capability-stats").replaceChildren(table(
    ["Capability", "Calls", ...Object.keys(marks), "p50", "p95", "Sources"],
    data.capabilities.map(stats => [capabilityName(stats.capability), stats.calls, ...Object.keys(marks)
      .map(key => node("span", rate(stats.rates[key]), "mono")),
      node("span", elapsed(stats.p50), "mono"), node("span", elapsed(stats.p95), "mono"), sources(stats.refs)]),
    "No named calls in this window."
  ));
  document.getElementById("server-history").replaceChildren(table(
    ["Server", "Connection history", "Reconnects", "Calls lost to drops"],
    Object.entries(data.servers).map(([name, server]) => {
      const history = node("details");
      history.append(node("summary", "Recorded health transitions"));
      history.addEventListener("toggle", () => {
        if (!history.open || history.childElementCount > 1) return;
        history.append(table(["Time", "Status", "Host", "Reason", "Source"],
          [...server.history].reverse().map(row => [timeLabel(row.record.at),
            row.record.status, node("span", row.record.host, "mono"), row.record.reason ?? "—", sourceLink(row.ref)]), ""));
      });
      const reconnects = node("div");
      reconnects.append(node("span", server.reconnects.length, "mono"));
      if (server.reconnects.length) reconnects.append(sources(server.reconnects));
      const drops = node("div");
      drops.append(node("span", server.drops.length, "mono"));
      if (server.drops.length) drops.append(sources([...new Set(server.drops.map(drop => drop.ref))]));
      return [name, history, reconnects, drops];
    }), "No recorded server history."
  ));
  const limits = data.limits.map(limit => [
    "Limit hit", node("code", limit.name, "mono"), limit.namespace ?? "Global", limit.value ?? "—", sourceLink(limit.ref),
  ]);
  const denials = data.denials.map(denial => [
    "Write denied", capabilityName(denial.capability), node("span", "Call " + denial.call, "mono"), "—", sourceLink(denial.ref),
  ]);
  document.getElementById("policy-history").replaceChildren(table(
    ["Event", "Limit or capability", "Scope", "Limit value", "Source"],
    [...limits, ...denials], "No recorded limit hits or write denials in this window."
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
  document.getElementById("capture-settings").replaceChildren(table(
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
        actions.append(retention, button(seconds ? "Update retention" : "Turn on", () => {
          if (minutes.reportValidity()) save(Math.round(60 * minutes.valueAsNumber));
        }));
        if (seconds) actions.append(button("Turn off and purge", () => save(0)));
        return actions;
      }
      return [server.name, controls("capture_source", server.source_seconds, 10080, "source"),
        controls("capture", server.seconds, 60, "payload")];
    }), "Add a server to configure capture."
  ));
}

function setNavCount(id, count) {
  const badge = document.getElementById(id);
  badge.textContent = count;
  badge.hidden = false;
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
  return counts.connected + " connected · " + (counts.exposed ?? 0) + " exposed capabilities" +
    (counts.not_used ? " · " + counts.not_used + " not used yet" : "") +
    (counts.not_running ? " · " + counts.not_running + " not running" : "");
}

function renderOverview(data) {
  monitorEpoch = data.epoch;
  const values = data.headlines;
  setNavCount("attention-count", data.attention.length);
  setNavCount("server-count", values.total);
  const metrics = [
    ["Server health", serverHealthSummary(values), {scope: "connected"}],
    ["Runs today", values.runs, {period: "today"}, values.success_rate == null ? "No completed runs today" :
      (values.success_rate * 100).toFixed(1) + "% succeeded"],
    ["Writes denied today", values.writes_denied, {period: "today", outcome: "WRITE_DENIED"}],
    ["Worklets waiting for review", values.worklets_waiting, {scope: "review"}],
  ];
  document.getElementById("headlines").replaceChildren(...metrics.map(([label, value, filters, detail]) => {
    const card = node("div");
    const number = node("dd", filters ? undefined : value, "metric-value");
    if (filters) number.append(runLink(value, filters, label + ": " + value));
    card.append(node("dt", label), number);
    if (detail) {
      const breakdown = node("dd", undefined, "muted");
      if (values.success_rate == null) breakdown.textContent = detail;
      else breakdown.append(runLink(detail, {period: "today", outcome: "SUCCESS"}));
      card.append(breakdown);
    }
    return card;
  }));

  const list = node("ul", undefined, "needs-list");
  for (const item of data.attention) {
    const count = item.refs?.length;
    const runs = count === 1 ? "run" : "runs";
    const [sentence, filters] = {
      server: [item.name + " is down.", {server: item.name}],
      credential: [item.name + " · " + item.state + " · " + (item.servers ?? []).join(", "),
        {}],
      mcpxy: ["MCPxy pairing has not been checked live.", {server: "mcpxy-pairing"}],
      worklet: [item.name + " is waiting for review.", {worklet: item.name}],
      writes: [values.writes_denied + (values.writes_denied === 1 ?
        " write was denied today." : " writes were denied today."), {period: "today", outcome: "WRITE_DENIED"}],
      failure: [count + " " + runs + " had failures in the last hour.", {period: "hour", outcome: "FAILED"}],
      unknown: [count + " " + runs + " had unknown outcomes in the last hour.", {period: "hour", outcome: "UNKNOWN"}],
    }[item.kind];
    const row = node("li");
    row.append(node("p", sentence));
    if (item.kind === "worklet") row.append(node("span", "Worklet status: " + item.state, "muted"));
    const links = node("div", undefined, "actions");
    if (item.kind === "credential") {
      for (const server of item.servers) links.append(runLink("Runs for " + server, {server}));
    } else {
      links.append(runLink("View runs", filters, "View runs. " + sentence));
    }
    row.append(links);
    list.append(row);
  }
  document.getElementById("needs-you").replaceChildren(data.attention.length ? list :
    emptyState("Nothing needs your attention.", "muted"));
  document.getElementById("overview-servers").replaceChildren(table(
    ["Server", "Transport and target", "Health", "Tools"],
    data.servers.map(server => {
      if (server.source) return [server.name, server.source,
        health(server.health, undefined, server.last_seen),
        ["not_used", "not_running"].includes(server.health) ? "—" : server.tools];
      const target = node("div", server.transport === "http" ? "HTTP" : "Stdio");
      target.append(node("div", server.target, "mono"));
      return [server.name, target, health(server.health), server.tools];
    }), "No downstream servers configured."
  ));
  document.getElementById("overview-runs").replaceChildren(table(
    ["Time", "Outcome", "Capability sequence", "Duration"],
    data.last_runs.map(run => [
      run.run_id ? runLink(timeLabel(run.ended_at), {q: run.run_id}, "View run " + run.run_id) :
        node("time", timeLabel(run.ended_at), "mono"),
      outcome(run.outcome),
      run.capabilities.length ? node("span", run.capabilities.map(id => id ?? "—").join(" → "), "mono") : "No calls",
      node("span", elapsed(run.duration), "mono"),
    ]), "No recorded runs."
  ));
}

let overviewSnapshot;
async function refreshOverview() {
  const data = await request("/api/overview");
  const snapshot = JSON.stringify(data);
  message("");
  if (snapshot === overviewSnapshot || document.querySelector("#needs-you details[open]") ||
      document.activeElement.closest("#overview")) return;
  renderOverview(data);
  overviewSnapshot = snapshot;
}

async function renderWorklets() {
  const {worklets} = await request("/api/worklets");
  const panel = document.getElementById("worklets");
  panel.replaceChildren();
  const labels = {runnable: "Approved", pending: "Pending", unapproved: "Unapproved", stale: "Stale",
    rejected: "Rejected", retired: "Retired"};
  const waiting = new Set(["pending", "unapproved", "stale"]);
  const counts = Object.fromEntries(Object.keys(labels).map(status => [status, 0]));
  for (const worklet of worklets) counts[worklet.state]++;
  const needsReview = worklets.filter(worklet => waiting.has(worklet.state)).length;
  const strip = document.getElementById("health");
  strip.setAttribute("aria-label", titles.worklets + " summary");
  strip.replaceChildren(...Object.entries(labels).map(([status, title]) =>
    node("span", title + " " + counts[status])));
  if (needsReview) strip.append(node("strong", "Needs review " + needsReview, "warn"));
  const queue = node("section");
  queue.append(node("h2", "Review queue"));
  if (!needsReview) queue.append(node("p", "No worklets waiting for review.", "muted"));
  const library = node("section");
  library.append(node("h2", "Library"));
  if (worklets.length === needsReview) library.append(node("p", "No worklets in the library.", "muted"));
  panel.append(queue, library);
  let linkedReview;
  for (const worklet of worklets) {
    const detail = node("details", undefined, "worklet-row");
    detail.id = "worklet-" + worklet.name;
    const inQueue = waiting.has(worklet.state);
    if ("#" + detail.id === window.location.hash) {
      detail.open = true;
      linkedReview = detail;
    }
    const summary = node("summary");
    const fields = node("span", undefined, "worklet-fields");
    fields.append(node("strong", worklet.name),
      node("span", labels[worklet.state], worklet.state === "runnable" ? "ok" : "warn"));
    if (worklet.reason) fields.append(node("span", worklet.reason, "prose muted wide"));
    if (worklet.description) fields.append(node("span", worklet.description, "prose wide"));
    if (inQueue && worklet.revision) {
      const proposal = worklet.proposal;
      const sourceRun = proposal?.source_run;
      const proposed = node("span", proposal ?
        "Proposed by " + proposal.proposed_by + " on " : "Proposal details unavailable.", "wide muted");
      if (proposal) proposed.append(localMinute(proposal.proposed_at));
      fields.append(proposed);
      const capabilities = Object.entries(worklet.capabilities).map(([id, record]) => {
        const classification = worklet.current_capabilities[id]?.class ?? (record.class + ", unavailable");
        return id + " (" + classification + ")";
      });
      fields.append(node("span", capabilities.length ? capabilities.join(" · ") : "No capability calls.", "wide mono"));
      const origin = node("span", sourceRun ? "Source run " + sourceRun.outcome + " · " : proposal?.recording ?
        "Recording " + proposal.recording : "No source run recorded.", "wide muted");
      if (sourceRun) origin.append(localMinute(sourceRun.ended_at),
        " · " + elapsed(Math.max(0, sourceRun.ended_at - sourceRun.started_at)));
      fields.append(origin);
    }
    if (!inQueue) {
      const {runs, success_rate, last_run, average_duration} = worklet.stats;
      const lastRun = node("span", "Last run ");
      lastRun.append(localMinute(last_run));
      fields.append(node("span", runs + (runs === 1 ? " run" : " runs") + " · " +
        (success_rate == null ? "Success rate —" : (success_rate * 100).toFixed(1) + "% succeeded")),
      lastRun, node("span", "Average duration " + (average_duration == null ? "—" : elapsed(average_duration))));
    }
    summary.append(fields);
    detail.append(summary);
    if (worklet.revision) {
      const review = Array.isArray(worklet.reviews) ? worklet.reviews.at(-1) : null;
      if (review?.action) {
        const {action, operator, revision, at} = review;
        const reviewed = node("p", "Last review action " + action + " by " + operator + " on ");
        reviewed.append(localMinute(at));
        detail.append(reviewed,
          node("p", "Reviewed revision " + revision, "mono prose"));
      } else if (worklet.approval) {
        const approved = node("p", "Approval recorded by " + worklet.approval.approved_by + " on ");
        approved.append(localMinute(worklet.approval.approved_at));
        detail.append(approved);
      }
      detail.append(node("h3", "Source"), node("pre", worklet.source, "run-source"));
      if (worklet.proposal?.proposer_note) {
        detail.append(node("h3", "Proposer's note"), node("p", worklet.proposal.proposer_note, "prose"));
      }
      if (worklet.missing_recording_runs?.length) {
        detail.append(node("p", "Recording is incomplete. Missing runs " +
          worklet.missing_recording_runs.join(", ") + "."));
      }
      if (worklet.recording_steps) {
        detail.append(node("h3", "Recorded steps"), table(
          ["Step", "Run", "Calls", "Proposed source"],
          worklet.recording_steps.map(step => [
            String(step.number), step.outcome,
            recordedCalls(step.calls),
            step.dropped ? "Dropped" : "Referenced",
          ]), "No recorded steps."));
      }
      if (worklet.recording_message) {
        detail.append(node("p", worklet.recording_message));
      }
      detail.append(node("h3", "Input schema"), node("pre", JSON.stringify(worklet.input_schema, null, 2), "run-source"));
      detail.append(node("h3", "Capabilities"), table(["Capability", "Recorded class", "Current class"],
        Object.entries(worklet.capabilities).map(([id, record]) =>
          [capabilityName(id), record.class, worklet.current_capabilities[id]?.class || "Unavailable"]), "No capability calls."));
      if (worklet.diff) detail.append(node("h3", "Changes since approval"), node("pre", worklet.diff, "run-source"));
      if (inQueue) detail.append(node("p",
        "Approving lets any agent run this worklet by name under the same sandbox, budgets, and write policy.",
        "prose"));
      const actions = node("div", undefined, "actions");
      const operator = node("input");
      operator.required = true;
      operator.maxLength = 200;
      const label = node("label", "Operator label");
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
        const approve = button("Approve", () => update("approve_worklet"), "primary");
        approve.disabled = Object.values(worklet.current_capabilities).includes(null);
        actions.append(approve, button("Reject", () => update("reject_worklet")));
      } else if (worklet.state === "runnable") {
        actions.append(button("Retire", () => update("retire_worklet")));
      } else {
        actions.append(button("Restore to review", () => update("restore_worklet")));
      }
      detail.append(actions);
    }
    (inQueue ? queue : library).append(detail);
  }
  linkedReview?.scrollIntoView();
}

document.querySelector('[data-target="worklets"]').textContent = titles.worklets;
document.getElementById("title").textContent = titles[page];
document.title = titles[page] + " · Wyrit";
document.getElementById(page).hidden = false;
const configPage = ["servers", "capabilities", "policy"].includes(page);
if (page === "capabilities" || page === "policy") {
  document.getElementById("capabilities").hidden = false;
  document.getElementById("policy").hidden = false;
}
document.getElementById("health").hidden = !(configPage || page === "worklets" || page === "monitor");
document.getElementById("reload").hidden = !configPage;
document.querySelector('[data-target="' + (page === "policy" ? "capabilities" : page) + '"]')
  .setAttribute("aria-current", "page");
theme.value = localStorage.getItem("wyrit-theme") || "system";
document.documentElement.dataset.theme = theme.value;
theme.addEventListener("change", () => {
  localStorage.setItem("wyrit-theme", theme.value);
  document.documentElement.dataset.theme = theme.value;
});
document.getElementById("reload").addEventListener("click", () => change({action: "reload"}));
document.getElementById("refresh-mcpxy").addEventListener("click", () => {
  if (!busy) renderMCPxy().catch(error => message(error.message));
});

document.getElementById("refresh-credentials").addEventListener("click", () => {
  if (!busy) renderCredentials().catch(error => message(error.message));
});
document.getElementById("add").addEventListener("click", () => openEditor());
document.getElementById("cancel").addEventListener("click", () => {
  editor.hidden = true;
  editorTrigger?.focus();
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
  event.currentTarget.textContent = feedPaused ? "Resume feed" : "Pause feed";
  if (!feedPaused) refreshMonitoring(true);
});
refresh().catch(error => message(error.message));
setInterval(async () => {
  if (page === "monitor") return refreshMonitoring();
  if (page === "overview") {
    if (!document.hidden) await refreshOverview().catch(() => {});
    return;
  }
  if (!configPage) return;
  if (busy || !editor.hidden || document.hidden || document.activeElement.closest("table")) return;
  try {
    const next = await request("/api/state");
    if (busy || !editor.hidden || next.revision !== state.revision) return;
    if (JSON.stringify(next.servers) === JSON.stringify(state.servers)
        && JSON.stringify(next.app_servers) === JSON.stringify(state.app_servers)
        && JSON.stringify(next.unused_app_policy) === JSON.stringify(state.unused_app_policy)) return;
    state = next;
    setNavCount("server-count", state.servers.length + (state.app_servers?.length ?? 0));
    renderHealth();
    if (page === "servers") renderServers();
    if (page === "capabilities") renderCatalog();
  } catch {
    // Keep the current view available when a background health check fails.
  }
}, 5000);
