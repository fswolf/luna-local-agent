"use strict";
// Luna's desktop app. A shell around Luna, not a copy of its pages: it starts
// Luna (setting it up on first run, app/bootstrap.py) and shows the pages Luna
// already serves - chat, settings, the portrait - in windows of its own.
// Where the model is, the Connect page asks the first time; nothing else to set.
//
// Luna asks for its windows through web/shell_window.py (shellserver.js): the
// chat, setup and connect pages share the main window; the others (portrait,
// pose studio, live monitor) each get their own. Closing the main window hides
// it and Luna keeps running (its tray icon opens it again); Luna quitting (Exit
// in its menu or tray, /quit) closes the app. Before Luna is up, closing quits.

const { app, BrowserWindow, Menu, shell, nativeTheme } = require("electron");
const path = require("path");
const fs = require("fs");
const { spawn } = require("child_process");
const luna = require("./luna");
const { startShellServer } = require("./shellserver");

const MAIN_PROFILES = new Set(["luna-chat", "luna-setup", "luna-connect"]);
const BG = "#0e0a16";                       // the purple theme's page, so no white flash

if (!app.requestSingleInstanceLock()) { app.quit(); }

let mainWin = null, mainId = null, quitting = false, lunaSeen = false;
let ROOT = null, BASE = null, yours = false;
const wins = new Map();                     // id -> {win, profile}
const closedListeners = [];
let nextId = 1;

const local = u => { try { const x = new URL(u); return (x.protocol === "http:") && ["127.0.0.1", "localhost"].includes(x.hostname); } catch { return false; } };

function guard(win) {
  // Luna's own pages stay in the app; anything else opens in the browser
  win.webContents.setWindowOpenHandler(({ url }) => {
    if (local(url)) { openPage(url, 1000, 900, "luna-extra-" + nextId); return { action: "deny" }; }
    if (/^https?:/.test(url)) shell.openExternal(url);
    return { action: "deny" };
  });
  win.webContents.on("will-navigate", (e, url) => {
    if (!local(url) && !url.startsWith("file:")) { e.preventDefault(); if (/^https?:/.test(url)) shell.openExternal(url); }
  });
}

// Each window gets its own session, the way Luna gives each browser window its own
// profile. Chromium lets one session hold 6 connections to a server, and every Luna
// page keeps one open waiting for news (the portrait two): shared, a few windows
// use them all up, and a page opened next waits (the settings page's agent file
// came up empty until Reload).
function partitionFor(profile) {
  return /^luna-[a-z0-9-]+$/.test(profile || "") && !profile.startsWith("luna-extra-")
    ? "persist:" + profile : "luna-extra";            // a link opened from a page: one shared, kept in memory
}

function windowFor(width, height, title, profile) {
  const win = new BrowserWindow({
    width, height, minWidth: 360, minHeight: 400, title: title || "Luna", backgroundColor: BG, show: false,
    icon: path.join(__dirname, "icon.png"), autoHideMenuBar: true,
    webPreferences: { contextIsolation: true, nodeIntegration: false, sandbox: true, partition: partitionFor(profile),
                      preload: path.join(__dirname, "preload.js"), devTools: !app.isPackaged },
  });
  win.once("ready-to-show", () => win.show());
  guard(win);
  return win;
}

function closedId(id) { for (const fn of closedListeners) fn(id); }

// Luna asked for a page: the main window for chat, setup and connect, else a window per profile
function openPage(url, width, height, profile) {
  if (!local(url)) return null;
  if (MAIN_PROFILES.has(profile)) {
    if (mainId) { const old = mainId; mainId = null; closedId(old); }   // that page is gone from it
    const id = String(nextId++);
    mainId = id;
    mainWin.loadURL(url);
    if (mainWin.isMinimized()) mainWin.restore();
    mainWin.show(); mainWin.focus();
    return id;
  }
  for (const [id, w] of wins) {
    if (w.profile === profile && !w.win.isDestroyed()) {
      if (w.win.webContents.getURL() !== url) w.win.loadURL(url);
      if (w.win.isMinimized()) w.win.restore();
      w.win.focus();
      return id;
    }
  }
  const id = String(nextId++);
  const win = windowFor(width, height, null, profile);
  wins.set(id, { win, profile });
  win.on("closed", () => { wins.delete(id); closedId(id); });
  win.loadURL(url);
  return id;
}

function closePage(id) {
  if (id === mainId) { mainId = null; closedId(id); return; }   // the main window stays
  const w = wins.get(id);
  if (w && !w.win.isDestroyed()) w.win.close();
}

const isOpen = id => id === mainId || (wins.has(id) && !wins.get(id).win.isDestroyed());

// --- the loading page ------------------------------------------------------------
function status(text, failed) {
  if (!mainWin || mainWin.isDestroyed()) return;
  const url = mainWin.webContents.getURL();
  if (!url.startsWith("file:")) return;
  mainWin.webContents.executeJavaScript(`window.setStatus(${JSON.stringify(String(text))}, ${!!failed})`).catch(() => {});
}

async function answers(url, ms = 1500) {
  try { const r = await fetch(url, { signal: AbortSignal.timeout(ms) }); return r.ok; } catch { return false; }
}

