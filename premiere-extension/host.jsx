#target premierepro

function studioAiJsonEscape(value) {
    return String(value).replace(/\\/g, "\\\\")
        .replace(/"/g, '\\"')
        .replace(/\r/g, "\\r")
        .replace(/\n/g, "\\n")
        .replace(/\t/g, "\\t");
}

function studioAiToJson(value) {
    if (value === null || typeof value === "undefined") return "null";
    if (typeof value === "string") return '"' + studioAiJsonEscape(value) + '"';
    if (typeof value === "number") return isFinite(value) ? String(value) : "null";
    if (typeof value === "boolean") return value ? "true" : "false";
    if (Object.prototype.toString.call(value) === "[object Array]") {
        var arrayParts = [];
        for (var ai = 0; ai < value.length; ai++) {
            arrayParts.push(studioAiToJson(value[ai]));
        }
        return "[" + arrayParts.join(",") + "]";
    }
    if (typeof value === "object") {
        var objectParts = [];
        for (var key in value) {
            if (value.hasOwnProperty(key)) {
                objectParts.push(studioAiToJson(key) + ":" + studioAiToJson(value[key]));
            }
        }
        return "{" + objectParts.join(",") + "}";
    }
    return "null";
}

function studioAiReadNumber(owner, property) {
    try {
        if (!owner || !owner[property]) return null;
        var value = Number(owner[property].seconds);
        return isFinite(value) ? value : null;
    } catch (error) {
        return null;
    }
}

function studioAiReadString(owner, property) {
    try {
        if (!owner || typeof owner[property] === "undefined" || owner[property] === null) {
            return null;
        }
        return String(owner[property]);
    } catch (error) {
        return null;
    }
}

function studioAiReadTrackCollection(collection, mediaType) {
    var tracks = [];
    var trackCount = 0;
    try {
        trackCount = Number(collection.numTracks);
        if (!isFinite(trackCount) || trackCount < 0) trackCount = 0;
    } catch (error) {
        trackCount = 0;
    }

    for (var ti = 0; ti < trackCount; ti++) {
        var trackInfo = { index: ti, clip_count: 0, clips: [] };
        try {
            var track = collection.getTrackAt(ti);
            var clips = track.clips;
            var clipCount = Number(clips.numItems);
            if (!isFinite(clipCount) || clipCount < 0) clipCount = 0;
            trackInfo.clip_count = clipCount;

            for (var ci = 0; ci < clipCount; ci++) {
                var clip = clips.getItemAt(ci);
                var projectItem = clip.projectItem;
                var mediaPath = null;
                try {
                    if (projectItem && typeof projectItem.getMediaPath === "function") {
                        mediaPath = String(projectItem.getMediaPath());
                    }
                } catch (pathError) {
                    mediaPath = null;
                }
                trackInfo.clips.push({
                    name: studioAiReadString(clip, "name"),
                    start_seconds: studioAiReadNumber(clip, "start"),
                    end_seconds: studioAiReadNumber(clip, "end"),
                    in_seconds: studioAiReadNumber(clip, "inPoint"),
                    out_seconds: studioAiReadNumber(clip, "outPoint"),
                    media_name: studioAiReadString(projectItem, "name"),
                    media_path: mediaPath
                });
            }
        } catch (trackError) {
            trackInfo.read_error = String(trackError);
        }
        tracks.push(trackInfo);
    }
    return tracks;
}

/*
 * Read-only diagnostic snapshot. It does not import, relink, save, close,
 * move, trim, rename, or modify the active project or source media.
 * API fields are probed defensively because Premiere versions can differ.
 */
function inspectActiveSequence() {
    try {
        if (!app || !app.project) {
            return studioAiToJson({
                schema: "studio-ai-premiere-sequence-snapshot/1",
                status: "unavailable",
                read_only: true,
                reason: "No active Premiere project."
            });
        }
        var sequence = app.project.activeSequence;
        if (!sequence) {
            return studioAiToJson({
                schema: "studio-ai-premiere-sequence-snapshot/1",
                status: "unavailable",
                read_only: true,
                reason: "No active sequence."
            });
        }

        var timebase = studioAiReadString(sequence, "timebase");
        var timebaseNumber = Number(timebase);
        var fps = null;
        if (isFinite(timebaseNumber) && timebaseNumber > 0) {
            fps = 254016000000 / timebaseNumber;
        }

        var snapshot = {
            schema: "studio-ai-premiere-sequence-snapshot/1",
            status: "read",
            read_only: true,
            project_modified: false,
            source_media_modified: false,
            project: {
                path: studioAiReadString(app.project, "path"),
                name: studioAiReadString(app.project, "name")
            },
            sequence: {
                name: studioAiReadString(sequence, "name"),
                sequence_id: studioAiReadString(sequence, "sequenceID"),
                timebase_ticks: timebase,
                fps_estimate: fps,
                frame_width: studioAiReadString(sequence, "frameSizeHorizontal"),
                frame_height: studioAiReadString(sequence, "frameSizeVertical")
            },
            video_tracks: studioAiReadTrackCollection(sequence.videoTracks, "video"),
            audio_tracks: studioAiReadTrackCollection(sequence.audioTracks, "audio")
        };
        return studioAiToJson(snapshot);
    } catch (error) {
        return studioAiToJson({
            schema: "studio-ai-premiere-sequence-snapshot/1",
            status: "error",
            read_only: true,
            reason: String(error)
        });
    }
}

function importFcpXml(path) {
    try {
        if (!app || !app.project) {
            return "ERROR: No active Premiere project.";
        }
        var file = new File(path);
        if (!file.exists || file.name.toLowerCase().slice(-4) !== ".xml") {
            return "ERROR: XML file does not exist.";
        }
        var imported = app.project.importFiles(
            [file.fsName],
            true,
            app.project.rootItem,
            false
        );
        if (imported === false) {
            return "ERROR: Premiere declined the XML import.";
        }
        return "OK: Premiere accepted the XML import request. Verify the imported sequence.";
    } catch (error) {
        return "ERROR: " + error.toString();
    }
}
