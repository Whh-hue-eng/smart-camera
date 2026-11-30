"use strict";
Object.defineProperty(exports, Symbol.toStringTag, { value: "Module" });
const common_vendor = require("./common/vendor.js");
if (!Math) {
  "./pages/index/index.js";
}
const _sfc_main = {
  globalData: {
    adjustResult: null
  },
  onLaunch() {
    common_vendor.index.__f__("log", "at App.vue:7", "App Launch");
    this.globalData.adjustResult = null;
  },
  onShow() {
    common_vendor.index.__f__("log", "at App.vue:11", "App Show");
  },
  onHide() {
    common_vendor.index.__f__("log", "at App.vue:14", "App Hide");
  }
};
function createApp() {
  const app = common_vendor.createSSRApp(_sfc_main);
  return {
    app
  };
}
createApp().app.mount("#app");
exports.createApp = createApp;
//# sourceMappingURL=../.sourcemap/mp-weixin/app.js.map
