(function () {
  "use strict";
  var base = "http://127.0.0.1:8765";
  var token = "";
  var timer = null;
  var versionTimer = null;
  var versionCaptureBusy = false;
  var versionCaptureGeneration = 0;
  var pending = null;
  var pendingResult = null;
  var polling = false;
  var storageKey = "aiEditorBridgePendingResult";
  var credentialStorageKey = "studioAiPremiereBridgeCredentialV1";
  var tokenInput = document.getElementById("token");
  var connectButton = document.getElementById("connect");
  var host = new CSInterface();
  var status = document.getElementById("status");
  var pendingBox = document.getElementById("pending");
  var pendingText = document.getElementById("pendingText");
  var confirmButton = document.getElementById("confirm");
  var qcButton = document.getElementById("runQc");
  var inspectButton = document.getElementById("inspectProject");
  var versionButton = document.getElementById("saveVersion");
  var completedImportCommand = null;

  function request(path, method, body) {
    return fetch(base + path, {
      method: method || "GET",
      headers: {
        "Authorization": "Bearer " + token,
        "Content-Type": "application/json"
      },
      body: body ? JSON.stringify(body) : undefined
    }).then(function (response) {
      if (!response.ok) {
        return response.text().then(function (raw) {
          var code = "unknown_error";
          try {
            var payload = JSON.parse(raw);
            if (payload && typeof payload.error === "string") code = payload.error;
          } catch (_error) {}
          throw new Error("Bridge HTTP " + response.status + " [" + code + "]");
        });
      }
      return response.status === 204 ? {} : response.json();
    });
  }

  function show(message) { status.textContent = message; }

  function readSavedToken() {
    try {
      var saved = window.localStorage.getItem(credentialStorageKey);
      return typeof saved === "string" && saved.length >= 32 ? saved : "";
    } catch (error) {
      show("Saved pairing is unavailable: " + error.message);
      return "";
    }
  }

  function saveToken(value) {
    try { window.localStorage.setItem(credentialStorageKey, value); }
    catch (error) { show("Could not save this Premiere pairing: " + error.message); }
  }

  function clearSavedToken() {
    try { window.localStorage.removeItem(credentialStorageKey); }
    catch (error) { show("Could not clear saved pairing: " + error.message); }
  }

  function readStoredResult(commandId) {
    try {
      var saved = JSON.parse(window.localStorage.getItem(storageKey) || "null");
      if (saved && saved.commandId === commandId && saved.result &&
          typeof saved.result.ok === "boolean" &&
          typeof saved.result.message === "string") {
        return saved.result;
      }
    } catch (error) {
      show("Stored result could not be read: " + error.message);
    }
    return null;
  }

  function storeResult(command, result) {
    try {
      window.localStorage.setItem(storageKey, JSON.stringify({
        commandId: command.id,
        result: result
      }));
    } catch (error) {
      show("Result recovery storage unavailable: " + error.message);
    }
  }

  function clearStoredResult() {
    try { window.localStorage.removeItem(storageKey); } catch (error) {
      show("Stored result cleanup failed: " + error.message);
    }
  }

  function isAuthorizedImportCommand(command) {
    return !!command &&
      command.action === "import_xml" &&
      typeof command.id === "string" && command.id.length > 0 &&
      typeof command.path === "string" && command.path.length > 0 &&
      typeof command.xml_sha256 === "string" &&
      /^[a-f0-9]{64}$/i.test(command.xml_sha256) &&
      command.user_confirmed === true &&
      command.confirmation_required === false &&
      typeof command.receipt_id === "string" &&
      /^[a-f0-9]{32}$/i.test(command.receipt_id);
  }

  function showPending(command) {
    if (!isAuthorizedImportCommand(command)) {
      pending = null;
      pendingResult = null;
      pendingBox.hidden = true;
      show("Blocked: Bridge command is missing explicit confirmation or a valid preflight receipt.");
      return;
    }
    pending = command;
    completedImportCommand = null;
    qcButton.hidden = true;
    qcButton.disabled = true;
    var savedResult = readStoredResult(command.id);
    pendingResult = savedResult ? { command: command, result: savedResult } : null;
    pendingText.textContent = "Desktop authorization receipt: " + command.receipt_id +
      "\nReady to import as a separate sequence: " + command.path;
    pendingBox.hidden = false;
    confirmButton.disabled = false;
    confirmButton.textContent = pendingResult ? "Retry result" : "Import as new sequence";
    show(pendingResult
      ? "A previous Premiere response is waiting to be recorded. Retry result, do not import again."
      : "Desktop-approved XML is waiting for your final confirmation in Premiere.");
  }

  function submitResult(command, result) {
    pendingResult = { command: command, result: result };
    storeResult(command, result);
    request("/result/" + command.id, "POST", result).then(function () {
      clearStoredResult();
      pendingResult = null;
      if (result.ok) {
        completedImportCommand = command;
        qcButton.hidden = false;
        qcButton.disabled = false;
      }
      if (pending && pending.id === command.id) {
        pending = null;
        pendingBox.hidden = true;
      }
      confirmButton.disabled = false;
      confirmButton.textContent = "Import XML into active project";
      show(result.ok ? "Import response recorded. Verify the sequence in Premiere."
                     : "Import cancelled. The cancellation was recorded.");
      poll();
    }).catch(function (error) {
      confirmButton.disabled = false;
      confirmButton.textContent = "Retry result";
      show("Premiere responded, but the bridge did not save the result. Click Retry result. " +
           "The import command will not be run again. " + error.message);
    });
  }

  function poll() {
    if (!token || pending || polling) return;
    polling = true;
    request("/next").then(function (data) {
      if (data.command && data.command.action === "import_xml" && !pending) {
        showPending(data.command);
      }
    }).catch(function (error) {
      show("Connection lost: " + error.message);
      disconnect();
    }).then(function () {
      polling = false;
    });
  }

  function disconnect() {
    if (timer) window.clearInterval(timer);
    if (versionTimer) window.clearInterval(versionTimer);
    timer = null;
    versionTimer = null;
    versionCaptureGeneration += 1;
    versionCaptureBusy = false;
    token = "";
    pending = null;
    pendingBox.hidden = true;
    polling = false;
    document.getElementById("connect").disabled = false;
    document.getElementById("disconnect").disabled = true;
    qcButton.disabled = true;
    inspectButton.disabled = true;
    versionButton.disabled = true;
  }

  function captureTimelineVersion(quiet) {
    if (!token || versionCaptureBusy) return;
    versionCaptureBusy = true;
    var captureGeneration = versionCaptureGeneration;
    var captureToken = token;
    if (!quiet) {
      versionButton.disabled = true;
      show("Faol Timeline versiyasi o‘qilib, lokal tarixga yuborilmoqda...");
    }
    host.evalScript("inspectActiveSequence()", function (rawSnapshot) {
      if (captureGeneration !== versionCaptureGeneration || token !== captureToken) return;
      var snapshot;
      try { snapshot = JSON.parse(String(rawSnapshot || "")); }
      catch (error) {
        versionCaptureBusy = false;
        versionButton.disabled = false;
        if (!quiet) show("Timeline snapshot JSON xatosi: " + error.message);
        return;
      }
      if (!snapshot || snapshot.status !== "read" || snapshot.read_only !== true) {
        versionCaptureBusy = false;
        versionButton.disabled = false;
        if (!quiet) show("Saqlash uchun faol Premiere sequence topilmadi.");
        return;
      }
      if (!snapshot.project || typeof snapshot.project.path !== "string" ||
          !snapshot.project.path.trim()) {
        versionCaptureBusy = false;
        versionButton.disabled = false;
        if (!quiet) show("Timeline tarixini boshlashdan oldin Premiere project'ni saqlang.");
        return;
      }
      if (!snapshot.sequence || typeof snapshot.sequence.sequence_id !== "string" ||
          !snapshot.sequence.sequence_id.trim()) {
        versionCaptureBusy = false;
        versionButton.disabled = false;
        if (!quiet) show("Timeline tarixini xavfsiz bog‘lash uchun sequence ID topilmadi.");
        return;
      }
      if (!token) {
        versionCaptureBusy = false;
        versionButton.disabled = false;
        return;
      }
      request("/version", "POST", { snapshot: snapshot }).then(function (data) {
        if (captureGeneration !== versionCaptureGeneration || token !== captureToken) return;
        var receipt = data.version || {};
        if (!quiet) {
          show("Timeline versiya snapshot'i Desktop'ga yuborildi. Sequence: " +
            (receipt.sequence_name || "Noma’lum") + ". Desktop lokal tarixga saqlaydi.");
        }
      }).catch(function (error) {
        if (captureGeneration !== versionCaptureGeneration || token !== captureToken) return;
        if (!quiet) show("Timeline versiyasini yuborib bo‘lmadi: " + error.message);
      }).then(function () {
        if (captureGeneration !== versionCaptureGeneration || token !== captureToken) return;
        versionCaptureBusy = false;
        versionButton.disabled = !token;
      });
    });
  }

  versionButton.addEventListener("click", function () {
    captureTimelineVersion(false);
  });

  inspectButton.addEventListener("click", function () {
    if (!token) return;
    inspectButton.disabled = true;
    show("Premiere ichidagi faol sequence o‘qilmoqda. Loyiha va media o‘zgartirilmaydi...");
    host.evalScript("inspectActiveSequence()", function (rawSnapshot) {
      var snapshot;
      try { snapshot = JSON.parse(String(rawSnapshot || "")); }
      catch (error) {
        inspectButton.disabled = false;
        show("Premiere snapshot JSON xatosi: " + error.message);
        return;
      }
      if (!snapshot || snapshot.status !== "read" || snapshot.read_only !== true) {
        inspectButton.disabled = false;
        show("Faol Premiere sequence topilmadi. Loyihani oching va sequence tanlang.");
        return;
      }
      request("/inspect", "POST", { snapshot: snapshot }).then(function (data) {
        inspectButton.disabled = false;
        var receipt = data.inspection || {};
        show("Premiere loyiha konteksti Desktop'ga xavfsiz uzatildi.\nSequence: " +
          (receipt.sequence_name || "Noma’lum") + "\nKliplar: " +
          String(receipt.clip_count || 0) +
          "\nKeyingi bosqich: lokal AI tahlil pipeline'iga ulash.");
      }).catch(function (error) {
        inspectButton.disabled = false;
        show("Premiere loyiha kontekstini saqlab bo‘lmadi: " + error.message);
      });
    });
  });

  document.getElementById("connect").addEventListener("click", function () {
    token = tokenInput.value.trim();
    if (!token) { show("Enter the local bridge token."); return; }
    request("/health").then(function (data) {
      saveToken(token);
      show("Connected: " + data.service + ". This Premiere installation is paired.");
      inspectButton.disabled = false;
      versionButton.disabled = false;
      document.getElementById("connect").disabled = true;
      document.getElementById("disconnect").disabled = false;
      if (completedImportCommand) qcButton.disabled = false;
      return request("/pending");
    }).then(function (data) {
      if (data.commands && data.commands.length) showPending(data.commands[0]);
      timer = window.setInterval(poll, 900);
      versionTimer = window.setInterval(function () {
        captureTimelineVersion(true);
      }, 30000);
      captureTimelineVersion(true);
      if (!pending) poll();
    }).catch(function (error) {
      if (error.message.indexOf("Bridge HTTP 401") >= 0) {
        clearSavedToken();
        tokenInput.value = "";
        token = "";
        show("Saved pairing expired or was revoked. Enter the new license-period token once.");
      } else if (error.message.indexOf("[origin_not_allowed]") >= 0) {
        show("Bridge panel origin rad etildi. Premiere panelini yangilangan AI Editor Bridge papkasidan qayta o‘rnating; eski CEP paneli ishga tushgan bo‘lishi mumkin. " + error.message);
      } else if (error.message.indexOf("[loopback_only]") >= 0) {
        show("Bridge faqat shu kompyuterdagi 127.0.0.1 manzilini qabul qiladi. Paneldagi manzil sozlamasini tekshiring. " + error.message);
      } else {
        show("Cannot connect: " + error.message);
      }
      disconnect();
    });
  });

  document.getElementById("disconnect").addEventListener("click", disconnect);
  document.getElementById("forgetPairing").addEventListener("click", function () {
    clearSavedToken();
    tokenInput.value = "";
    disconnect();
    show("Saved Premiere pairing was cleared. Enter a token to pair again.");
  });
  document.getElementById("reject").addEventListener("click", function () {
    if (!pending) return;
    submitResult(pending, { ok: false, message: "User cancelled import." });
  });

  qcButton.addEventListener("click", function () {
    if (!completedImportCommand || !token) return;
    qcButton.disabled = true;
    show("Reading the active sequence without changing the project...");
    host.evalScript("inspectActiveSequence()", function (rawSnapshot) {
      var snapshot;
      try {
        snapshot = JSON.parse(String(rawSnapshot || ""));
      } catch (error) {
        qcButton.disabled = false;
        show("Read-only QC could not parse the Premiere snapshot: " + error.message);
        return;
      }
      if (!snapshot || snapshot.status !== "read" || snapshot.read_only !== true) {
        qcButton.disabled = false;
        show("Read-only QC unavailable. Open the intended sequence, then click QC again.");
        return;
      }
      request("/qc/" + completedImportCommand.id, "POST", { snapshot: snapshot })
        .then(function (data) {
          qcButton.disabled = false;
          var report = data.qc && data.qc.post_import_qc;
          if (!report || !Array.isArray(report.checks)) {
            show("Snapshot was bound, but no timeline comparison receipt was returned. Manual review is required.");
            return;
          }
          var lines = report.checks.map(function (check) {
            return check.check_id + ": " + check.status;
          });
          show("Post-import timeline QC: " + report.status.toUpperCase() +
            "\n" + lines.join("\n"));
        })
        .catch(function (error) {
          qcButton.disabled = false;
          show("Read-only QC was not stored: " + error.message);
        });
    });
  });

  var savedToken = readSavedToken();
  if (savedToken) {
    tokenInput.value = savedToken;
    connectButton.click();
  }

  confirmButton.addEventListener("click", function () {
    if (!pending) return;
    if (pendingResult) {
      submitResult(pendingResult.command, pendingResult.result);
      return;
    }
    confirmButton.disabled = true;
    var command = pending;
    request("/authorize/" + command.id).then(function (authorization) {
      if (!authorization || authorization.authorized !== true ||
          authorization.xml_sha256 !== command.xml_sha256) {
        throw new Error("Bridge did not authorize the unchanged XML package.");
      }
      var jsx = "importFcpXml(" + JSON.stringify(command.path) + ")";
      host.evalScript(jsx, function (result) {
        var ok = typeof result === "string" && result.indexOf("OK:") === 0;
        submitResult(command, {
          ok: ok,
          message: String(result || "No host response.")
        });
      });
    }).catch(function (error) {
      confirmButton.disabled = false;
      show("Import blocked before Premiere because the queued XML could not be revalidated: " +
           error.message);
    });
  });
})();
