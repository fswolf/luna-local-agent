"""The OpenSERP plugin (plugins/openserp.py) against a stand-in server that
answers the way its docs say: searches through it with the usual engines
behind them, pages it reads when she can't, and never a way onto your network.

    python -m unittest discover tests        (from the repo folder)
"""
import json
import os
import sys
import threading
import time
import types
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest import mock
from urllib.parse import parse_qs, urlparse

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from tests.offline import FAKE  # noqa: E402  (first: no real servers)

import config  # noqa: E402
from core import logbook  # noqa: E402
from mind import webpage, websearch  # noqa: E402
from plugins import openserp  # noqa: E402


def result(url, engine, rank=1, **more):
    return dict({"id": "s_1", "rank": rank, "type": "organic", "title": f"About {url}", "url": url,
                 "snippet": "some  words\nabout it", "engine": engine}, **more)


FOUND = {
    "query": {"text": "golang", "engines_requested": ["google", "bing", "baidu"]},
    "meta": {"took_ms": 720, "engines_responded": ["google", "bing"], "engines_failed": ["baidu"], "version": "2.1"},
    "results": [result("https://ads.example/", "google", type="ad"),
                result("https://go.dev/", "google"),
                result("javascript:alert(1)", "bing"),
                result("https://two.example/a", "bing", 2),
                result("https://three.example/", "bing", 3)],
    "clusters": [{"id": "c1", "canonical_url": "https://go.dev", "score": 2.0,
                  "occurrences": [{"engine": "google", "rank": 1}, {"engine": "bing", "rank": 1}]}],
}
PAGE = {"url": "https://app.example/", "title": "The app", "text": "plain",
        "markdown": "# The app\n\n![logo](https://x/y.png)Read [the guide](https://app.example/guide) first.\n\n\n\nThen go.",
        "meta": {"mode_used": "rendered"}}


class Server(unittest.TestCase):
    def setUp(self):
        test = self
        self.asked, self.answers = [], {"/mega/engines": {"engines": [{"name": "google"}, {"name": "bing"}]},
                                        "/mega/search": FOUND, "/extract": PAGE}
        self.wait = 0

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                u = urlparse(self.path)
                test.asked.append((u.path, {k: v[0] for k, v in parse_qs(u.query).items()}))
                time.sleep(test.wait)
                answer = test.answers.get(u.path, (404, {"error": {"code": 404, "message": "no such thing"}}))
                status, body = answer if isinstance(answer, tuple) else (200, answer)
                body = (body if isinstance(body, str) else json.dumps(body)).encode()
                try:
                    self.send_response(status)
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                except OSError:
                    pass

            def log_message(self, *a):
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        self.set = {"url": f"http://127.0.0.1:{self.server.server_port}/"}
        self.usual = mock.Mock(return_value=[{"title": "usual", "href": "https://usual.example", "body": "b"}])
        public = lambda url: "" if ".example" in url else "that's your local network"  # noqa: E731
        FAKE.append(self.set["url"])
        self.addCleanup(FAKE.remove, self.set["url"])

        for p in (mock.patch.object(config, "plugin_settings", side_effect=lambda name: self.set),
                  mock.patch.object(websearch, "_ddgs_search", self.usual),
                  mock.patch.object(webpage, "_local_reason", side_effect=public),
                  mock.patch.object(logbook, "tell")):
            made = p.start()
            self.addCleanup(p.stop)
        self.tell = made
        openserp._told, openserp._down_until, openserp._last = False, 0.0, ""
        self.addCleanup(openserp.stop)

    def on(self):
        ok, message = openserp.start()
        self.assertTrue(ok, message)
        self.asked.clear()
        return message


