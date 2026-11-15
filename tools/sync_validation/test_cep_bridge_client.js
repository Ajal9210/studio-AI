const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");
const path = require("node:path");

const source = fs.readFileSync(
  path.join(__dirname, "..", "..", "premiere-extension", "main.js"),
  "utf8"
);

function createHarness(command) {
  const elements = new Map();
  const requests = [];
  const hostCalls = [];
  const storage = new Map();
  let intervalCallback = null;

  function element(id) {
    if (!elements.has(id)) {
      elements.set(id, {
        id, value: id === "token" ? "test-token" : "",
        textContent: "", hidden: id === "pending",
        disabled: id === "disconnect", handlers: {},
        addEventListener(event, callback) { this.handlers[event] = callback; }
      });
    }
    return elements.get(id);
  }

  const document = { getElementById: element };
  const window = {
    localStorage: {
      getItem(key) { return storage.get(key) ?? null; },
      setItem(key, value) { storage.set(key, value); },
      removeItem(key) { storage.delete(key); }
    },
    setInterval(callback) { intervalCallback = callback; return 1; },
    clearInterval() {}
  };

  async function fetch(url, options = {}) {
    requests.push({ url, options });
    let payload = {};
    if (url.endsWith("/health")) payload = { service: "Studio AI Bridge" };
    else if (url.endsWith("/pending")) payload = { commands: command ? [command] : [] };
    else if (url.endsWith("/next")) payload = { command: null };
    return { ok: true, status: 200, json: async () => payload };
  }

  const context = {
    document, window, fetch, console,
    setInterval: window.setInterval, clearInterval: window.clearInterval,
    CSInterface: function () {
      this.evalScript = (jsx, callback) => {
        hostCalls.push(jsx);
        callback("OK: synthetic host accepted request");
      };
    }
  };
  vm.runInNewContext(source, context, { filename: "premiere-extension/main.js" });

  async function flush() {
    for (let i = 0; i < 8; i++) await new Promise(resolve => setImmediate(resolve));
  }
  return { element, requests, hostCalls, flush, connect: async () => {
    element("connect").handlers.click();
    await flush();
  }, clickImport: async () => {
    element("confirm").handlers.click();
    await flush();
  }, get intervalCallback() { return intervalCallback; } };
}

const validCommand = () => ({
  id: "command-001",
  action: "import_xml",
  path: "C:\\StudioAI\\OUTPUT\\timeline.xml",
  user_confirmed: true,
  confirmation_required: false,
  receipt_id: "a".repeat(32)
});

test("rejects raw or unconfirmed import commands before showing import UI", async () => {
  const invalid = [
    { ...validCommand(), user_confirmed: false },
    { ...validCommand(), confirmation_required: true },
    { ...validCommand(), receipt_id: "" },
    { ...validCommand(), receipt_id: "../outside" },
    { ...validCommand(), action: "run_script" },
    { ...validCommand(), path: "" }
  ];
  for (const command of invalid) {
    const app = createHarness(command);
    await app.connect();
    assert.equal(app.element("pending").hidden, true);
    assert.match(app.element("status").textContent, /Blocked/);
    assert.equal(app.hostCalls.length, 0);
  }
});

test("valid receipt is displayed and import runs only after final click", async () => {
  const command = validCommand();
  const app = createHarness(command);
  await app.connect();

  assert.equal(app.element("pending").hidden, false);
  assert.match(app.element("pendingText").textContent, new RegExp(command.receipt_id));
  assert.equal(app.hostCalls.length, 0, "connecting must not invoke Premiere host");

  await app.clickImport();
  assert.equal(app.hostCalls.length, 1);
  assert.match(app.hostCalls[0], /^importFcpXml\(/);
  const resultPost = app.requests.find(item => item.url.endsWith("/result/" + command.id));
  assert.ok(resultPost, "host result must be sent to Bridge");
  assert.equal(JSON.parse(resultPost.options.body).ok, true);
});

test("does not expose an import surface for missing command", async () => {
  const app = createHarness(null);
  await app.connect();
  assert.equal(app.element("pending").hidden, true);
  assert.equal(app.hostCalls.length, 0);
});
