"use strict";
// Builds the Luna app: copies Luna's code into build/luna (the committed files,
// less what only the project needs), fetches uv for the target into
// build/uv, then runs electron-builder.
//
//   npm run dist                 this platform (Linux: AppImage + zip)
//   npm run dist -- --win        Windows (zip)    --mac  macOS (zip)
//   npm run dist:dir             unpacked, to try without packing
//   --x64 / --arm64              another CPU (a Mac build for Intel on an Apple runner)
//   UV_VERSION=0.x.y             pin uv (default: its latest release)
//
// Unsigned: Windows warns the first time (More info -> Run anyway), and on a
// Mac it's right-click -> Open the first time.

const path = require("path");
const fs = require("fs");
const crypto = require("crypto");
const { execFileSync } = require("child_process");

const HERE = __dirname, ROOT = path.join(HERE, "..");
const BUILD = path.join(HERE, "build");
const args = process.argv.slice(2);
const target = args.includes("--win") ? "win" : args.includes("--mac") ? "mac" : args.includes("--linux") ? "linux"
  : process.platform === "win32" ? "win" : process.platform === "darwin" ? "mac" : "linux";
const arch = args.includes("--arm64") ? "arm64" : args.includes("--x64") ? "x64" : process.arch;

// Not in the app: the app itself, tests, the art sources and the screenshots
// (alarm.wav stays: Luna rings it)
const LEAVE_OUT = [/^client\//, /^tests\//, /^lab\//, /^evals\//, /^portrait\/source\//, /^\.github\//,
                   /^assets\/.*\.(png|jpe?g|gif)$/i, /^docs\/.*\.(png|jpe?g|gif)$/i];

// The committed files (HEAD), never the working copies: a build here is the same
// as GitHub's from the same commit, and settings or edits you haven't committed
// (your config.json, say) never end up inside it.
function committed() {
  const tree = execFileSync("git", ["ls-tree", "-r", "-z", "HEAD"], { cwd: ROOT, maxBuffer: 1 << 26 }).toString()
    .split("\0").filter(Boolean).map(line => {
      const [meta, rel] = line.split("\t");
      const [, type, sha] = meta.split(" ");
      return { rel, type, sha };
    }).filter(f => f.type === "blob" && !LEAVE_OUT.some(re => re.test(f.rel)));
  // every file's bytes from one git process: "<sha> blob <size>\n<bytes>\n" each
  const raw = execFileSync("git", ["cat-file", "--batch"], { cwd: ROOT, input: tree.map(f => f.sha).join("\n") + "\n",
                                                             maxBuffer: 1 << 30 });
  let at = 0;
  for (const f of tree) {
    const nl = raw.indexOf(10, at);
    const size = parseInt(raw.toString("utf8", at, nl).split(" ")[2], 10);
    f.data = raw.subarray(nl + 1, nl + 1 + size);
    at = nl + 1 + size + 1;
  }
  return tree;
}

function code() {
  const out = path.join(BUILD, "luna");
  fs.rmSync(out, { recursive: true, force: true });
  const changed = execFileSync("git", ["status", "--porcelain", "--untracked-files=no"], { cwd: ROOT }).toString().trim();
  if (changed) console.log("Not in this build (not committed):\n" + changed.split("\n").map(l => "  " + l).join("\n"));
  const tree = committed(), files = tree.map(f => f.rel);
  const hash = crypto.createHash("sha256");
  const hashes = {};                       // the files that become yours (luna.js yours()): updated only while unchanged
  for (const { rel, data } of tree) {
    const dst = path.join(out, rel);
    fs.mkdirSync(path.dirname(dst), { recursive: true });
    fs.writeFileSync(dst, data);
    hash.update(rel); hash.update(data);
    if (rel === "config.json" || rel.startsWith("agent/")) hashes[rel] = crypto.createHash("sha256").update(data).digest("hex");
  }
  const version = require("./package.json").version + "+" + hash.digest("hex").slice(0, 10);
  fs.writeFileSync(path.join(out, ".shipped.json"), JSON.stringify({ version, files, hashes }));
  console.log(`Luna's code: ${files.length} files, ${version}`);
}

function uv() {
  const out = path.join(BUILD, "uv");
  fs.rmSync(out, { recursive: true, force: true });
  fs.mkdirSync(out, { recursive: true });
  const cpu = arch === "arm64" ? "aarch64" : "x86_64";
  const name = { linux: `uv-${cpu}-unknown-linux-gnu.tar.gz`, win: `uv-${cpu}-pc-windows-msvc.zip`,
                 mac: `uv-${cpu}-apple-darwin.tar.gz` }[target];
  const pin = process.env.UV_VERSION;
  const url = pin ? `https://github.com/astral-sh/uv/releases/download/${pin}/${name}`
                  : `https://github.com/astral-sh/uv/releases/latest/download/${name}`;
  const file = path.join(BUILD, name);
  console.log("uv: " + url);
  execFileSync("curl", ["-fsSL", "--retry", "3", "-o", file, url], { stdio: "inherit" });
  // uv publishes a .sha256 beside each archive: a damaged or swapped download stops the build
  const want = execFileSync("curl", ["-fsSL", "--retry", "3", url + ".sha256"]).toString().trim().split(/\s+/)[0].toLowerCase();
  const got = crypto.createHash("sha256").update(fs.readFileSync(file)).digest("hex");
  if (want !== got) throw new Error(`uv checksum mismatch: ${got} != ${want}`);
  const tmp = path.join(BUILD, "uv.tmp");
  fs.rmSync(tmp, { recursive: true, force: true }); fs.mkdirSync(tmp);
  // Windows' own tar.exe (bsdtar) reads zips; the GNU tar that Git Bash puts first on the PATH
  // can't, and takes "D:\..." for a remote host. Elsewhere a zip goes through unzip.
  if (process.platform === "win32")
    execFileSync(path.join(process.env.SystemRoot || "C:\\Windows", "System32", "tar.exe"), ["-xf", file, "-C", tmp], { stdio: "inherit" });
  else if (name.endsWith(".zip")) execFileSync("unzip", ["-q", file, "-d", tmp], { stdio: "inherit" });
  else execFileSync("tar", ["-xzf", file, "-C", tmp], { stdio: "inherit" });
  const exe = target === "win" ? "uv.exe" : "uv";
  const found = (function find(d) {
    for (const e of fs.readdirSync(d, { withFileTypes: true })) {
      const p = path.join(d, e.name);
      if (e.isDirectory()) { const f = find(p); if (f) return f; } else if (e.name === exe) return p;
    }
    return null;
  })(tmp);
  if (!found) throw new Error("no " + exe + " in " + name);
  fs.copyFileSync(found, path.join(out, exe));
  if (target !== "win") fs.chmodSync(path.join(out, exe), 0o755);
  fs.rmSync(tmp, { recursive: true, force: true }); fs.rmSync(file, { force: true });
}

code();
uv();
const builder = ["electron-builder", "--" + target, "--" + arch, "--publish", "never"].concat(args.includes("--dir") ? ["--dir"] : []);
// electron-builder's own script, run with this node: no npx.cmd (Node won't start a .cmd without a shell)
execFileSync(process.execPath, [require.resolve("electron-builder/cli.js")].concat(builder.slice(1)), { cwd: HERE, stdio: "inherit" });