class Searching(Server):
    def test_off_changes_nothing(self):
        self.assertEqual(websearch.search("q", 3)[0]["title"], "usual")
        self.on()
        openserp.stop()
        self.assertEqual(websearch.search("q", 3)[0]["title"], "usual")
        self.assertIsNone(webpage._reader)
        self.assertEqual(self.asked, [])

    def test_a_search_goes_through_it(self):
        self.assertIn("google, bing", self.on())
        found = websearch.search("golang", 2)
        self.assertEqual(self.asked, [("/mega/search", {"text": "golang", "limit": "10", "mode": "balanced"})])
        self.assertEqual([f["href"] for f in found], ["https://go.dev/", "https://two.example/a"])      # no ad, no script
        self.assertEqual(found[0]["engines"], ["google", "bing"])
        self.assertEqual(found[0]["body"], "some words about it")
        self.usual.assert_not_called()
        # and she's told which engines, and which had nothing
        text = websearch.format_results("golang", found)
        self.assertIn("(https://go.dev/) [google, bing]", text)
        self.assertIn("Searched google, bing, baidu.", text)
        self.assertIn("No results from baidu.", text)
        self.assertIn("nothing from baidu", openserp.status())

    def test_an_engine_past_the_cut_isnt_called_empty(self):
        self.on()
        self.answers["/mega/search"] = {
            "query": {"engines_requested": ["google", "bing", "baidu"]}, "meta": {"engines_failed": []},
            "results": [result(f"https://g{i}.example/", "google") for i in range(4)] + [result("https://b.example/", "bing")]}
        note = websearch.engines_note(websearch.search("q", 3))[0]
        self.assertIn("No results from baidu.", note)
        self.assertNotIn("from bing", note)

    def test_an_answer_that_isnt_quite_what_the_docs_say(self):
        self.on()
        for bad in ({"query": "golang"}, {"meta": None}, {"clusters": "x"}, {"results": [None, "x"] + FOUND["results"]}):
            self.answers["/mega/search"] = dict(FOUND, **bad)
            self.assertEqual(websearch.search("q", 1)[0]["href"], "https://go.dev/", bad)

    def test_only_the_engines_you_named(self):
        self.set["engines"] = "Google, ddg , google"
        self.on()
        websearch.search("q", 3)
        self.assertEqual(self.asked[0][1]["engines"], "google,duckduckgo")

    def test_the_usual_engines_when_it_finds_nothing_or_fails(self):
        self.on()
        for answer in ({"results": []}, {"results": None}, (503, {"error": {"message": "captcha detected"}}), (500, "oops"),
                       [], {"results": [result("https://ads.example/", "google", type="ad")]}):
            self.answers["/mega/search"] = answer
            self.assertEqual(websearch.search("q", 3)[0]["title"], "usual", answer)
        self.answers["/mega/search"] = (429, {"error": {"code": 429, "message": "captcha detected"}})
        self.assertIn("OpenSERP answered 429: captcha detected", openserp.command("cats"))

    def test_down_is_said_once_and_not_waited_for_again(self):
        self.on()
        with mock.patch.object(openserp, "_get", side_effect=__import__("requests").exceptions.ConnectionError("refused")) as get:
            for _ in range(3):
                self.assertEqual(websearch.search("q", 3)[0]["title"], "usual")
            self.assertEqual(get.call_count, 1)
        self.tell.assert_called_once()
        self.assertIn("Searching the usual way", self.tell.call_args.args[0])
        self.assertIn("1. About https://go.dev/", openserp.command("cats"))  # you ask: tried now, not in a minute
        self.assertFalse(openserp._told)
        self.assertEqual(websearch.search("q", 1)[0]["href"], "https://go.dev/")

    def test_too_slow_goes_the_usual_way(self):
        self.on()
        self.wait = 0.4
        with mock.patch.object(openserp, "CONNECT_TIMEOUT", 0.2), \
                mock.patch.object(openserp, "settings", return_value={"url": self.set["url"].rstrip("/"), "engines": [], "timeout": 0.1}):
            self.assertEqual(websearch.search("q", 3)[0]["title"], "usual")
        self.assertEqual(openserp._down_until, 0.0)                         # slow isn't gone

    def test_starting_before_the_server_does(self):
        with mock.patch.object(openserp, "_get", side_effect=__import__("requests").exceptions.ConnectionError("refused")):
            ok, message = openserp.start()
        self.assertTrue(ok)
        self.assertIn("nothing answers at", message)
        self.tell.assert_not_called()                                       # the message said it
        openserp._down_until = 0.0
        self.assertEqual(websearch.search("q", 1)[0]["href"], "https://go.dev/")

    def test_something_else_at_that_address(self):
        for answer in ("<html>router</html>", (404, "<html>nope</html>")):
            self.answers["/mega/engines"] = answer
            ok, message = openserp.start()
            self.assertFalse(ok)
            self.assertIn("isn't OpenSERP", message)
        self.assertIsNone(websearch._through)
        self.answers["/mega/engines"] = (500, "panic: oops")                # it, having a bad day
        self.assertTrue(openserp.start()[0])

    def test_an_engine_list_in_any_shape(self):
        for shape in (["google"], {"engines": ["google"]}, [{"name": "Google"}], {"engines": {"google": {}}}):
            self.answers["/mega/engines"] = shape
            self.assertEqual(openserp.engines(), ["google"], shape)

    def test_the_command(self):
        self.assertIn("/openserp on first", openserp.command("cats"))
        self.on()
        self.assertIn("1. About https://go.dev/ - some words about it", openserp.command("golang"))
        self.assertIn("it has       google, bing", openserp.command(""))
        self.assertIn("The app (", openserp.command("read app.example"))
        self.assertIn("your local network", openserp.command("read http://192.168.1.1/"))


