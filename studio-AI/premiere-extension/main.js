(function () {
  "use strict";
  var portStorageKey = "aiEditorBridgePort";
  var tokenStorageKey = "aiEditorBridgeToken";
  var storageKey = "aiEditorBridgePendingResult";
  var base = "http://127.0.0.1:8765";
  var token = "";
  var timer = null;
  var reconnectTimer = null;
  var pending = null;
  var pendingResult = null;
  var polling = false;
  var host = new CSInterface();
  var portInput = document.getElementById("port");
  var tokenInput = document.getElementById("token");
  var status = document.getElementById("status");
  var pendingBox = document.getElementById("pending");
  var pendingText = document.getElementById("pendingText");
  var confirmButton = document.getElementById("confirm");
  var inspectButton = document.getElementById("inspect");

  function parsePort(rawValue) {
    var parsed = Number(String(rawValue || "").trim());
    if (!Number.isInteger(parsed) || parsed < 1024 || parsed > 65535) {
      return null;
    }
    return parsed;
  }

  try {
    var savedPort = parsePort(window.localStorage.getItem(portStorageKey));
    if (savedPort !== null) {
      portInput.value = String(savedPort);
      base = "http://127.0.0.1:" + savedPort;
    }
    var savedToken = window.localStorage.getItem(tokenStorageKey);
    if (savedToken && savedToken.trim().length >= 16) {
      tokenInput.value = savedToken.trim();
    }
  } catch (_error) {
    // Mahalliy xotira mavjud bo'lmasa o'tkazib yuboriladi
  }

  function request(path, method, body) {
    return fetch(base + path, {
      method: method || "GET",
      headers: {
        "Authorization": "Bearer " + token,
        "Content-Type": "application/json"
      },
      body: body ? JSON.stringify(body) : undefined
    }).then(function (response) {
      if (!response.ok) throw new Error("Bridge HTTP " + response.status);
      return response.status === 204 ? {} : response.json();
    });
  }

  function show(message) { status.textContent = message; }

  function readStoredResult(commandId) {
    try {
      var saved = JSON.parse(window.localStorage.getItem(storageKey) || "null");
      if (saved && saved.commandId === commandId && saved.result &&
          typeof saved.result.ok === "boolean" &&
          typeof saved.result.message === "string") {
        return saved.result;
      }
    } catch (error) {
      show("Saqlangan natijani o‘qib bo‘lmadi: " + error.message);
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
      show("Natijani tiklash xotirasi mavjud emas: " + error.message);
    }
  }

  function clearStoredResult() {
    try { window.localStorage.removeItem(storageKey); } catch (error) {
      show("Saqlangan natijani tozalab bo‘lmadi: " + error.message);
    }
  }

  function handleInspectSequence(command) {
    var seqArg = JSON.stringify(command.sequence_name || "");
    host.evalScript("getSequenceSnapshot(" + seqArg + ")", function (raw) {
      if (typeof raw === "string" && raw.indexOf("OK_JSON:") === 0) {
        try {
          var snapshot = JSON.parse(raw.slice(8));
          request("/sequence-snapshot", "POST", snapshot).then(function () {
            submitResult(command, { ok: true, message: "Ketma-ketlik holati yuborildi." });
          }).catch(function (err) {
            submitResult(command, { ok: false, message: "Holatni yuborishda xatolik: " + err.message });
          });
          return;
        } catch (parseErr) {
          submitResult(command, { ok: false, message: "Noto‘g‘ri JSON ma’lumot: " + parseErr.message });
          return;
        }
      }
      submitResult(command, { ok: false, message: String(raw || "Ketma-ketlik ma’lumoti qaytmadi.") });
    });
  }

  function showPending(command) {
    if (command.action === "inspect_sequence") {
      handleInspectSequence(command);
      return;
    }
    pending = command;
    var savedResult = readStoredResult(command.id);
    pendingResult = savedResult ? { command: command, result: savedResult } : null;
    pendingText.textContent = "Importga tayyor fayl:\n" + command.path;
    pendingBox.hidden = false;
    confirmButton.disabled = false;
    confirmButton.textContent = pendingResult ? "Natijani qayta yuborish" : "XML ni faol loyihaga import qilish";
    show(pendingResult
      ? "Oldingi Premiere javobi qayd etilishini kutmoqda. Qayta import qilmang, «Natijani qayta yuborish» tugmasini bosing."
      : "XML import sizning tasdiqingizni kutmoqda.");
  }

  function submitResult(command, result) {
    pendingResult = { command: command, result: result };
    storeResult(command, result);
    request("/result/" + command.id, "POST", result).then(function () {
      clearStoredResult();
      pendingResult = null;
      if (pending && pending.id === command.id) {
        pending = null;
        pendingBox.hidden = true;
      }
      confirmButton.disabled = false;
      confirmButton.textContent = "XML ni faol loyihaga import qilish";
      show(result.ok ? "Amal qayd etildi. Premiere Pro’dagi ketma-ketlikni tekshiring."
                     : "Amal bekor qilindi yoki xatolik yuz berdi: " + result.message);
      poll();
    }).catch(function (error) {
      confirmButton.disabled = false;
      confirmButton.textContent = "Natijani qayta yuborish";
      show("Premiere javob berdi, lekin Bridge natijani saqlay olmadi. «Natijani qayta yuborish» tugmasini bosing. " +
           error.message);
    });
  }

  function poll() {
    if (!token || pending || polling) return;
    polling = true;
    request("/next").then(function (data) {
      if (data.command && (data.command.action === "import_xml" ||
          data.command.action === "inspect_sequence") && !pending) {
        showPending(data.command);
      }
    }).catch(function (error) {
      show("Aloqa uzildi (" + error.message + "). Qayta ulanilmoqda...");
      disconnect(true);
    }).then(function () {
      polling = false;
    });
  }

  function disconnect(scheduleReconnect) {
    if (timer) window.clearInterval(timer);
    timer = null;
    if (!scheduleReconnect && reconnectTimer) {
      window.clearTimeout(reconnectTimer);
      reconnectTimer = null;
    }
    token = "";
    pending = null;
    pendingBox.hidden = true;
    polling = false;
    portInput.disabled = false;
    document.getElementById("connect").disabled = false;
    document.getElementById("disconnect").disabled = true;
    if (inspectButton) inspectButton.disabled = true;
    if (!scheduleReconnect) {
      show("Bridge uzildi.");
    }
    if (scheduleReconnect && tokenInput.value.trim().length >= 16) {
      reconnectTimer = window.setTimeout(function () {
        reconnectTimer = null;
        connectBridge();
      }, 3000);
    }
  }

  function connectBridge() {
    var port = parsePort(portInput.value);
    if (port === null) {
      show("Port 1024 dan 65535 gacha butun son bo‘lishi kerak.");
      return;
    }
    token = tokenInput.value.trim();
    if (!token) { show("Mahalliy Bridge tokenini kiriting."); return; }

    base = "http://127.0.0.1:" + port;
    try {
      window.localStorage.setItem(portStorageKey, String(port));
      window.localStorage.setItem(tokenStorageKey, token);
    } catch (_error) {
      // Mahalliy xotira mavjud bo'lmasa o'tkazib yuboriladi
    }

    request("/health").then(function (data) {
      show("Ulandi (" + port + "): " + data.service);
      portInput.disabled = true;
      document.getElementById("connect").disabled = true;
      document.getElementById("disconnect").disabled = false;
      if (inspectButton) inspectButton.disabled = false;
      return request("/pending");
    }).then(function (data) {
      if (data.commands && data.commands.length) showPending(data.commands[0]);
      timer = window.setInterval(poll, 900);
      if (!pending) poll();
    }).catch(function (error) {
      show("Ulanib bo‘lmadi: " + error.message);
      disconnect(false);
    });
  }

  document.getElementById("connect").addEventListener("click", connectBridge);

  document.getElementById("disconnect").addEventListener("click", function () {
    disconnect(false);
  });

  if (inspectButton) {
    inspectButton.addEventListener("click", function () {
      host.evalScript("getProjectInfo()", function (info) {
        show(String(info || "Premiere loyiha ma’lumoti topilmadi."));
      });
    });
  }

  document.getElementById("reject").addEventListener("click", function () {
    if (!pending) return;
    submitResult(pending, { ok: false, message: "Foydalanuvchi importni bekor qildi." });
  });

  confirmButton.addEventListener("click", function () {
    if (!pending) return;
    if (pendingResult) {
      submitResult(pendingResult.command, pendingResult.result);
      return;
    }
    confirmButton.disabled = true;
    var command = pending;
    var jsx = "importFcpXml(" + JSON.stringify(command.path) + ")";
    host.evalScript(jsx, function (result) {
      var ok = typeof result === "string" && result.indexOf("OK:") === 0;
      submitResult(command, {
        ok: ok,
        message: String(result || "Premiere Pro javob bermadi.")
      });
    });
  });

  if (tokenInput.value.trim().length >= 16) {
    connectBridge();
  }
})();
