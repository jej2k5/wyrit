// Exercise the shipped console script without browser or socket dependencies.
const assert = require("node:assert/strict");
const fs = require("node:fs");
const readline = require("node:readline");
const vm = require("node:vm");

class Element {
  constructor(tag) {
    Object.assign(this, {tag, children: [], dataset: {}, attributes: {}, listeners: {}});
  }
  append(...children) {
    for (const child of children) this.insertBefore(child, null);
  }
  insertBefore(child, before) {
    if (child instanceof Element) child.parent = this;
    this.children.splice(before == null ? this.children.length : this.children.indexOf(before), 0, child);
  }
  replaceChildren(...children) { this.children = []; this.append(...children); }
  set textContent(text) { this.replaceChildren(String(text)); }
  get textContent() { return this.children.map(child => child.textContent ?? child).join(""); }
  get lastChild() { return this.children.at(-1); }
  get parentElement() { return this.parent; }
  focus() { this.closest("document").activeElement = this; }
  showModal() { this.open = true; }
  close() { this.open = false; this.onclose?.(); }
  remove() { this.parent.children = this.parent.children.filter(child => child !== this); }
  getAttribute(name) { return this.attributes[name] ?? null; }
  get childElementCount() { return this.children.filter(child => child instanceof Element).length; }
  get lastElementChild() { return this.children.filter(child => child instanceof Element).at(-1); }
  prepend(...children) { for (const child of children.reverse()) this.insertBefore(child, this.children[0] ?? null); }
  get classList() {
    return {add: (...names) => { this.className = [this.className, ...names].filter(Boolean).join(" "); }};
  }
  get firstElementChild() { return this.children.find(child => child instanceof Element); }
  get value() { return this.selectedValue ?? this.querySelector("option")?.value ?? ""; }
  set value(value) { this.selectedValue = value; }
  get elements() {
    return Object.fromEntries(this.querySelectorAll("[name]").map(input => [input.name, input]));
  }
  setAttribute(name, value) {
    this.attributes[name] = value;
    if (name.startsWith("data-")) this.dataset[name.slice(5)] = value;
    if (name === "class") this.className = value;
    if (["id", "name", "content", "value", "type"].includes(name)) this[name] = value;
    if (name === "hidden") this.hidden = true;
    if (name === "required") this.required = true;
  }
  matches(selector) {
    if (selector.startsWith("#")) return this.id === selector.slice(1);
    if (selector.startsWith(".")) return this.className?.split(" ").includes(selector.slice(1));
    const tag = selector.match(/^[a-z]+/)?.[0];
    if (tag && this.tag !== tag) return false;
    return [...selector.matchAll(/\[([\w-]+)(?:="([^"]*)")?\]/g)].every(([, name, value]) => {
      const key = name.startsWith("data-") ? name.slice(5).replace(/-([a-z])/g, (_, char) => char.toUpperCase()) : null;
      const actual = (key && this.dataset[key]) || this.attributes[name] || this[name];
      return value === undefined ? actual !== undefined : actual === value;
    });
  }
  closest(selectors) {
    if (selectors.split(", ").some(selector => this.matches(selector))) return this;
    return this.parent?.closest(selectors);
  }
  *descendants(visible = false) {
    if (visible && (this.hidden || this.tag === "head" || (this.tag === "dialog" && !this.open))) return;
    yield this;
    for (const child of this.children) {
      if (!(child instanceof Element)) continue;
      if (visible && this.tag === "details" && !this.open && child !== this.firstElementChild) continue;
      yield* child.descendants(visible);
    }
  }
  querySelectorAll(selector) {
    const parts = selector.split(" ").filter(part => part !== ">");
    const target = parts.pop();
    return [...this.descendants()].slice(1).filter(element =>
      element.matches(target) && parts.every(part => element.parent?.closest(part)));
  }
  querySelector(selector) { return this.querySelectorAll(selector)[0]; }
  contains(target) { return [...this.descendants()].includes(target); }
  addEventListener(type, listener) { this.listeners[type] = listener; }
  createTHead() { return this.add("thead"); }
  createTBody() { return this.add("tbody"); }
  insertRow() { return this.add("tr"); }
  insertCell() { return this.add("td"); }
  add(tag) {
    const child = new Element(tag);
    this.append(child);
    return child;
  }
  scrollIntoView() {}
  reportValidity() { return !this.required || Boolean(this.value); }

