#target premierepro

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
