"use strict";
// The app's side of web/shell_window.py: Luna asks here for its pages to open
// in the app's windows instead of a browser. 127.0.0.1 only, and every call
// carries the token the app handed Luna (LUNA_SHELL_TOKEN), so nothing else
// on the machine can open windows through it.
//
//   POST /open  {url, width, height, profile} -> {id}   open, or bring to the front
//   POST /wait  {id} -> {open}                          returns when it closes (or after a minute)
//   POST /close {id}                                    close it
//   POST /ping                                          the app is still here
//   POST /quit                                          Luna is quitting: the app closes

const http = require("http");
const crypto = require("crypto");

function startShellServer({ open, close, isOpen, onClosed, onQuit }) {
  const token = crypto.randomBytes(24).toString("hex");
  const waiting = new Map();                 // id -> [res]
  onClosed(id => {
    for (const res of waiting.get(id) || []) reply(res, 200, { open: false });
    waiting.delete(id);
  });
  const server = http.createServer((req, res) => {
    if (req.method !== "POST" || req.headers["x-luna-shell"] !== token) return reply(res, 403, { error: "no" });
    let body = "";
    req.on("data", d => { body += d; if (body.length > 65536) req.destroy(); });
    req.on("end", () => {
      let data = {};
      try { data = JSON.parse(body || "{}"); } catch { return reply(res, 400, { error: "not JSON" }); }
      if (req.url === "/ping") return reply(res, 200, { ok: true });
      if (req.url === "/quit") { reply(res, 200, { ok: true }); if (onQuit) setImmediate(onQuit); return; }
      if (req.url === "/open") {
        const id = open(String(data.url || ""), +data.width || 900, +data.height || 900, String(data.profile || ""));
        return id ? reply(res, 200, { id }) : reply(res, 400, { error: "not one of Luna's pages" });
      }
      const id = String(data.id || "");
      if (req.url === "/close") { close(id); return reply(res, 200, { ok: true }); }
      if (req.url === "/wait") {
        if (!isOpen(id)) return reply(res, 200, { open: false });
        const list = waiting.get(id) || [];
        list.push(res); waiting.set(id, list);
        const t = setTimeout(() => {               // a minute at most: shell_window.py asks again
          const l = waiting.get(id) || []; const i = l.indexOf(res);
          if (i >= 0) { l.splice(i, 1); reply(res, 200, { open: true }); }
        }, 60000);
        res.on("close", () => clearTimeout(t));
        return;
      }
      reply(res, 404, { error: "unknown" });
    });
  });
  return new Promise(ok => server.listen(0, "127.0.0.1", () => ok({ server, token, url: `http://127.0.0.1:${server.address().port}` })));
}

function reply(res, code, data) {
  if (res.writableEnded) return;
  res.writeHead(code, { "Content-Type": "application/json" });
  res.end(JSON.stringify(data));
}

module.exports = { startShellServer };
