/* Adobe CEP CSInterface host bridge wrapper for Studio AI. */
(function (global) {
  "use strict";

  function CSInterface() {
    this.hostEnvironment = null;
  }

  CSInterface.prototype._cep = function () {
    return global.__adobe_cep__ || null;
  };

  CSInterface.prototype.evalScript = function (script, callback) {
    var cep = this._cep();
    if (!cep || typeof cep.evalScript !== "function") {
      if (callback) callback("ERROR: CEP host API unavailable");
      return;
    }
    cep.evalScript(script, callback || function () {});
  };

  CSInterface.prototype.addEventListener = function (type, listener, obj) {
    var cep = this._cep();
    if (cep && typeof cep.addEventListener === "function") {
      cep.addEventListener(type, listener, obj);
    }
  };

  CSInterface.prototype.removeEventListener = function (type, listener, obj) {
    var cep = this._cep();
    if (cep && typeof cep.removeEventListener === "function") {
      cep.removeEventListener(type, listener, obj);
    }
  };

  CSInterface.prototype.getHostEnvironment = function () {
    var cep = this._cep();
    if (cep && typeof cep.getHostEnvironment === "function") {
      try {
        return JSON.parse(cep.getHostEnvironment());
      } catch (_err) {
        return null;
      }
    }
    return null;
  };

  CSInterface.prototype.getSystemPath = function (pathType) {
    var cep = this._cep();
    if (cep && typeof cep.getSystemPath === "function") {
      return cep.getSystemPath(pathType);
    }
    return "";
  };

  CSInterface.prototype.getExtensionID = function () {
    var cep = this._cep();
    if (cep && typeof cep.getExtensionId === "function") {
      return cep.getExtensionId();
    }
    return "com.karimovproduction.aieditor.bridge";
  };

  CSInterface.prototype.requestOpenExtension = function (extensionId, params) {
    var cep = this._cep();
    if (cep && typeof cep.requestOpenExtension === "function") {
      cep.requestOpenExtension(extensionId, params || "");
    }
  };

  global.CSInterface = CSInterface;
})(window);
