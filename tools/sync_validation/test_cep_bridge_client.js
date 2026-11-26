const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");
const path = require("node:path");

const source = fs.readFileSync(
  path.join(__dirname, "..", "..", "premiere-extension", "main.js"),
  "utf8"
);

function createHarness(command, sharedStorage = new Map(), snapshotOverrides = {}) {
  const elements = new Map();
  const requests = [];
  const hostCalls = [];
  const storage = sharedStorage;
  const intervalCallbacks = [];

  function element(id) {
    if (!elements.has(id)) {
      elements.set(id, {
        id, value: id === "token" ? "t".repeat(40) : "",
        textContent: "", hidden: id === "pending" || id === "runQc",
        disabled: id === "disconnect" || id === "saveVersion" || id === "inspectProject", handlers: {},
        addEventListener(event, callback) { this.handlers[event] = callback; },
        click() { if (this.handlers.click) this.handlers.click(); }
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
    setInterval(callback) { intervalCallbacks.push(callback); return intervalCallbacks.length; },
    clearInterval() {}
  };

  async function fetch(url, options = {}) {
    requests.push({ url, options });
    let payload = {};
    if (url.endsWith("/health")) payload = { service: "Studio AI Bridge" };
    else if (url.indexOf("/authorize/") >= 0) payload = {
      authorized: true, xml_sha256: command ? command.xml_sha256 : "b".repeat(64)
    };
    else if (url.endsWith("/pending")) payload = { commands: command ? [command] : [] };
    else if (url.endsWith("/inspect")) payload = { inspection: { status: "stored_locally", sequence_name: "Synthetic", clip_count: 1 } };
    else if (url.endsWith("/version")) payload = { version: { status: "accepted", sequence_name: "Synthetic", clip_count: 1 } };
    else if (url.endsWith("/next")) payload = { command: null };
    return { ok: true, status: 200, json: async () => payload };
  }

  const context = {
    document, window, fetch, console,
    setInterval: window.setInterval, clearInterval: window.clearInterval,
    CSInterface: function () {
      this.evalScript = (jsx, callback) => {
        hostCalls.push(jsx);
        if (jsx === "inspectActiveSequence()") {
          callback(JSON.stringify(Object.assign({
            schema: "studio-ai-premiere-sequence-snapshot/1",
            status: "read",
            read_only: true,
            project_modified: false,
            source_media_modified: false,
            project: { path: "C:\\Synthetic\\project.prproj", name: "Synthetic" },
            sequence: {
              name: "Synthetic", sequence_id: "seq-1", timebase_ticks: "8467200000",
              fps_estimate: 30, frame_width: "1920", frame_height: "1080"
            },
            video_tracks: [{ index: 0, clip_count: 1, clips: [{
              name: "clip", start_seconds: 0, end_seconds: 1, in_seconds: 0,
              out_seconds: 1, media_name: "synthetic.mp4", media_path: "C:\\\\Synthetic\\\\synthetic.mp4"
            }]}],
            audio_tracks: []
          }, snapshotOverrides)));
        } else {
          callback("OK: synthetic host accepted request");
        }
      };
    }
  };
  vm.runInNewContext(source, context, { filename: "premiere-extension/main.js" });

  async function flush() {
    for (let i = 0; i < 8; i++) await new Promise(resolve => setImmediate(resolve));
  }
  return { element, requests, hostCalls, storage, flush, connect: async () => {
    element("connect").handlers.click();
    await flush();
  }, clickImport: async () => {
    element("confirm").handlers.click();
    await flush();
  }, clickQc: async () => {
    element("runQc").handlers.click();
    await flush();
  }, clickInspect: async () => {
    element("inspectProject").handlers.click();
    await flush();
  }, clickVersion: async () => {
    element("saveVersion").handlers.click();
    await flush();
  }, get intervalCallbacks() { return intervalCallbacks; } };
}

function importCalls(app) {
  return app.hostCalls.filter(jsx => jsx.indexOf("importFcpXml(") === 0);
}

const validCommand = () => ({
  id: "command-001",
  action: "import_xml",
  path: "C:\\StudioAI\\OUTPUT\\timeline.xml",
  user_confirmed: true,
  confirmation_required: false,
  receipt_id: "a".repeat(32),
  xml_sha256: "b".repeat(64)
});

test("rejects raw or unconfirmed import commands before showing import UI", async () => {
  const invalid = [
    { ...validCommand(), user_confirmed: false },
    { ...validCommand(), confirmation_required: true },
    { ...validCommand(), receipt_id: "" },
    { ...validCommand(), xml_sha256: "bad" },
    { ...validCommand(), receipt_id: "../outside" },
    { ...validCommand(), action: "run_script" },
    { ...validCommand(), path: "" }
  ];
  for (const command of invalid) {
    const app = createHarness(command);
    await app.connect();
    assert.equal(app.element("pending").hidden, true);
    assert.match(app.element("status").textContent, /Blocked/);
    assert.equal(importCalls(app).length, 0);
  }
});

test("valid receipt is displayed and import runs only after final click", async () => {
  const command = validCommand();
  const app = createHarness(command);
  await app.connect();

  assert.equal(app.element("pending").hidden, false);
  assert.match(app.element("pendingText").textContent, new RegExp(command.receipt_id));
  assert.equal(importCalls(app).length, 0, "connecting must not import XML into Premiere");

  await app.clickImport();
  assert.equal(importCalls(app).length, 1);
  assert.match(importCalls(app)[0], /^importFcpXml\(/);
  const authorization = app.requests.find(item => item.url.endsWith("/authorize/" + command.id));
  assert.ok(authorization, "Bridge must revalidate the queued XML immediately before import");
  const resultPost = app.requests.find(item => item.url.endsWith("/result/" + command.id));
  assert.ok(resultPost, "host result must be sent to Bridge");
  assert.equal(JSON.parse(resultPost.options.body).ok, true);
});

test("saves pairing and reconnects automatically after the panel is reopened", async () => {
  const sharedStorage = new Map();
  const first = createHarness(null, sharedStorage);
  await first.connect();
  const key = "studioAiPremiereBridgeCredentialV1";
  assert.equal(sharedStorage.get(key), "t".repeat(40));

  const reopened = createHarness(null, sharedStorage);
  await reopened.flush();
  assert.equal(reopened.element("token").value, "t".repeat(40));
  assert.ok(reopened.requests.some(item => item.url.endsWith("/health")),
    "panel startup should automatically validate the saved pairing");
});

test("does not expose an import surface for missing command", async () => {
  const app = createHarness(null);
  await app.connect();
  assert.equal(app.element("pending").hidden, true);
  assert.equal(importCalls(app).length, 0);
});

test("read-only QC is a separate user action after a successful import", async () => {
  const command = validCommand();
  const app = createHarness(command);
  await app.connect();
  assert.equal(app.element("runQc").hidden, true);
  await app.clickImport();

  assert.equal(app.element("runQc").hidden, false);
  assert.equal(importCalls(app).length, 1, "one explicit import is allowed after the confirmation click");
  await app.clickQc();

  assert.equal(importCalls(app).length, 1);
  assert.equal(app.hostCalls.filter(item => item === "inspectActiveSequence()").length, 2);
  const qcPost = app.requests.find(item => item.url.endsWith("/qc/" + command.id));
  assert.ok(qcPost, "snapshot must be sent to the command-bound QC endpoint");
  assert.equal(JSON.parse(qcPost.options.body).snapshot.status, "read");
});

 
test("active Premiere project can be inspected before any XML import", async () => {
  const app = createHarness(null);
  await app.connect();
  assert.equal(app.element("inspectProject").disabled, false);
  await app.clickInspect();
  assert.ok(app.hostCalls.includes("inspectActiveSequence()"));
  const inspectPost = app.requests.find(item => item.url.endsWith("/inspect"));
  assert.ok(inspectPost, "read-only sequence snapshot must be sent to the local Desktop bridge");
  assert.equal(JSON.parse(inspectPost.options.body).snapshot.read_only, true);
  assert.match(app.element("status").textContent, /lokal AI tahlil pipeline/);
});


test("manual Timeline version capture uses its own endpoint and does not start AI analysis", async () => {
  const app = createHarness(null);
  await app.connect();
  await app.clickVersion();

  const request = app.requests.find(item => item.url.endsWith("/version"));
  assert.ok(request, "version endpoint must be called");
  assert.equal(request.options.method, "POST");
  assert.equal(app.requests.some(item => item.url.endsWith("/inspect")), false);
  assert.equal(app.hostCalls.filter(item => item === "inspectActiveSequence()").length, 2,
    "one automatic initial snapshot and one explicit manual snapshot are expected");
  assert.ok(app.requests.filter(item => item.url.endsWith("/version")).length >= 2);
  assert.match(app.element("status").textContent, /Timeline versiya snapshot'i Desktop/);
});


test("automatically captures changed Premiere timeline snapshots while paired", async () => {
  const app = createHarness(null);
  await app.connect();
  assert.ok(app.requests.some(item => item.url.endsWith("/version")),
    "connection should capture an initial local timeline snapshot");
  assert.equal(app.hostCalls.filter(item => item === "inspectActiveSequence()").length, 1);
  assert.equal(app.intervalCallbacks.length, 2,
    "command polling and timeline version polling use separate intervals");

  app.intervalCallbacks[1]();
  await app.flush();
  assert.equal(app.requests.filter(item => item.url.endsWith("/version")).length, 2,
    "the automatic timer should submit another read-only version snapshot");
  assert.equal(app.requests.some(item => item.url.endsWith("/inspect")), false,
    "automatic version capture must not start AI analysis");
});


test("does not store timeline history for an unsaved Premiere project", async () => {
  const app = createHarness(null, new Map(), { project: { path: null, name: "Untitled" } });
  await app.connect();

  assert.equal(app.requests.some(item => item.url.endsWith("/version")), false,
    "automatic history capture must wait until the project has a stable saved path");
  assert.equal(app.hostCalls.filter(item => item === "inspectActiveSequence()").length, 1);

  await app.clickVersion();
  assert.equal(app.requests.some(item => item.url.endsWith("/version")), false);
  assert.match(app.element("status").textContent, /project'ni saqlang/);
});


test("does not store timeline history when Premiere sequence ID is unavailable", async () => {
  const app = createHarness(null, new Map(), {
    sequence: { name: "Synthetic", sequence_id: null }
  });
  await app.connect();

  assert.equal(app.requests.some(item => item.url.endsWith("/version")), false);
  await app.clickVersion();
  assert.match(app.element("status").textContent, /sequence ID topilmadi/);
});
