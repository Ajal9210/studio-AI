#target premierepro

function _findOrCreateBin(parentItem, binName) {
    try {
        for (var i = 0; i < parentItem.children.numItems; i++) {
            var child = parentItem.children[i];
            if (child && child.type === ProjectItemType.BIN && child.name === binName) {
                return child;
            }
        }
        if (typeof parentItem.createBin === "function") {
            return parentItem.createBin(binName);
        }
    } catch (_ignored) {
    }
    return parentItem;
}

function getProjectInfo() {
    try {
        if (!app || !app.project) {
            return "ERROR: No active Premiere project.";
        }
        var seqCount = app.project.sequences ? app.project.sequences.numSequences : 0;
        var activeName = app.project.activeSequence ? app.project.activeSequence.name : "none";
        return "OK: " + app.project.name + " (sequences=" + seqCount + ", active=" + activeName + ")";
    } catch (error) {
        return "ERROR: " + error.toString();
    }
}

function _collectTracks(trackCollection, mediaType, outTracks) {
    if (!trackCollection) return;
    for (var t = 0; t < trackCollection.numTracks; t++) {
        var track = trackCollection[t];
        var clips = [];
        if (track && track.clips) {
            for (var c = 0; c < track.clips.numItems; c++) {
                var clip = track.clips[c];
                clips.push({
                    name: clip.name || "",
                    media_path: clip.projectItem ? clip.projectItem.getMediaPath() : "",
                    start_seconds: clip.start ? clip.start.seconds : 0,
                    end_seconds: clip.end ? clip.end.seconds : 0,
                    in_seconds: clip.inPoint ? clip.inPoint.seconds : 0,
                    out_seconds: clip.outPoint ? clip.outPoint.seconds : 0,
                    disabled: Boolean(clip.disabled)
                });
            }
        }
        outTracks.push({
            media_type: mediaType,
            index: t + 1,
            clips: clips
        });
    }
}

function getSequenceSnapshot(sequenceName) {
    try {
        if (!app || !app.project) {
            return "ERROR: No active Premiere project.";
        }
        var seq = app.project.activeSequence;
        if (sequenceName && app.project.sequences) {
            for (var i = 0; i < app.project.sequences.numSequences; i++) {
                var candidate = app.project.sequences[i];
                if (candidate && candidate.name === sequenceName) {
                    seq = candidate;
                    break;
                }
            }
        }
        if (!seq) {
            return "ERROR: No active or matching sequence found.";
        }
        var tracks = [];
        _collectTracks(seq.videoTracks, "VIDEO", tracks);
        _collectTracks(seq.audioTracks, "AUDIO", tracks);
        var payload = {
            sequence_name: seq.name,
            tracks: tracks
        };
        return "OK_JSON:" + JSON.stringify(payload);
    } catch (error) {
        return "ERROR: " + error.toString();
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
        var targetBin = _findOrCreateBin(app.project.rootItem, "Studio AI Imports");
        var imported = app.project.importFiles(
            [file.fsName],
            true,
            targetBin,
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
