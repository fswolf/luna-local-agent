"""Opens one web page in a headless browser and reports what happened
(tools/page.py's try_page, and the page tests a web check runs).

Run on its own, by the harness, so a page that hangs can't hang Luna:

    python tools/page_runner.py < request.json > result.json

The request:
    url       file:///... or http://localhost:PORT/...
    root      the folder file:// may load from (the page's project)
    steps     ["hold ArrowRight 1000", "press Space", "click #start",
               "click 120,300", "type hello", "wait 500"]
    watch     JavaScript expressions read before and after the steps
    expect    JavaScript expressions that must be true after them
    shots     true: a before/after screenshot, side by side, as a JPEG data URL

Nothing leaves the machine: every request that isn't the root folder,
data:, blob: or localhost is blocked and listed.
"""
import base64
import json
import os
import re
import sys
from urllib.parse import unquote, urlparse

WIDTH, HEIGHT = 800, 600
SETTLE_MS = 500          # after the page loads, before anything is read
MAX_WAIT_MS = 10000      # one hold or wait
MAX_STEPS = 20
LOCAL_HOSTS = ("localhost", "127.0.0.1", "[::1]", "::1")

# a value as text: NaN and undefined stay readable (JSON would make them null)
_READ = """(expr) => {
  let v;
  try { v = (0, eval)(expr); } catch (e) { return "error: " + (e && e.message || e); }
  if (typeof v === "function") return "a function";
  if (v === undefined || v === null || typeof v !== "object") return String(v);
  try { const s = JSON.stringify(v); return s.length > 300 ? s.slice(0, 300) + "..." : s; }
  catch (e) { return String(v); }
}"""


def _allowed(url, root):
    u = urlparse(url)
    if u.scheme in ("data", "blob", "about"):
        return True
    if u.scheme == "file":
        path = os.path.realpath(unquote(u.path))
        return path == root or path.startswith(root + os.sep)
    if u.scheme in ("http", "https", "ws", "wss"):
        return (u.hostname or "") in LOCAL_HOSTS
    return False


STEPS = "hold, press, type, click, wait"


def step_problem(text):
    """What's wrong with how a step is written, or '' (no browser needed: tools/page.py checks a
    project's page tests with it, so a test that can never run isn't taken for a bug in the code)."""
    parts = str(text).strip().split(None, 1)
    if not parts:
        return "empty step"
    verb, rest = parts[0].lower(), (parts[1] if len(parts) > 1 else "").strip()
    if verb == "hold" and not re.fullmatch(r"(\S+)\s+(\d+)", rest):
        return "hold needs a key and milliseconds: hold ArrowRight 1000"
    if verb == "press" and not rest:
        return "press needs a key: press Space"
    if verb == "wait" and not rest.isdigit():
        return "wait needs milliseconds: wait 500"
    if verb not in ("hold", "press", "type", "click", "wait"):
        return f"unknown step {verb!r} ({STEPS})"
    return ""