// --- starting Luna --------------------------------------------------------------------
async function start(shellUrl, token) {
  const data = luna.dataDir();
  const folder = luna.lunaFolder(data, process.argv);
  let agent = null;                                    // the app's own copy keeps Luna's folder in Documents
  if (folder) {
    ROOT = folder; yours = true;                       // a Luna of your own, as it is (no copy, no setup)
  } else if (app.isPackaged) {
    ROOT = path.join(data, "app");
    agent = luna.agentDir(app.getPath("documents"));
    luna.moveOldAgent(ROOT, agent, status);
    luna.syncCode(path.join(process.resourcesPath, "luna"), ROOT, agent, status);
  } else {
    ROOT = path.join(__dirname, ".."); yours = true;    // from the project folder: the code right here
  }
  BASE = luna.monitorUrl(ROOT);
  if (await answers(BASE + "/chat/state")) {           // already running (started some other way)
    lunaSeen = true;
    openPage(BASE + "/chat/", 900, 980, "luna-chat");
    return;
  }
  status("Getting Luna ready...");
  const py = await luna.python(ROOT, data, app.isPackaged ? process.resourcesPath : null, status, yours);
  status("Starting Luna...");
  const env = { ...process.env, ...luna.uvEnv(data), LUNA_SHELL: shellUrl, LUNA_SHELL_TOKEN: token,
                PYTHONUNBUFFERED: "1", ...(agent ? { LUNA_AGENT_DIR: agent } : {}) };
  const log = fs.openSync(path.join(data, "app.log"), "a");
  // The app's own copy: bootstrap sets Luna up if it needs to (its setup page
  // comes here), then starts it. A Luna of your own is installed already, so
  // it's started straight away (no setup run over your install).
  const script = yours ? ["launch.py"] : ["app", "bootstrap.py"];
  const boot = spawn(py, [path.join(ROOT, ...script), ...(yours ? ["--web"] : [])],
                     { cwd: ROOT, env, windowsHide: true, stdio: ["ignore", log, log] });
  boot.on("error", e => status("Couldn't start Luna: " + e.message, true));
  boot.on("exit", code => { if (code && !lunaSeen) status(`Luna didn't start (code ${code}). The log is ${path.join(data, "app.log")}`, true); });
}

// Luna quit (Exit in its menu or tray, /quit): it says so (shellserver /quit) and
// the app goes at once. This catches the rest: a crash, or a Luna that couldn't say.
function lunaQuit() {
  if (quitting) return;
  quitting = true;
  for (const w of BrowserWindow.getAllWindows()) w.hide();
  app.quit();
}

// Slow on purpose: a quit is already instant, and a busy Luna (a model loading,
// a long tool) can be slow to answer for a few seconds without being gone.
function watch() {
  let misses = 0;
  setInterval(async () => {
    if (!BASE || quitting) return;
    if (await answers(BASE + "/chat/state", 3000)) { lunaSeen = true; misses = 0; return; }
    if (lunaSeen && ++misses >= 3) lunaQuit();
  }, 3000);
}

async function quitLuna() {
  if (!BASE || !(await answers(BASE + "/chat/state"))) return;
  try {
    await fetch(BASE + "/chat/say", { method: "POST", headers: { "Content-Type": "application/json" },
                                      body: JSON.stringify({ text: "/quit" }), signal: AbortSignal.timeout(3000) });
  } catch { /* gone already */ }
  for (let i = 0; i < 20 && await answers(BASE + "/chat/state"); i++) await new Promise(r => setTimeout(r, 500));
}

// Started again: Luna opens its chat (as its tray icon would), so Luna knows the
// window's open; before Luna's up, the loading window comes to the front.
app.on("second-instance", async () => {
  if (!mainWin) return;
  if (lunaSeen && BASE) {
    try {
      const r = await fetch(BASE + "/chat/tray", { method: "POST", headers: { "Content-Type": "application/json" },
                                                    body: JSON.stringify({ action: "chat" }), signal: AbortSignal.timeout(3000) });
      if (r.ok) return;
    } catch { /* not answering: show what's there */ }
  }
  if (mainWin.isMinimized()) mainWin.restore();
  mainWin.show(); mainWin.focus();
});

app.whenReady().then(async () => {
  Menu.setApplicationMenu(null);
  nativeTheme.themeSource = "dark";
  mainWin = windowFor(900, 980, "Luna", "luna-chat");
  mainWin.loadFile(path.join(__dirname, "loading.html"));
  mainWin.on("close", async e => {
    if (quitting) return;
    e.preventDefault();
    if (lunaSeen && await answers(BASE + "/chat/state")) {
      // Luna's up: the window goes, Luna stays (its tray icon opens it again).
      // Luna hears its chat window closed; with no tray icon it quits, and the app with it.
      mainWin.hide();
      if (mainId) { const id = mainId; mainId = null; closedId(id); }
      return;
    }
    quitting = true;                                    // not up yet: Luna first, then the app
    status("Closing Luna...");
    await quitLuna();
    app.quit();
  });
  const { token, url } = await startShellServer({ open: openPage, close: closePage, isOpen, onClosed: fn => closedListeners.push(fn), onQuit: lunaQuit });
  if (process.env.LUNA_APP_DEBUG) console.log(`shell ${url} ${token}`);
  watch();
  try { await start(url, token); }
  catch (e) { status("Luna couldn't start: " + e.message, true); }
});

app.on("window-all-closed", () => app.quit());
