# AI Editor Premiere Bridge (CEP)

This is a local CEP panel source for Premiere Pro 2023 (host version 23.x).

## Safety behavior

- The Python bridge binds only to 127.0.0.1.
- Every request requires the per-session bearer token shown by AI Editor.
- Only FCP7 XML files inside the configured output root are accepted.
- XML import is never automatic. The CEP panel displays the path and waits for a human confirmation.
- The panel imports into the currently active Premiere project. Open or save a separate test project before confirming.
- No Premiere project is created, saved, closed, or overwritten by this extension.

## Development installation

Copy this folder's contents into:

%APPDATA%\Adobe\CEP\extensions\AIEditorBridge

If Premiere does not list unsigned development extensions, configure Adobe CEP PlayerDebugMode for the installed CEP runtime according to Adobe's developer documentation, then restart Premiere. Do not change registry settings automatically.

In Premiere, open Window > Extensions (Legacy) > AI Editor Bridge.

Start the bridge from AI Editor, copy the displayed token into the panel, and connect. After generating an XML, use "XML'ni Premiere'ga uzatish". Review the XML path in the panel and click the import confirmation only when the correct separate Premiere project is active.

The panel source has not yet been installed or tested inside Premiere on this computer.


## Recovery and command acknowledgement

- The panel polls the authenticated loopback /next endpoint only while no command is already awaiting user action.
- If the panel disconnects after receiving a command, the bridge retains the delivered-but-unacknowledged command. After reconnect, the panel calls /pending and restores its confirmation prompt.
- If Premiere returns a host response but the HTTP result acknowledgement fails, the panel stores that response locally and offers Retry result. Retrying reports the existing result and does not call the Premiere import function again.
- A command is considered acknowledged only after the bridge accepts its result. The panel never imports automatically after reconnect; a fresh user confirmation is still required for a command without a stored host response.