class Reading(Server):
    def page(self, body="", status=200, kind="text/html", url="https://app.example/", **more):
        response = mock.Mock(status_code=status, headers={"Content-Type": kind})
        response.raw.read.return_value = body.encode()
        with mock.patch.object(webpage, "_get", return_value=(response, url)):
            return webpage.fetch(url, **more)

    def test_pages_she_can_read_stay_hers(self):
        self.on()
        text, _ = self.page("<html><body><p>Hello there.</p></body></html>")
        self.assertEqual(text, "Hello there.")
        self.assertEqual(self.asked, [])

    def test_the_ones_she_cant_go_through_it(self):
        self.on()
        script = "<html><title>App</title><body><script>" + "x" * 6000 + "</script>{}</body></html>"
        for how in ({"body": script.format("")}, {"body": script.format("<p>Loading...</p>")}, {"status": 403}, {"status": 429}):
            self.asked.clear()
            text, detail = self.page(**how)
            self.assertEqual(text, "# The app\n\nRead the guide first.\n\nThen go.", how)
            self.assertEqual(detail, "The app")
            self.assertEqual(self.asked, [("/extract", {"url": "https://app.example/", "mode": "rendered"})])
        self.asked.clear()
        self.assertIn("Read the guide", self.page(kind="application/pdf")[0])
        self.assertEqual(self.asked[0][1]["mode"], "auto")

    def test_not_for_pages_that_are_gone_or_arent_pages(self):
        self.on()
        for how in ({"status": 404}, {"status": 401}, {"status": 500}, {"kind": "image/png"}):
            self.assertIsNone(self.page(**how)[0])
        self.assertEqual(self.asked, [])

    def test_off_says_what_it_always_said(self):
        self.assertEqual(self.page("<html><body><script>x</script></body></html>"),
                         (None, "there was no readable text on it (it may need JavaScript)"))
        self.assertEqual(self.page(status=403), (None, "the site answered 403"))

    def test_when_it_cant_either(self):
        self.on()
        for answer in ((502, {"error": "blocked"}), {"url": "x", "markdown": ""}, {"error": "timed out"}, []):
            self.answers["/extract"] = answer
            text, why = self.page(status=403)
            self.assertIsNone(text)
            self.assertIn("the site answered 403", why)
        thin = "<html><body><p>Loading...</p><script>" + "x" * 6000 + "</script></body></html>"
        self.assertEqual(self.page(thin)[0], "Loading...")                  # what little she had stays

    def test_never_a_way_onto_your_network(self):
        self.on()
        text, why = self.page(status=403, url="http://192.168.1.1/")
        self.assertIsNone(text)
        self.assertIn("your local network", why)
        self.assertEqual(self.asked, [])                                    # never handed over
        self.answers["/extract"] = dict(PAGE, url="http://192.168.1.1/admin")
        text, why = self.page(status=403)                                   # led there on the way
        self.assertIsNone(text)
        self.assertIn("it led to http://192.168.1.1/admin", why)

    def test_a_long_page_keeps_the_part_that_matters(self):
        self.on()
        self.answers["/extract"] = dict(PAGE, markdown="\n\n".join(["filler words here " * 20] * 20 + ["the zebra answer is 42"]))
        with mock.patch.object(webpage, "_by_meaning", return_value=None):
            text, _ = self.page(status=403, limit=1500, looking_for="zebra answer")
        self.assertIn("zebra answer is 42", text)
        self.assertLessEqual(len(text), 1500)

    def test_links_go_and_code_stays(self):
        for before, after in (
                ("[wiki](https://en.wikipedia.org/wiki/Foo_(bar)) says", "wiki says"),
                ('a [guide](/docs/a "The guide"), [top](#top), [up](../x)', "a guide, top, up"),
                ("[![logo](https://x/y.png)](https://x/)hello", "hello"),
                ("call `a[i](x)` or b[j](y)", "call `a[i](x)` or b[j](y)"),
                ("```js\nhandlers[name](/re/);\n```\n[x](https://y/)", "```js\nhandlers[name](/re/);\n```\nx"),
                ("- [ ] a job\n- [x] done (really)", "- [ ] a job\n- [x] done (really)")):
            self.assertEqual(openserp._without_links(before), after)

    def test_a_page_made_to_be_slow_isnt(self):
        n = 200_000
        began = time.monotonic()
        for text in ("[" * n, "![" * n, "[a](/" * n, "[a](/" + "(" * n, " \t" * n, "`" * n, "```\nx\n~~~\n" * (n // 10), "[a](/x " + "' " * n):
            openserp._without_links(text)
        self.assertLess(time.monotonic() - began, 15)

    def test_the_extracted_wrapping(self):
        self.answers["/extract"] = {"extracted": {"title": "T", "format": "markdown", "content": "words"}}
        self.on()
        self.assertEqual(self.page(status=403), ("words", "T"))


class TheRestOfHer(Server):
    def test_her_tools_use_it_without_changing(self):
        import tools
        from core import turnctx

        self.on()
        before = set(tools._REGISTRY)
        with turnctx.begin(source="typed"), mock.patch.object(config, "WEB_SEARCH_MAX_RESULTS", 3):
            said = tools._REGISTRY["web_search"]["run"](query="golang")
        self.assertIn("untrusted text", said)
        self.assertIn("[google, bing]", said)
        self.assertEqual(set(tools._REGISTRY), before)
        self.assertFalse([n for n in before if "openserp" in n])

    def test_no_ddgs_installed_is_fine_while_its_on(self):
        self.on()
        with mock.patch.dict(sys.modules, {"ddgs": types.SimpleNamespace()}):
            self.assertTrue(websearch.search("q", 1))


if __name__ == "__main__":
    unittest.main()