  async click() {
    assert(!this.closest("button")?.disabled, "Click target is disabled");
    const event = {target: this, preventDefault() { this.defaultPrevented = true; }};
    const radio = this.closest('input');
    if (radio?.type === "radio") {
      for (const input of this.closest("dialog").querySelectorAll("input")) {
        if (input.name === radio.name) input.checked = input === radio;
      }
      await radio.listeners.change?.();
    }
    const summary = this.closest("summary");
    const details = this.closest("details");
    const wasOpen = details?.open;
    let handled = radio?.type === "radio";
    for (let current = this; current; current = current.parent) {
      if (current.listeners.click) {
        handled = true;
        await current.listeners.click(event);
      }
    }
    if (summary?.parent === details && details && !event.defaultPrevented) {
      handled = true;
      details.open = !details.open;
    }
    if (details?.open !== wasOpen) await details.listeners.toggle?.();
    assert(handled, "Click target has no click action");
  }
}

function parsePage(html) {
  const document = new Element("document");
  let parent = document;
  for (const [text] of html.matchAll(/<[^>]+>|[^<]+/g)) {
    const tag = text.match(/^<(\/?)([a-z][\w-]*)([^>]*)>$/);
    if (tag) {
      const [, closing, name, attributes] = tag;
      if (closing) {
        assert.equal(parent.tag, name);
        parent = parent.parent;
      } else {
        const element = parent.add(name);
        for (const [, key, value] of attributes.matchAll(/([\w-]+)(?:="([^"]*)")?/g)) {
          element.setAttribute(key, value ?? "");
        }
        if (!["meta", "input", "br", "wbr", "link"].includes(name)) parent = element;
      }
    } else if (!text.startsWith("<!")) {
      parent.append(text);
    }
  }
  document.body = document.querySelector("body");
  document.activeElement = document.body;
  document.documentElement = document.querySelector("html");
  document.createElement = tag => new Element(tag);
  document.createElementNS = (_, tag) => new Element(tag);
  document.createTextNode = text => String(text);
  document.getElementById = id => document.querySelector("#" + id);
  return document;
}

const base = "http://127.0.0.1:4790";
const input = readline.createInterface({input: process.stdin});
const lines = input[Symbol.asyncIterator]();
async function request(path, body, headers) {
  process.stdout.write(JSON.stringify({path, body, headers}) + "\n");
  const line = await lines.next();
  assert(!line.done, "Missing demo response");
  return JSON.parse(line.value);
}

async function open(path) {
  const location = new URL(path, base);
  const html = await request(location.pathname + location.search);
  const script = html.match(/<script[^>]*>([\s\S]*?)<\/script>/)[1];
  const document = parsePage(html.replace(/<(style|script)\b[^>]*>[\s\S]*?<\/\1>/g, ""));
  let latestRequest;
  const fetch = (url, options) => {
    const headers = Object.fromEntries(Object.entries(options?.headers ?? {})
      .map(([name, value]) => [name.toLowerCase(), value]));
    latestRequest = request(url, options?.body && JSON.parse(options.body), {...headers, origin: location.origin})
      .then(data => ({ok: true, json: async () => data}));
    return latestRequest;
  };
  vm.runInNewContext(script, {
    document, window: {location}, location, fetch, URLSearchParams, Node: Element, Event,
    Option: class extends Element {
      constructor(text, value) { super("option"); this.textContent = text; this.value = value; }
    },
    localStorage: {getItem() { throw new Error("Storage blocked"); }},
    setTimeout() {}, clearTimeout() {}, setInterval() {},
  });
  let settled;
  while (latestRequest !== settled) {
    settled = latestRequest;
    await settled;
    await new Promise(resolve => setImmediate(resolve));
  }
  for (const id of ["message", "monitor-message"]) {
    const message = document.getElementById(id);
    assert(message.hidden, path + ": " + message.textContent);
  }
  return document;
}

