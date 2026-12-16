"use strict";
// Finding and starting Luna, for the app (main.js). The same folders and steps
// as the launchers (app/luna.sh, app/Luna.cmd): uv makes Luna a private
// Python in Luna's data folder, then app/bootstrap.py sets up the packages
// (with its setup window) and starts Luna.
//
// Packaged, Luna's code travels inside the app (resources/luna) and is copied
// to the data folder, since Luna writes next to its code (config.json, agent/,
// history/) and an AppImage or a Mac app can't be written to. Only the files
// the app shipped are copied, and only those are ever replaced or removed: your
// settings, memories and anything else you put there are never touched.

const path = require("path");
const fs = require("fs");
const crypto = require("crypto");
const { spawn, spawnSync } = require("child_process");

const WIN = process.platform === "win32", MAC = process.platform === "darwin";

// app/bootstrap.py's data_dir(), the same folder
function dataDir() {
  let d;
  if (WIN) d = path.join(process.env.LOCALAPPDATA || path.join(require("os").homedir(), "AppData", "Local"), "Luna");
  else if (MAC) d = path.join(require("os").homedir(), "Library", "Application Support", "Luna");
  else d = path.join(process.env.XDG_DATA_HOME || path.join(require("os").homedir(), ".local", "share"), "luna");
  fs.mkdirSync(d, { recursive: true });
  return d;
}

// --- Luna's code -------------------------------------------------------------
const LIST = ".shipped.json";       // what the app put there: [paths], and its version

function readJson(p, fallback) {
  try { return JSON.parse(fs.readFileSync(p, "utf8")); } catch { return fallback; }
}

// The files Luna ships as a starting point that are then yours to change: the
// settings, the agent file and the moods file. A first run
// puts them there; an update never replaces or removes them.
const YOURS = new Set(["config.json", "agent/agent.json", "agent/moods.json"]);
const yours = rel => YOURS.has(rel);

// resources/luna -> <data>/app, when the app has a newer copy than the one there
function syncCode(from, to, log) {
  const shipped = readJson(path.join(from, LIST), null);
  if (!shipped) throw new Error("this app has no copy of Luna in it (resources/luna)");
  const have = readJson(path.join(to, LIST), { version: "", files: [] });
  if (have.version === shipped.version && fs.existsSync(path.join(to, "launch.py"))) return false;
  log(`Updating Luna's files (${have.version || "first run"} -> ${shipped.version})`);
  for (const rel of shipped.files) {
    const dst = path.join(to, rel);
    if (yours(rel) && fs.existsSync(dst)) continue;
    fs.mkdirSync(path.dirname(dst), { recursive: true });
    fs.copyFileSync(path.join(from, rel), dst);
    if (!WIN && /\.(sh|command|py)$/.test(rel)) fs.chmodSync(dst, 0o755);
  }
  const now = new Set(shipped.files);
  for (const rel of have.files || []) {           // files a newer version no longer has
    if (now.has(rel) || yours(rel)) continue;
    try { fs.unlinkSync(path.join(to, rel)); } catch { /* already gone */ }
  }
  fs.writeFileSync(path.join(to, LIST), JSON.stringify(shipped));
  return true;
}

// --- uv and Luna's Python ----------------------------------------------------
function uvEnv(data) {
  // uv keeps its Python and downloads in Luna's folder too, never anywhere else
  return { UV_PYTHON_INSTALL_DIR: path.join(data, "python"), UV_CACHE_DIR: path.join(data, "cache"),
           UV_PYTHON_PREFERENCE: "only-managed" };
}

function findUv(data, resources) {
  const name = WIN ? "uv.exe" : "uv";
  const shipped = resources && path.join(resources, "uv", name);
  const mine = path.join(data, "uv", name);
  if (shipped && fs.existsSync(shipped)) {
    // copied out once: the AppImage's copy disappears with the AppImage's mount
    const same = fs.existsSync(mine) && fs.statSync(mine).size === fs.statSync(shipped).size;
    if (!same) { fs.mkdirSync(path.dirname(mine), { recursive: true }); fs.copyFileSync(shipped, mine); if (!WIN) fs.chmodSync(mine, 0o755); }
    return mine;
  }
  if (fs.existsSync(mine)) return mine;           // the launchers fetched one before
  const which = spawnSync(WIN ? "where" : "which", ["uv"], { encoding: "utf8" });
  return which.status === 0 ? which.stdout.split(/\r?\n/)[0].trim() : null;
}