def _step(page, text):
    """Do one step; '' when done, else why not."""
    problem = step_problem(text)
    if problem:
        return problem
    parts = str(text).strip().split(None, 1)
    verb, rest = parts[0].lower(), (parts[1] if len(parts) > 1 else "").strip()
    if verb == "hold":
        m = re.fullmatch(r"(\S+)\s+(\d+)", rest)
        page.keyboard.down(m.group(1))
        page.wait_for_timeout(min(int(m.group(2)), MAX_WAIT_MS))
        page.keyboard.up(m.group(1))
    elif verb == "press":
        page.keyboard.press(rest)
    elif verb == "type":
        page.keyboard.type(rest)
    elif verb == "click":
        m = re.fullmatch(r"(\d+)\s*,\s*(\d+)", rest)
        if m:
            page.mouse.click(int(m.group(1)), int(m.group(2)))
        elif rest:
            page.click(rest, timeout=3000)
        else:
            page.mouse.click(WIDTH // 2, HEIGHT // 2)
    elif verb == "wait":
        page.wait_for_timeout(min(int(rest), MAX_WAIT_MS))
    return ""


def _side_by_side(browser, before, after):
    """One JPEG of the two screenshots, labelled, as a data URL."""
    page = browser.new_page(viewport={"width": WIDTH + 20, "height": HEIGHT // 2 + 40})
    imgs = "".join(
        f'<figure><figcaption>{label}</figcaption><img src="data:image/png;base64,{base64.b64encode(shot).decode()}">'
        "</figure>" for label, shot in (("before the steps", before), ("after the steps", after)))
    page.set_content(
        "<style>body{margin:0;display:flex;gap:10px;padding:5px;background:#222;font:14px sans-serif;color:#eee}"
        f"figure{{margin:0}}img{{width:{WIDTH // 2}px;display:block}}figcaption{{padding:2px}}</style>" + imgs)
    jpeg = page.screenshot(type="jpeg", quality=75)
    page.close()
    return "data:image/jpeg;base64," + base64.b64encode(jpeg).decode()


def run(req):
    from playwright.sync_api import sync_playwright

    url, root = req["url"], os.path.realpath(req.get("root") or "/nonexistent")
    out = {"errors": [], "console": [], "failed": [], "blocked": [], "steps": [], "before": {}, "after": {},
           "expect": {}, "title": "", "image": ""}
    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True)
        try:
            context = browser.new_context(viewport={"width": WIDTH, "height": HEIGHT}, service_workers="block")

            def route(r):
                if _allowed(r.request.url, root):
                    return r.continue_()
                out["blocked"].append(r.request.url[:200])
                return r.abort()
            context.route("**/*", route)
            page = context.new_page()
            page.on("pageerror", lambda e: out["errors"].append(str(e)[:500]))
            # "Failed to load resource" is the browser repeating a file that didn't load (listed
            # under failed) or one blocked on purpose (listed under blocked): not said twice
            page.on("console", lambda m: m.type in ("error", "warning")
                    and not m.text.startswith("Failed to load resource")
                    and out["console"].append(f"{m.type}: {m.text[:300]}"))
            page.on("requestfailed", lambda r: r.url[:200] not in out["blocked"] and out["failed"].append(
                f"{r.url[:200]} ({r.failure})"))
            page.on("response", lambda r: r.status >= 400 and out["failed"].append(f"{r.url[:200]} ({r.status})"))
            try:
                page.goto(url, wait_until="load", timeout=15000)
            except Exception as e:
                out["errors"].append(f"the page didn't load: {e}"[:500])
                return out
            page.wait_for_timeout(SETTLE_MS)
            out["title"] = page.title()
            watch = [str(w) for w in req.get("watch") or []][:10]
            out["before"] = {w: page.evaluate(_READ, w) for w in watch}
            before = page.screenshot() if req.get("shots") else b""
            for s in [str(s) for s in req.get("steps") or []][:MAX_STEPS]:
                try:
                    why = _step(page, s)
                except Exception as e:
                    why = str(e).splitlines()[0][:200]
                out["steps"].append([s, why])
            page.wait_for_timeout(100)
            out["after"] = {w: page.evaluate(_READ, w) for w in watch}
            for e in [str(e) for e in req.get("expect") or []][:10]:
                got = page.evaluate(_READ, f"Boolean({e})")
                out["expect"][e] = got if got.startswith("error:") else got == "true"
            if req.get("shots"):
                out["image"] = _side_by_side(browser, before, page.screenshot())
        finally:
            browser.close()
    return out


def main():
    req = json.load(sys.stdin)
    try:
        out = run(req)
    except Exception as e:
        out = {"fatal": f"{type(e).__name__}: {e}"[:800]}
    json.dump(out, sys.stdout)


if __name__ == "__main__":
    if sys.argv[1:] == ["--probe"]:
        # can a browser start here? (tools/page.py available())
        from playwright.sync_api import sync_playwright
        with sync_playwright() as pw:
            pw.chromium.launch(headless=True).close()
        print("ok")
    else:
        main()
