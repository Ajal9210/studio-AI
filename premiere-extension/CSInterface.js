/* Minimal CEP host bridge wrapper. */
(function (global) {
  "use strict";
  function CSInterface() {}
  CSInterface.prototype.evalScript = function (script, callback) {
    var cep = global.__adobe_cep__;
    if (!cep || typeof cep.evalScript !== "function") {
      if (callback) callback("ERROR: CEP host API unavailable");
      return;
    }
    cep.evalScript(script, callback || function () {});
  };
  global.CSInterface = CSInterface;
})(window);