function venvPython(venv) {
  return WIN ? path.join(venv, "Scripts", "python.exe") : path.join(venv, "bin", "python");
}

// Luna's Python: the one its installer set up (install.json), or a private one
// made with uv in the data folder, like app/luna.sh does. For an install of
// your own (a Luna folder, or the project folder) it also looks where
// start.sh does; the app's own copy only ever uses its own.
async function python(root, data, resources, log, yours) {
  const home = require("os").homedir();
  const known = [readJson(path.join(root, "install.json"), {}).venv_python];
  if (yours) known.push(process.env.VIRTUAL_ENV && venvPython(process.env.VIRTUAL_ENV),
                        ...[path.join(home, "luna-ai-venv"), path.join(home, "ai-voice-venv"), path.join(root, "ai-voice-venv"),
                            path.join(root, "venv"), path.join(root, ".venv")].map(venvPython));
  const found = known.find(p => p && fs.existsSync(p));
  if (found) return found;
  const venv = path.join(data, "venv"), py = venvPython(venv);
  if (fs.existsSync(py)) return py;
  const uv = findUv(data, resources);
  if (!uv) throw new Error("uv isn't here to make Luna's Python (this app should carry it)");
  log("Getting Luna's own Python (first run only, a minute or two)...");
  fs.rmSync(venv, { recursive: true, force: true });      // half-made by a run that was stopped
  await run(uv, ["venv", "--quiet", "--python", "3.12", "--seed", venv], { env: { ...process.env, ...uvEnv(data) } });
  if (!fs.existsSync(py)) throw new Error("uv didn't make Luna's Python (no internet?)");
  return py;
}

function run(cmd, args, opts) {
  return new Promise((ok, fail) => {
    const p = spawn(cmd, args, { ...opts, stdio: ["ignore", "pipe", "pipe"], windowsHide: true });
    let err = "";
    p.stderr.on("data", d => { err += d; });
    p.on("error", fail);
    p.on("close", code => code === 0 ? ok() : fail(new Error(`${path.basename(cmd)} failed (${code}): ${err.trim().slice(-400)}`)));
  });
}

// --- your own Luna folder ---------------------------------------------------------
// The app can run a Luna you already have (a git clone, ~/luna-ai) instead of
// its own copy: its settings, memories and Python, as they are. Named by
// --luna-folder=PATH, or by a file called luna-folder in the data folder
// holding the path (one line, ~ allowed). Null when neither names a Luna.
function lunaFolder(data, argv) {
  const arg = argv.find(a => a.startsWith("--luna-folder="));
  let p = arg ? arg.slice("--luna-folder=".length) : "";
  if (!p) { try { p = fs.readFileSync(path.join(data, "luna-folder"), "utf8").split(/\r?\n/)[0]; } catch { /* none */ } }
  p = p.trim().replace(/^["']|["']$/g, "");
  if (!p) return null;
  if (p === "~" || p.startsWith("~/") || p.startsWith("~\\")) p = path.join(require("os").homedir(), p.slice(1));
  p = path.resolve(p);
  return fs.existsSync(path.join(p, "launch.py")) ? p : null;
}

// --- where Luna's pages are --------------------------------------------------
function monitorUrl(root) {
  let port = 8792;
  for (const name of ["config.json", "config.example.json"]) {
    const n = parseInt((readJson(path.join(root, name), {}).monitor || {}).port, 10);
    if (n) { port = n; break; }
  }
  return `http://127.0.0.1:${port}`;
}

module.exports = { yours, dataDir, syncCode, python, uvEnv, monitorUrl, readJson, lunaFolder };
