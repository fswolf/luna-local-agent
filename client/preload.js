"use strict";
// The only bridge between the pages and the app, and it's small on purpose:
// the pages can tell they're in the app. Native file dialogs come here later.
const { contextBridge } = require("electron");
contextBridge.exposeInMainWorld("lunaApp", { inApp: true, platform: process.platform });
