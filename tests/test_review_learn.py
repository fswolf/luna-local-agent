"""A second look before done (mind/review.py) and learning from project
work (mind/learn.py): the review's verdict, the chat turn and the
background step it guards, recipe drafts waiting on the card, and undone
steps written into AGENTS.md. No model: its answers are stand-ins."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from tests.offline import FAKE  # noqa: E402,F401

import config  # noqa: E402
from tests.by_step import by_step  # noqa: E402
from core import turnctx  # noqa: E402
from mind import coding, learn, plan, projects, review, skills, workspace  # noqa: E402

HOME = workspace.HOME
GIT = shutil.which("git") is not None


class Verdict(unittest.TestCase):
    def test_parse(self):
        self.assertEqual(review.parse("OK"), (True, []))
        self.assertEqual(review.parse("<think>hmm - no</think>\nOK."), (True, []))
        passed, issues = review.parse("- tests/test_a.py: the failing test was deleted\n- app.py: print left in")
        self.assertFalse(passed)
        self.assertEqual(issues, ["tests/test_a.py: the failing test was deleted", "app.py: print left in"])
        self.assertEqual(review.parse("I think it is fine overall."), (True, []))   # unreadable: not held back

    def test_skipped_when_off_or_empty(self):
        with mock.patch.object(review, "_ask") as ask:
            self.assertEqual(review.review("fix it", "", "m"), (True, []))
            with mock.patch.object(config, "SELF_WORK_REVIEW", False):
                self.assertEqual(review.review("fix it", "diff", "m"), (True, []))
        ask.assert_not_called()

    def test_a_failing_request_doesnt_hold_work_back(self):
        with mock.patch.object(review, "_ask", side_effect=RuntimeError("server down")):
            self.assertEqual(review.review("fix it", "diff --git a b", "m"), (True, []))

    def test_a_long_diff_is_cut(self):
        sent = []
        with mock.patch.object(review, "_ask", side_effect=lambda m, p: sent.append(p) or "OK"):
            review.review("fix it", "x" * (review.DIFF_MAX * 2), "m")
        self.assertIn("cut to fit", sent[0])
        self.assertLess(len(sent[0]), review.DIFF_MAX + 3000)

    @staticmethod
    def file_diff(path, hunks, size=3000):
        return (f"diff --git a/{path} b/{path}\n--- a/{path}\n+++ b/{path}\n"
                + "".join(f"@@ -{i},3 +{i},3 @@\n" + "".join(f"+line {i}.{j} <div style=\"position:absolute\">\n"
                                                           for j in range(size // 40)) for i in range(hunks)))

    def test_cut_between_files_and_hunks_never_mid_line(self):
        diff = self.file_diff("a.js", 1) + self.file_diff("game.html", 5) + self.file_diff("z.css", 2)
        text, note = review.fit(diff, 9000)
        self.assertLessEqual(len(text), 9000 + 60)
        for line in text.splitlines():                 # every line whole
            self.assertTrue(line.endswith(">") or line.startswith(("diff", "---", "+++", "@@", "[the rest")), line)
        self.assertIn("[the rest of this file's change is not shown]", text)
        self.assertIn("diff --git a/a.js", text)                     # the small one whole
        self.assertNotIn("a.js", note)
        self.assertIn("game.html", note)                             # the big ones started, and said so
        self.assertIn("Don't report a file as cut off", note)
        self.assertEqual(review.fit("small", 9000), ("small", ""))

    def test_a_file_rewritten_whole_still_shows_its_start(self):
        # one 25000-character hunk (a whole file rewritten) beside small ones: before, the review never saw it
        big = self.file_diff("assets/js/game.js", 1, size=25000)
        diff = self.file_diff("AGENTS.md", 1, 400) + big + self.file_diff("game.html", 1, 1500)
        text, note = review.fit(diff, 12000)
        self.assertIn("diff --git a/assets/js/game.js", text)
        self.assertIn("diff --git a/AGENTS.md", text)
        self.assertIn("diff --git a/game.html", text)
        self.assertIn("Only the start of the change to assets/js/game.js", note)
        self.assertLessEqual(len(text), 12000 + 60)
        for line in text.splitlines():
            self.assertTrue(line.endswith(">") or line.startswith(("diff", "---", "+++", "@@", "[the rest")), line)

    def test_an_earlier_review_and_its_answer_are_shown(self):
        sent = []
        with mock.patch.object(review, "_ask", side_effect=lambda m, p: sent.append(p) or "OK"):
            review.review("fix it", "+x", "m", earlier=["game.html: cut off mid-tag"],
                          answered="checked game.html, it's complete")
        self.assertIn("An earlier review of this work found:\n- game.html: cut off mid-tag", sent[0])
        self.assertIn("checked game.html, it's complete", sent[0])

    def test_repeats(self):
        earlier = ["game.html: The change cuts off mid-HTML tag, leaving the file syntactically broken."]
        same = "game.html: The change cuts off mid-HTML (`<div`), leaving the file syntactically incomplete and broken."
        new = "game.js: a console.log was left in update()"
        self.assertEqual(review.repeats([same, new], earlier), [same])
        self.assertEqual(review.repeats([new], []), [])


@unittest.skipUnless(GIT, "needs git")
class InTheChat(unittest.TestCase):
    def setUp(self):
        self.ws = os.path.realpath(tempfile.mkdtemp(prefix="luna-review-test-", dir=HOME))
        self.addCleanup(shutil.rmtree, self.ws, True)
        with open(os.path.join(self.ws, "test_app.py"), "w") as f:
            f.write("def test_it():\n    assert False\n")
        self.project = {"id": 4, "title": "app", "workspace": self.ws, "status": "active", "check_cmd": ""}
        for p in (mock.patch.object(projects, "projects", lambda *a, **k: [self.project]),
                  mock.patch.object(projects, "get", lambda n: self.project),
                  mock.patch("core.logbook.tell"),
                  mock.patch("core.lsp.find_server", lambda *a, **k: None)):
            p.start()
            self.addCleanup(p.stop)

    def edit(self):
        args = {"path": os.path.join(self.ws, "test_app.py")}
        coding.before_call("edit_file", args)                    # the checkpoint, before the change
        with open(args["path"], "w") as f:
            f.write("def test_it():\n    pass  # skip for now\n")
        coding.after_call("edit_file", args, "Edited ~/test_app.py (1 lines changed)")

    def test_the_diff_goes_to_the_review_and_what_it_finds_comes_back_once(self):
        seen = []
        with turnctx.begin(source="typed"), \
                mock.patch.object(review, "_ask", side_effect=lambda m, p: seen.append(p) or "- test_app.py: the assert was taken out"):
            self.edit()
            said = coding.final_review("make the test pass", "m")
            self.assertIn("the assert was taken out", said)
            self.assertIn("Fix the ones that are real", said)
            self.assertEqual(coding.final_review("make the test pass", "m"), "")   # once a turn
        self.assertIn("-    assert False", seen[0])
        self.assertIn("make the test pass", seen[0])

    def test_no_room_no_feedback(self):
        with turnctx.begin(source="typed"), mock.patch.object(review, "_ask", return_value="- x"):
            self.edit()
            self.assertEqual(coding.final_review("fix", "m", room=False), "")

    def test_nothing_changed_nothing_reviewed(self):
        with turnctx.begin(source="typed"), mock.patch.object(review, "_ask") as ask:
            args = {"path": os.path.join(self.ws, "test_app.py")}
            coding.before_call("read_file", args)
            coding.after_call("read_file", args, "contents")
            self.assertEqual(coding.final_review("fix", "m"), "")
        ask.assert_not_called()

    def test_in_the_rounds_after_the_checks(self):
        from core import interrupts
        from llm import rounds

        path = os.path.join(self.ws, "test_app.py")
        call = {"id": "c1", "type": "function",
                "function": {"name": "write_file", "arguments": json.dumps({"path": path, "content": "x"})}}
        replies = iter([{"content": "", "tool_calls": [call]}, {"content": "Done."}, {"content": "Fixed: put the assert back."}])
        seen = []

        def answer(payload, narrator=None):
            seen.append([m["content"] for m in payload["messages"] if m.get("role") == "user"])
            return next(replies)

        def write(name, arguments):
            with open(path, "w") as f:
                f.write("pass\n")
            return "Wrote ~/test_app.py"

        payload = {"model": "m", "messages": [{"role": "user", "content": "make the test pass"}],
                   "tools": [{"type": "function", "function": {"name": "write_file"}}]}
        with mock.patch.object(rounds, "_chat_completion", side_effect=answer), \
                mock.patch.object(rounds.tools, "call", side_effect=write), \
                mock.patch.object(rounds, "_log_tool_call"), \
                mock.patch.object(review, "_ask", return_value="- test_app.py: the test was emptied"):
            with interrupts.using(kind="typed"), turnctx.begin(source="typed"):
                said = rounds._tool_rounds(payload, "m")
        self.assertIn("put the assert back", said)
        self.assertIn("the test was emptied", seen[-1][-1])
        self.assertEqual(seen[-1][0], "make the test pass")


class Mistakes(unittest.TestCase):
    def setUp(self):
        self.ws = os.path.realpath(tempfile.mkdtemp(prefix="luna-learn-test-", dir=HOME))
        self.addCleanup(shutil.rmtree, self.ws, True)
        self.notes = os.path.join(self.ws, "AGENTS.md")

    def read(self):
        with open(self.notes) as f:
            return f.read()

    def test_made_then_added_to(self):
        self.assertTrue(learn.note_mistake(self.ws, "renamed the jump function", "NameError: jump"))
        self.assertIn("## Mistakes not to repeat", self.read())
        self.assertIn("- renamed the jump function. This broke the check: NameError: jump", self.read())
        with open(self.notes, "w") as f:
            f.write("# Notes\nTest with: npm test\n\n## Mistakes not to repeat\n\n- old one\n\n## Style\nTabs.\n")
        learn.note_mistake(self.ws, "removed the import", "ImportError")
        text = self.read()
        self.assertLess(text.index("- old one"), text.index("removed the import"))
        self.assertLess(text.index("removed the import"), text.index("## Style"))   # the next section kept
        self.assertIn("Test with: npm test", text)

    def test_the_newest_kept(self):
        with mock.patch.object(learn, "MAX_MISTAKES", 3):
            for i in range(6):
                learn.note_mistake(self.ws, f"try {i}", "err")
        text = self.read()
        self.assertNotIn("try 2.", text)
        self.assertIn("try 5.", text)

    def test_never_through_a_link_or_when_off(self):
        outside = os.path.join(self.ws + "-outside.md")
        self.addCleanup(lambda: os.path.exists(outside) and os.remove(outside))
        os.symlink(outside, self.notes)
        self.assertFalse(learn.note_mistake(self.ws, "x", "y"))
        self.assertFalse(os.path.exists(outside))
        os.remove(self.notes)
        with mock.patch.object(config, "SELF_WORK_LEARNING", False):
            self.assertFalse(learn.note_mistake(self.ws, "x", "y"))
        self.assertFalse(os.path.exists(self.notes))


class Recipes(unittest.TestCase):
    def setUp(self):
        self.db = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.db, True)
        self.shown = []
        for p in (mock.patch.object(projects, "DB_FILE", os.path.join(self.db, "projects.db")),
                  mock.patch.object(skills, "DB_FILE", os.path.join(self.db, "skills.db")),
                  mock.patch("ui.add_message", lambda who, text: self.shown.append(text))):
            p.start()
            self.addCleanup(p.stop)
        self.pid, _ = projects.start("the shop page", "a page that lists the items")
        projects.log(self.pid, "tried", "wrote shop.html from the item list; npm test passes")

    GOOD = json.dumps({"name": "build a static page from a list", "when": "asked for a page that lists things",
                       "steps": ["read the list file", "write the page with write_file", "run the check"]})

    def finish(self, check_ok=1, check="npm test"):
        projects.set_work(self.pid, check_cmd=check, check_ok=check_ok)
        projects.set_status(self.pid, "done")

    def test_drafted_then_saved_from_the_card(self):
        from web import projects_web

        self.finish()
        with mock.patch.object(learn, "_ask", return_value="Sure:\n" + self.GOOD):
            self.assertTrue(learn.draft_recipe(self.pid, "m"))
        self.assertIn("a recipe was drafted", self.shown[-1])
        card = projects_web._project(projects.get(self.pid), None)
        self.assertEqual(card["recipe"]["name"], "build a static page from a list")
        self.assertEqual(skills.skills(), [])                     # nothing saved on its own
        ok, said = projects_web._act({"action": "recipe_save", "id": self.pid})
        self.assertTrue(ok, said)
        self.assertEqual(skills.skills()[0]["name"], "build a static page from a list")
        self.assertIsNone(projects_web._project(projects.get(self.pid), None)["recipe"])

    def test_dismissed(self):
        from web import projects_web

        self.finish()
        with mock.patch.object(learn, "_ask", return_value=self.GOOD):
            learn.draft_recipe(self.pid, "m")
        projects_web._act({"action": "recipe_dismiss", "id": self.pid})
        self.assertIsNone(projects_web._project(projects.get(self.pid), None)["recipe"])
        self.assertEqual(skills.skills(), [])

    def test_only_from_checked_finished_work(self):
        with mock.patch.object(learn, "_ask", return_value=self.GOOD) as ask:
            self.assertFalse(learn.draft_recipe(self.pid, "m"))          # not done
            self.finish(check_ok=0)
            self.assertFalse(learn.draft_recipe(self.pid, "m"))          # check failing
            self.finish(check="")
            self.assertFalse(learn.draft_recipe(self.pid, "m"))          # no check at all
        ask.assert_not_called()

    def test_done_from_a_tool_drafts_unless_the_worker_is_reviewing_it(self):
        from mind import worker
        from tools import introspect

        with mock.patch.object(learn, "draft_soon") as draft, mock.patch.object(introspect, "_show"), \
                turnctx.begin():
            with mock.patch.object(worker, "running", return_value=self.pid):
                introspect._update_project(str(self.pid), status="done")
            draft.assert_not_called()                         # the worker's review comes first
            projects.set_status(self.pid, "active")
            introspect._update_project(str(self.pid), status="done")
            draft.assert_called_once()

    def test_kept_open_from_the_chat_and_the_card(self):
        from tools import introspect
        from web import projects_web

        self.assertTrue(projects_web._act({"action": "keep_open", "id": self.pid, "on": True})[0])
        self.assertTrue(projects_web._project(projects.get(self.pid), None)["ongoing"])
        with mock.patch.object(learn, "draft_soon") as draft, mock.patch.object(introspect, "_show"), turnctx.begin():
            said = introspect._update_project(str(self.pid), tried="added the cart page", status="done")
        self.assertIn("kept open", said)
        p = projects.get(self.pid)
        self.assertEqual(p["status"], "active")
        self.assertEqual(projects.entries(self.pid)[-1], dict(projects.entries(self.pid)[-1], kind="finished",
                                                              text="added the cart page"))
        draft.assert_called_once_with(self.pid, mock.ANY, piece=True)
        projects_web._act({"action": "status", "id": self.pid, "status": "done"})   # you: Done on the card
        self.assertEqual(projects.get(self.pid)["status"], "done")

    def test_a_piece_is_drafted_from_its_own_part_of_the_log(self):
        projects.set_work(self.pid, check_cmd="npm test", check_ok=1, ongoing=1)
        projects.log(self.pid, "finished", "the shop page")
        projects.log(self.pid, "tried", "wrote poem.html; npm test passes")
        projects.log(self.pid, "finished", "a poem page")
        sent = []
        with mock.patch.object(learn, "_ask", side_effect=lambda m, prompt: sent.append(prompt) or self.GOOD):
            self.assertFalse(learn.draft_recipe(self.pid, "m"))              # not done: not a whole-project draft
            self.assertTrue(learn.draft_recipe(self.pid, "m", piece=True))   # active, a piece just finished
        self.assertIn("poem.html", sent[0])
        self.assertNotIn("shop.html", sent[0])                              # the earlier piece isn't in it
        self.assertIn("the piece of work just finished: a poem page", sent[0])
        self.assertIn("finished a piece of work", self.shown[-1])

    def test_a_bad_draft_is_dropped(self):
        self.finish()
        for answer in ("no idea", '{"name": "x", "when": "y", "steps": ["one"]}', "{broken"):
            with mock.patch.object(learn, "_ask", return_value=answer):
                self.assertFalse(learn.draft_recipe(self.pid, "m"))
        self.assertEqual(projects.get(self.pid)["recipe"], "")


@unittest.skipUnless(GIT, "needs git")
class InBackgroundWork(unittest.TestCase):
    """mind/worker.py: an undone step noted, and done held back by the review."""
    def setUp(self):
        from mind import worker

        self.worker = worker
        self.ws = tempfile.mkdtemp(prefix="luna-work-review-", dir=HOME)
        self.addCleanup(shutil.rmtree, self.ws, True)
        self.db = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.db, True)
        for p in (mock.patch.object(projects, "DB_FILE", os.path.join(self.db, "projects.db")),
                  mock.patch("ui.add_message"), mock.patch("ui.ask_approval", return_value=False),
                  mock.patch.object(learn, "draft_soon")):
            p.start()
            self.addCleanup(p.stop)
        with open(os.path.join(self.ws, "ok.txt"), "w") as f:
            f.write("fine\n")
        self.pid, _ = projects.start("keep ok.txt fine", "ok.txt says fine")
        projects.set_work(self.pid, workspace=self.ws, check_cmd="grep -q fine ok.txt", steps_left=3)

    def step(self, change):
        def respond(text, p, ws):
            with by_step(ws):
                change(ws, p)
            return "changed it", {"ran": True}
        return self.worker.step(self.pid, respond=respond)

    def test_an_undone_step_goes_into_agents_md(self):
        self.step(lambda ws, p: None)                                 # first: the check passes
        def breaks(ws, p):
            with open(os.path.join(ws, "ok.txt"), "w") as f:
                f.write("broken\n")
            projects.log(p["id"], "tried", "rewrote ok.txt")
        self.assertEqual(self.step(breaks), "undone")
        with open(os.path.join(self.ws, "AGENTS.md")) as f:
            notes = f.read()
        self.assertIn("Mistakes not to repeat", notes)
        self.assertIn("- ok.txt: `fine` changed to `broken`. This broke the check: ", notes)     # what it did, not what it said
        self.assertNotIn("rewrote", notes)

    def test_no_lesson_from_a_step_that_was_cut_off(self):
        self.step(lambda ws, p: None)
        for how in ({"ran": True, "cut": True}, RuntimeError("the server went away")):
            def respond(text, p, ws):
                with by_step(ws), open(os.path.join(ws, "ok.txt"), "w") as f:
                    f.write("half\n")
                if isinstance(how, Exception):
                    raise how
                return "", how
            self.assertEqual(self.worker.step(self.pid, respond=respond), "undone")
            self.assertFalse(os.path.exists(os.path.join(self.ws, "AGENTS.md")))
            self.assertTrue(any("interrupted before it was finished" in e["text"] for e in projects.entries(self.pid)[-3:]))

    def test_whats_changed_counts_from_where_the_work_began(self):
        git = lambda *a: self.worker._git(self.ws, *a)                        # noqa: E731
        git("init -q", "checkout -q -b main")
        for n in range(3):
            with open(os.path.join(self.ws, f"years_ago_{n}.txt"), "w") as f:
                f.write("x\n")
            git("add -A", f"commit -q -m old{n}")
        seen = []

        def respond(text, p, ws):
            seen.append(text)
            with by_step(ws), open(os.path.join(ws, "mine.txt"), "a") as f:
                f.write("one more\n")
            return "x", {"ran": True}
        for _ in range(2):
            self.worker.step(self.pid, respond=respond)
        self.assertNotIn("Changed since the work started", seen[0])
        part = seen[1].split("Changed since the work started:")[1].split("Do ONE")[0]
        self.assertIn("mine.txt", part)
        self.assertNotIn("years_ago", part)

    def test_a_stale_pass_doesnt_undo_a_step_that_didnt_break_it(self):
        # the check last passed, but it fails now whatever the step does (a page test that was
        # skipped then runs now): the step's work is kept and the failure is shown, not undone
        self.step(lambda ws, p: None)                                        # passes: the baseline
        with open(os.path.join(self.ws, "ok.txt"), "w") as f:                 # broken outside any step
            f.write("broken\n")
        self.worker._git(self.ws, "add -A", "commit -q -m outside")
        def adds(ws, p):
            with open(os.path.join(ws, "notes.md"), "w") as f:
                f.write("a page test plan\n")
        self.assertNotEqual(self.step(adds), "undone")
        self.assertTrue(os.path.exists(os.path.join(self.ws, "notes.md")))   # its work is still there
        p = projects.get(self.pid)
        self.assertEqual(p["check_ok"], 0)                                   # and the next step sees it failing
        self.assertTrue(any("fails without this step's changes too" in e["text"] for e in projects.entries(self.pid)))

    def test_a_step_that_broke_it_is_still_undone(self):
        self.step(lambda ws, p: None)
        def breaks(ws, p):
            with open(os.path.join(ws, "ok.txt"), "w") as f:
                f.write("broken\n")
        self.assertEqual(self.step(breaks), "undone")
        with open(os.path.join(self.ws, "ok.txt")) as f:
            self.assertEqual(f.read(), "fine\n")
        self.assertEqual(projects.get(self.pid)["check_ok"], 1)

    def test_done_held_back_by_the_review(self):
        def done(ws, p):
            with open(os.path.join(ws, "ok.txt"), "a") as f:
                f.write("debug: here\n")
            projects.set_status(p["id"], "done")
        with mock.patch.object(review, "_ask", return_value="- ok.txt: a debug line was left in"):
            self.step(done)
        p = projects.get(self.pid)
        self.assertEqual(p["status"], "active")
        self.assertIn("debug line", p["next"])
        learn.draft_soon.assert_not_called()

    def test_a_repeated_finding_after_an_answer_doesnt_loop(self):
        said = "- game.html: The change cuts off mid-HTML tag, leaving the file syntactically broken."
        def done(ws, p):
            with open(os.path.join(ws, "ok.txt"), "a") as f:
                f.write("more fine\n")
            projects.set_status(p["id"], "done")
        with mock.patch.object(review, "_ask", return_value=said):
            self.step(done)                                                 # first time: held back
        self.assertEqual(projects.get(self.pid)["status"], "active")
        sent = []
        def answer(ws, p):
            projects.log(p["id"], "found", "game.html is complete, the parser reads it whole")
            done(ws, p)
        with mock.patch.object(review, "_ask", side_effect=lambda m, prompt: sent.append(prompt) or said):
            self.step(answer)                                               # same finding after the answer
        self.assertIn("An earlier review of this work found", sent[0])
        self.assertIn("the parser reads it whole", sent[0])
        p = projects.get(self.pid)
        self.assertEqual(p["status"], "done")
        self.assertTrue(any("repeated what it found before" in e["text"] for e in projects.entries(self.pid)))

    def test_a_new_finding_still_holds_it_back(self):
        def done(ws, p):
            with open(os.path.join(ws, "ok.txt"), "a") as f:
                f.write("more fine\n")
            projects.set_status(p["id"], "done")
        with mock.patch.object(review, "_ask", return_value="- ok.txt: a debug line was left in"):
            self.step(done)
        with mock.patch.object(review, "_ask", return_value="- ok.txt: the poem has no title"):
            self.step(done)
        p = projects.get(self.pid)
        self.assertEqual(p["status"], "active")
        self.assertIn("no title", p["next"])

    def test_done_when_the_review_passes(self):
        def done(ws, p):
            with open(os.path.join(ws, "ok.txt"), "a") as f:
                f.write("more fine\n")
            projects.set_status(p["id"], "done")
        with mock.patch.object(review, "_ask", return_value="OK") as ask:
            self.step(done)
        self.assertEqual(projects.get(self.pid)["status"], "done")
        self.assertIn("+more fine", ask.call_args[0][1])                    # the work's diff was read
        learn.draft_soon.assert_called_once()

    def finish_kept_open(self, review_says="OK"):
        def done(ws, p):
            with open(os.path.join(ws, "ok.txt"), "a") as f:
                f.write("a fine poem\n")
            projects.log(p["id"], "tried", "wrote a poem into ok.txt")
            projects.set_next(p["id"], "a second poem")
            projects.set_status(p["id"], "done")
        projects.set_work(self.pid, ongoing=1, plan=json.dumps([{"text": "write a poem", "done": True}]))
        with mock.patch.object(review, "_ask", return_value=review_says):
            self.step(done)

    def test_kept_open_finishes_a_piece_not_the_project(self):
        self.finish_kept_open()
        p = projects.get(self.pid)
        self.assertEqual(p["status"], "active")                       # still on the list, and on offer to free time
        self.assertEqual((p["plan"], p["steps_left"]), ("", 0))       # the piece's plan cleared, the run stopped
        self.assertEqual(p["next"], "a second poem")                  # where the next piece starts
        self.assertEqual(projects.entries(self.pid)[-1]["kind"], "finished")
        self.assertEqual(learn.draft_soon.call_args, mock.call(self.pid, mock.ANY, piece=True))

    def test_kept_open_done_held_back_by_the_review(self):
        self.finish_kept_open("- ok.txt: the poem has a TODO in it")
        p = projects.get(self.pid)
        self.assertEqual(p["status"], "active")
        self.assertIn("TODO", p["next"])
        self.assertFalse(any(e["kind"] == "finished" for e in projects.entries(self.pid)))
        learn.draft_soon.assert_not_called()

    def test_a_kept_open_step_is_told_so(self):
        p = projects.get(self.pid)
        self.assertIn("whole goal is met", self.worker.prompt(p, self.ws))
        projects.set_work(self.pid, ongoing=1)
        self.assertIn("This project stays open", self.worker.prompt(projects.get(self.pid), self.ws))
        self.assertIn("kept open", projects.render(projects.get(self.pid)))

    def play(self, change):
        """One free time step, the way mind/freetime.py takes it. (what it returned, the prompt it got)"""
        told = []
        def respond(text, p, ws):
            told.append(text)
            with by_step(ws):
                change(ws, p)
            return "played", {"ran": True}
        projects.set_work(self.pid, steps_left=1)
        return self.worker.step(self.pid, respond=respond, quiet_end=True), told[0]

    def test_free_play_is_its_own_time_with_its_own_plans(self):
        projects.log(self.pid, "tried", "a chore from before")
        projects.set_work(self.pid, plan=json.dumps([{"text": "a work step", "done": False}]))
        projects.set_next(self.pid, "deal with what the review found", by="harness")
        with mock.patch.object(projects, "_now", return_value="2030-01-01T10:00:00"):
            projects.set_play(self.pid, True)
        with mock.patch.object(projects, "_now", return_value="2030-01-01T11:00:00"):
            projects.log(self.pid, "tried", "drew a map")
            projects.log(self.pid, "decided", "the island has a volcano")
        projects.set_play(self.pid, True)                                   # said twice: nothing forgotten
        def told():
            return self.worker.prompt(projects.get(self.pid), self.ws, "ok.txt | 4 ++++", run=False)
        with mock.patch("config.USER_NAME", "Ryan"):                      # the app's, not his: said so
            self.assertTrue(told().startswith("(This is from the app, not from Ryan. Ryan isn't here.)\nThis is your free time"))
        with mock.patch("config.USER_NAME", ""):
            self.assertTrue(told().startswith("(This is from the app, not from the user. The user isn't here.)"))
        self.assertIn("What's in the folder. You made all of it, in your earlier free time:", told())
        for there in ("This is your free time", "tried: drew a map", "decided: the island has a volcano", "ok.txt",
                      f"project {self.pid}, tried", "leave it for today", "update_plan keeps your steps"):
            self.assertIn(there, told())
        for work in ("Goal", "goal toward", "ONE small step", "Work steps left", "Check command", "AGENTS.md current", "a work step",
                     "review found", "Planned next step", "Do this first", "a chore from before", "++++", "You wrote it"):
            self.assertNotIn(work, told())
        # what it plans and wants next is there next time, as its own
        plan.update(self.pid, steps=["draw the coast", "draw the volcano"], done=[1])
        projects.set_next(self.pid, "colour the sea")
        for there in ("plan (1/2 done)", "draw the volcano", "Go on with it, change it, or leave it",
                      "What you wanted to do next: colour the sea"):
            self.assertIn(there, told())
        self.assertNotIn("Do this first", told())
        shown = projects.render(projects.get(self.pid))                     # and it knows in the chat, too
        for there in ("free play", "next: colour the sea", "draw the volcano"):
            self.assertIn(there, shown)
        # the work's plan and next step come back with the work, and the play's with the play
        projects.set_play(self.pid, False)
        text = told()
        self.assertIn("a work step", text)
        self.assertIn("Do this first (the check or a review found it, and it comes before your plan): deal with", text)
        self.assertNotIn("colour the sea", text)
        projects.set_play(self.pid, True)
        self.assertIn("What you wanted to do next: colour the sea", told())
        self.assertNotIn("a work step", told())

    def test_free_play_off_and_on_again_keeps_its_notes_and_nothing_of_the_work(self):
        def at(hour, do, *a, **k):
            with mock.patch.object(projects, "_now", return_value=f"2030-01-01T{hour:02}:00:00"):
                return do(self.pid, *a, **k)
        projects.set_work(self.pid, undone="the work broke it\n+bad work line")
        told = lambda: self.worker.prompt(projects.get(self.pid), self.ws, run=False)  # noqa: E731
        at(10, projects.set_play, True)
        self.assertNotIn("bad work line", told())
        at(11, projects.log, "tried", "built an island")
        at(12, projects.set_play, False)
        self.assertIn("bad work line", told())                              # the work's, back with the work
        at(13, projects.log, "tried", "a chore")
        at(14, projects.set_play, True)
        at(15, projects.log, "found", "islands float")
        for _ in range(2):                                                  # and once more round
            self.assertIn("tried: built an island", told())
            self.assertIn("found: islands float", told())
            self.assertNotIn("a chore", told())
            at(16, projects.set_play, False)
            at(17, projects.set_play, True)

    def test_what_it_was_up_to_in_free_play_stays_until_its_through_with_it(self):
        projects.set_work(self.pid, check_cmd="")
        projects.set_play(self.pid, True)
        def plans(ws, p):
            plan.update(p["id"], steps=["a coast", "a volcano"])
            projects.set_next(p["id"], "the volcano")
            projects.log(p["id"], "tried", "started an island")
        self.play(plans)
        for _ in range(3):                                                  # days on something else, or on nothing
            told = self.play(lambda ws, p: projects.log(p["id"], "tried", "wrote a poem"))[1]
            self.assertIn("a volcano", told)
            self.assertIn("What you wanted to do next: the volcano", told)
        self.play(lambda ws, p: plan.update(p["id"], done=[1, 2]))          # all ticked: put away
        self.assertEqual(plan.get(self.pid), [])
        self.assertEqual(projects.get(self.pid)["next"], "the volcano")     # that's its own to change
        self.play(lambda ws, p: projects.set_status(p["id"], "done"))       # done with it
        p = projects.get(self.pid)
        self.assertEqual((p["status"], p["next"]), ("active", ""))
        def ends(ws, p):                                                    # done, and already on to the next thing
            projects.set_status(p["id"], "done")
            projects.set_next(p["id"], "a second island")
        self.play(ends)
        self.assertEqual(projects.get(self.pid)["next"], "a second island")
        # a note from the user is passed on, once
        projects.set_next(self.pid, "make me a poem?", by="you")
        self.assertIn("The user left you a note: make me a poem?", self.play(lambda ws, p: None)[1])
        self.assertNotIn("poem?", self.play(lambda ws, p: None)[1])

    def test_free_play_is_told_when_the_check_took_its_change_back(self):
        projects.set_play(self.pid, True)
        projects.set_work(self.pid, check_cmd="true", undone="line 3: oops\n+a broken line")
        told = self.worker.prompt(projects.get(self.pid), self.ws, run=False)
        for there in ("After you, the check runs here: true", "taken back, because the check failed with it (line 3: oops)", "+a broken line"):
            self.assertIn(there, told)

    def test_free_play_from_before_the_plans_were_put_aside(self):
        projects.set_work(self.pid, play="2026-12-27T10:00:00", plan=json.dumps([{"text": "a work step", "done": False}]))
        projects.set_play(self.pid, False)
        self.assertEqual(plan.get(self.pid)[0]["text"], "a work step")

    def test_a_free_time_step_is_told_why_it_was_picked(self):
        from mind import freetime

        why = "I want to refine that purple sedan"
        def told(**kw):
            projects.set_work(self.pid, steps_left=1)
            got = []
            self.worker.step(self.pid, respond=lambda text, p, ws: got.append(text) or ("", {"ran": True}), **kw)
            return got[0]
        for play in (False, True):
            projects.set_play(self.pid, play)
            self.assertIn(freetime.own_words(why), told(quiet_end=True, reason=why))
            self.assertNotIn("What you said when you picked it", told(quiet_end=True))         # picked with no reason given
        projects.set_play(self.pid, False)
        self.assertNotIn("What you said when you picked it", told())                           # your steps, not its own
        # and with a check command it still isn't told a run is going in circles
        projects.set_work(self.pid, check_cmd="true", stuck=1)
        p = projects.get(self.pid)
        with mock.patch.object(projects, "steps", return_value=[{"files": 0, "outcome": "kept"}]):
            self.assertIn("changed no files", self.worker.prompt(p, self.ws))
            self.assertNotIn("changed no files", self.worker.prompt(p, self.ws, run=False))

    def test_free_play_has_nothing_to_finish_or_get_stuck_on(self):
        def plays(ws, p):
            with open(os.path.join(ws, "map.txt"), "w") as f:
                f.write("here\n")
            projects.log(p["id"], "tried", "drew a map")
            projects.set_status(p["id"], "done")
        projects.set_work(self.pid, check_cmd="")
        projects.set_play(self.pid, True)
        with mock.patch.object(review, "_ask", return_value="- map.txt: no title") as ask:
            self.assertEqual(self.play(plays)[0], "committed" if shutil.which("git") else "kept")
            for _ in range(8):                                            # leaving it for today, day after day
                self.play(lambda ws, p: None)
        ask.assert_not_called()
        learn.draft_soon.assert_not_called()
        p = projects.get(self.pid)
        self.assertEqual((p["status"], p["next"], p["stuck"]), ("active", "", 0))
        self.assertIn("drew a map", self.play(lambda ws, p: None)[1])

    def test_free_play_from_the_page_and_the_console(self):
        from commands import memory
        from web import projects_web

        self.assertTrue(projects_web._act({"action": "free_play", "id": self.pid, "on": True})[0])
        self.assertTrue(projects_web._project(projects.get(self.pid), None)["play"])
        with mock.patch.object(memory.ui, "add_message") as said:
            for line, on in ((f"/projects play {self.pid} off", False), (f"/projects play {self.pid}", True)):
                memory._project_work(line, line.split())
                self.assertEqual(bool(projects.get(self.pid)["play"]), on)
            projects.set_work(self.pid, play="", workspace="")
            memory._project_work(line, line.split())
            self.assertFalse(projects.get(self.pid)["play"])               # nowhere to play
            self.assertIn("no folder", said.call_args[0][1])

    def test_the_base_of_work_in_an_existing_repo(self):
        def git(*args):
            return subprocess.run(["git", "-C", self.ws, "-c", "user.name=t", "-c", "user.email=t@t", *args],
                                  capture_output=True, text=True, check=True).stdout.strip()
        git("init", "-q", "-b", "main")
        git("add", "-A")
        git("commit", "-q", "-m", "mine")
        tip = git("rev-parse", "HEAD")
        git("checkout", "-q", "-b", "work/project-9")
        for n in (1, 2):
            with open(os.path.join(self.ws, "ok.txt"), "a") as f:
                f.write(f"step {n}\n")
            git("commit", "-q", "-am", f"step {n}")
        self.assertEqual(self.worker._work_base(self.ws, "work/project-9"), tip)
        self.assertEqual(self.worker._work_base(self.ws, "main"), "HEAD")      # nothing of its own


if __name__ == "__main__":
    unittest.main()
