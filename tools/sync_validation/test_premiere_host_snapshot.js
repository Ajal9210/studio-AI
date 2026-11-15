const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");
const path = require("node:path");

const source = fs.readFileSync(
  path.join(__dirname, "..", "..", "premiere-extension", "host.jsx"),
  "utf8"
).replace(/^#target[^\r\n]*\r?\n/, "");

function time(seconds) { return Object.freeze({ seconds }); }
function collection(items) {
  return Object.freeze({
    numItems: items.length,
    getItemAt(index) { return items[index]; }
  });
}
function track(items) { return Object.freeze({ clips: collection(items) }); }
function tracks(items) {
  return Object.freeze({
    numTracks: items.length,
    getTrackAt(index) { return items[index]; }
  });
}

function runInspector(sequence) {
  let mutationCalls = 0;
  const project = Object.freeze({
    activeSequence: sequence,
    importFiles() { mutationCalls++; throw new Error("mutation forbidden in inspector test"); },
    save() { mutationCalls++; throw new Error("save forbidden in inspector test"); }
  });
  const context = {
    app: Object.freeze({ project }),
    File: function () { throw new Error("File API must not be used by inspector"); },
    isFinite, Number, String, Object, Array
  };
  vm.runInNewContext(source, context, { filename: "host.jsx" });
  const snapshot = JSON.parse(context.inspectActiveSequence());
  return { snapshot, mutationCalls };
}

test("reads active sequence, track counts, clip timing and media paths", () => {
  const videoClip = Object.freeze({
    name: "Camera A shot",
    start: time(1.25), end: time(5.25),
    inPoint: time(0.5), outPoint: time(4.5),
    projectItem: Object.freeze({
      name: "camera-a.mp4",
      getMediaPath() { return "C:\\Synthetic\\SOURCE\\camera-a.mp4"; }
    })
  });
  const audioClip = Object.freeze({
    name: "Recorder audio",
    start: time(0), end: time(6),
    inPoint: time(0), outPoint: time(6),
    projectItem: Object.freeze({
      name: "audio.wav",
      getMediaPath() { return "C:\\Synthetic\\SOURCE\\audio.wav"; }
    })
  });
  const sequence = Object.freeze({
    name: "Synthetic Multicam",
    sequenceID: "synthetic-sequence-id",
    timebase: "8467200000",
    frameSizeHorizontal: 1920,
    frameSizeVertical: 1080,
    videoTracks: tracks([track([videoClip]), track([])]),
    audioTracks: tracks([track([audioClip])])
  });
  const { snapshot, mutationCalls } = runInspector(sequence);

  assert.equal(snapshot.schema, "studio-ai-premiere-sequence-snapshot/1");
  assert.equal(snapshot.status, "read");
  assert.equal(snapshot.read_only, true);
  assert.equal(snapshot.project_modified, false);
  assert.equal(snapshot.source_media_modified, false);
  assert.equal(snapshot.sequence.name, "Synthetic Multicam");
  assert.equal(snapshot.sequence.fps_estimate, 30);
  assert.equal(snapshot.video_tracks.length, 2);
  assert.equal(snapshot.video_tracks[0].clips[0].start_seconds, 1.25);
  assert.equal(snapshot.video_tracks[0].clips[0].media_path,
    "C:\\Synthetic\\SOURCE\\camera-a.mp4");
  assert.equal(snapshot.audio_tracks[0].clips[0].end_seconds, 6);
  assert.equal(mutationCalls, 0);
});

test("returns unavailable when there is no active sequence", () => {
  const { snapshot, mutationCalls } = runInspector(null);
  assert.equal(snapshot.status, "unavailable");
  assert.equal(snapshot.read_only, true);
  assert.equal(mutationCalls, 0);
});

test("does not crash when optional Premiere metadata is unavailable", () => {
  const sequence = Object.freeze({
    name: "Sparse sequence",
    videoTracks: tracks([]),
    audioTracks: tracks([])
  });
  const { snapshot, mutationCalls } = runInspector(sequence);
  assert.equal(snapshot.status, "read");
  assert.equal(snapshot.sequence.timebase_ticks, null);
  assert.equal(snapshot.sequence.fps_estimate, null);
  assert.deepEqual(Array.from(snapshot.video_tracks), []);
  assert.equal(mutationCalls, 0);
});

test("escapes quotes and line breaks in returned metadata", () => {
  const sequence = Object.freeze({
    name: 'A "quoted"\nsequence',
    videoTracks: tracks([]),
    audioTracks: tracks([])
  });
  const { snapshot } = runInspector(sequence);
  assert.equal(snapshot.sequence.name, 'A "quoted"\nsequence');
});