function findText(document, expected, exact = false) {
  for (const element of document.descendants(true)) {
    const text = element.children.filter(child => !(child instanceof Element)).join("")
      .trim().replace(/\s+/g, " ");
    if (exact ? text === expected : text.includes(expected)) return element;
  }
}

async function run() {
  const oldWords = /\b(?:Downstream servers|Namespace|Transport|Stdio|Streamable HTTP|Exposure|Capabilities and policy|Inherit · deny|run_deadline|call_timeout|max_calls|max_output_bytes|SUCCESS|SUCCEEDED|FAILED|DENIED|UNKNOWN|P50|P95|Ledger sources|Upstream slug|HTTPS base URL|Proxy credential name|Operator label|Reload file|Refresh page|Refresh discovery)\b/;
  for (const path of ["/", "/servers", "/credentials", "/capabilities", "/worklets", "/runs", "/mcpxy"]) {
    const document = await open(path);
    const visible = [...document.descendants(true)];
    const text = visible.flatMap(element => element.children.filter(child => !(child instanceof Element))).join("\n");
    assert(!oldWords.test(text), path + " renders an old label: " + text.match(oldWords)?.[0]);
    assert(!/\b[a-f0-9]{64}\b/i.test(text), path + " renders a full hash");
    assert(visible.every(element => element.attributes.style === undefined), path + " has an inline style");
    if (path === "/runs") {
      assert(findText(document, "Calls with an unknown outcome in the last hour (1)", true));
      assert(findText(document, "Runs that hit the time limit (1)", true));
      const capture = document.getElementById("capture-settings");
      const controls = capture.querySelectorAll("button");
      assert.deepEqual(new Set(controls.map(button => button.textContent)),
        new Set(["Turn on", "Update retention", "Turn off and purge"]));
      const names = controls.map(button => button.getAttribute("aria-label"));
      assert(names.every(Boolean));
      assert.equal(new Set(names).size, names.length);
    }
    if (path === "/mcpxy") {
      assert(document.getElementById("refresh-mcpxy").disabled);
      assert(!document.getElementById("refresh-mcpxy-reason").hidden);
    }
    if (path === "/capabilities") {
      const toggles = visible.filter(element => ["Hide", "Show"].includes(element.textContent) && element.tag === "button");
      assert(toggles.length);
      const names = toggles.map(element => element.attributes["aria-label"]);
      assert.equal(new Set(names).size, names.length);
      for (const element of toggles) {
        assert(element.attributes["aria-label"].startsWith(element.textContent + " "));
      }
    }
  }
  for (const filename of process.argv.slice(2)) {
    const scenario = JSON.parse(fs.readFileSync(filename, "utf8"));
    let document;
    for (const step of scenario.steps) {
      try {
        assert.equal(["open", "type", "click"].filter(action => action in step).length, 1);
        if (step.open) {
          document = await open(step.open);
        } else if (step.type) {
          assert(step.type.target.startsWith("css:"));
          const target = document.querySelector(step.type.target.slice(4));
          assert(target?.tag === "input" && [...document.descendants(true)].includes(target));
          target.value = step.type.text;
          target.listeners.input?.({target});
        } else {
          assert(!findText(document, step.expect), "Expected text was already visible");
          // Like buildctl's recorder: "css:<selector>" clicks the first match, anything else is exact visible text.
          const target = step.click.startsWith("css:") ? document.querySelector(step.click.slice(4)) :
            findText(document, step.click, true);
          assert(target && [...document.descendants(true)].includes(target), "Click target was not visible");
          await target.click();
        }
        assert(findText(document, step.expect), "Expected visible text: " + step.expect + ". " + document.getElementById("message").textContent);
      } catch (error) {
        throw new Error(filename + " / " + step.name, {cause: error});
      }
    }
  }
}

const deadline = setTimeout(() => {
  console.error("Timed out checking demo scenarios");
  process.exit(1);
}, 15000);
run().catch(error => {
  console.error(error);
  process.exitCode = 1;
}).finally(() => {
  clearTimeout(deadline);
  input.close();
});
