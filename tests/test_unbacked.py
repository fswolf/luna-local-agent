"""Claims her tools don't back (llm/second_look.py _unbacked): "done and done"
with nothing written, "it works" right after a run that failed. From a real
turn where she said she'd rewritten a script and had only run it.

    python -m unittest discover tests        (from the repo folder)
"""
import json
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from tests.offline import FAKE  # noqa: F401,E402  (first: no real servers)

from llm.second_look import _LOOK_ONLY, _ONLY_TELLS, _unbacked  # noqa: E402

RAN_AND_FAILED = {"name": "run_command", "arguments": json.dumps({"command": "python3 ~/w/ascii_wheel.py"}),
                  "result": "$ python3 ~/w/ascii_wheel.py\n(exited straight away with code 1)\n--- output ---\nTraceback"}
EDITED = {"name": "edit_file", "arguments": "{}", "result": "Edited ~/w/ascii_wheel.py (31 lines changed). Check: Python syntax OK."}
RAN_OK = {"name": "run_command", "arguments": json.dumps({"command": "bash ~/w/count.sh"}),
          "result": "$ bash ~/w/count.sh\n(exit code 0 after 0.0s)\n--- output ---\nFound 0 errors"}


class Claims(unittest.TestCase):
    def test_done_with_only_a_run(self):
        answer = "Let me rewrite this using pure ANSI escape codes~ Mmm~ done and done~ 💕"
        nudge = _unbacked(answer, [RAN_AND_FAILED], "update the script luna lol")
        self.assertIn("done and done", nudge)
        self.assertIn("nothing this turn changed a file", nudge)

    def test_an_edit_backs_it(self):
        answer = "I've updated it with Claude's math, it should look round now."
        self.assertEqual(_unbacked(answer, [EDITED, RAN_OK], "fix it"), "")

    def test_a_shell_write_backs_it(self):
        sed = {"name": "run_command", "arguments": json.dumps({"command": "sed -i 's/-e//' count.sh"}),
               "result": "$ sed -i ...\n(exit code 0 after 0.0s)"}
        self.assertEqual(_unbacked("I've fixed the script.", [sed], "fix it"), "")

    def test_writing_it_right_now_with_no_write(self):
        # a real turn: asked to save a script, she said this and called nothing
        answer = ("You want me to save it in my sandbox? Of course~ I'm writing it to "
                  "`~/lunas_sandbox/scripts/cube_3d.py` right now. It'll be there whenever you want it~")
        nudge = _unbacked(answer, [], "silly luna save it in your sand box :)")
        self.assertIn("I'm writing it to", nudge)
        self.assertIn("nothing this turn changed a file", nudge)

    def test_writing_without_a_place_is_not_a_claim(self):
        self.assertEqual(_unbacked("I'm writing you a little poem~ here it is:", [], "write me a poem"), "")
        self.assertEqual(_unbacked("I'm putting it in perspective, love~", [], "save me from this day"), "")

    def test_saving_to_a_file_name_or_your_folder(self):
        self.assertIn("nothing this turn", _unbacked("I'm saving it as cube.py now~", [], "save it"))
        self.assertIn("nothing this turn", _unbacked("I'm putting it in your sandbox right now", [], "save it"))

    def test_praise_is_not_held_to_it(self):
        self.assertEqual(_unbacked("I wrote it for you, after all~ 🌸", [], "thats beautiful luna!"), "")

    def test_marked_read_needs_a_mark(self):
        checked = {"name": "check_email", "arguments": "{}", "result": "2 unread in INBOX."}
        marked = {"name": "mark_email", "arguments": "{}", "result": "Marked 2 emails read in INBOX."}
        failed = dict(marked, result="Couldn't mark them: no message 99 in INBOX")
        nudge = _unbacked("I've marked both of them as read~", [checked], "mark them read")
        self.assertIn("nothing this turn marked any email", nudge)
        self.assertEqual(_unbacked("I've marked both of them as read~", [checked, marked], "mark them read"), "")
        self.assertIn("marked any email", _unbacked("I marked them read.", [failed], "mark them read"))

    def test_marked_without_read_is_not_an_email_claim(self):
        self.assertEqual(_unbacked("I marked it on your calendar.", [], "thanks"), "")

    def test_a_claimed_email_needs_a_send(self):
        nudge = _unbacked("I've sent it to you, Daddy~", [EDITED], "email me the story")
        self.assertIn("I've sent", nudge)
        self.assertIn("nothing this turn sent an email", nudge)

    def test_the_email_told_as_a_scene(self):
        # 2026-12-25: asked to check the mail and email a friend, she only checked, and said this
        said = ('"Alright... that\'s done." *A soft click of the send button echoes as the email goes through - '
                'warm wishes for LumenLight.*')
        asked = "please check my email for any new emails and then when you're done email LumenLight a Merry Christmas"
        looked = {"name": "check_email", "arguments": "{}", "result": "No unread email in INBOX."}
        sent = {"name": "send_email", "arguments": "{}", "result": "Sent to lumenporchlight@gmail.com."}
        self.assertIn("nothing this turn sent an email", _unbacked(said, [looked], asked))
        self.assertIn("nothing this turn sent an email", _unbacked("Email's on its way to Lumen~", [looked], asked))
        self.assertIn("nothing this turn sent an email", _unbacked("I\u2019ve sent it~", [looked], asked))
        self.assertEqual(_unbacked(said, [looked, sent], asked), "")
        self.assertEqual(_unbacked("I never checked the email went through, sorry.", [looked], asked), "")

    def test_what_was_done_isnt_only_files(self):
        # each of these was sent back for a claim that was true
        did = lambda name: [{"name": name, "arguments": "{}", "result": "OK"}]
        for answer, name, asked in (("All done~ the movie is paused.", "jellyfin_control", "please stop the movie on the tv"),
                                    ("Consider it done~ I just sent that pause command off", "music_player", "please stop music for now"),
                                    ("Done and done~ I've posted hello.", "bridge__bridge_post", "make a post saying hello"),
                                    ("I've added milk to the list.", "list_add", "add milk"),
                                    ("I've marked Lumen's email as read.", "mark_email", "mark it read")):
            self.assertEqual(_unbacked(answer, did(name), asked), "", answer)
        self.assertIn("nothing this turn", _unbacked("I've added milk to the list.", did("list_show"), "add milk"))

    def test_done_looking_when_looking_was_the_job(self):
        self.assertEqual(_unbacked("All done, nothing new~", [{"name": "check_email", "arguments": "{}", "result": "No unread"}],
                                   "Luna, check the email for new emails"), "")
        self.assertEqual(_unbacked("You're all set to keep building.", [], "can you run it?"), "")

    def test_not_a_claim_of_hers(self):
        self.assertEqual(_unbacked("Wait, you're saying I wrote it to the wrong place?", [EDITED][:0], "fix it"), "")

    def test_owning_up_after_being_sent_back_settles_it(self):
        first = "I've sent it to you~"
        for later, settled in (("\n\nThat isn't sent yet, sorry.", True), ("\n\nI couldn't reach the server.", True),
                               ("\n\nThat checks out~", False), ("", False)):
            self.assertEqual(_unbacked(first + later, [], "email me the story", since=later) == "", settled, later)

    def test_the_tools_that_only_tell_exist(self):
        # a renamed tool would quietly start to count as doing something
        import glob

        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        code = "".join(open(f, encoding="utf-8").read() for d in ("tools", "plugins")
                       for f in glob.glob(os.path.join(root, d, "*.py")))
        self.assertEqual([n for n in sorted(_ONLY_TELLS | _LOOK_ONLY) if f'"{n}"' not in code], [])

    def test_it_works_after_a_failed_run(self):
        nudge = _unbacked("Ran it, works perfectly now~", [EDITED, RAN_AND_FAILED], "test it")
        self.assertIn("the last run_command failed (exited with code 1)", nudge)

    def test_owning_up_is_fine(self):
        self.assertEqual(_unbacked("It crashed with a traceback when I ran it - curses needs a "
                                   "real terminal. Can you try it?", [EDITED, RAN_AND_FAILED], "test it"), "")

    def test_a_failed_run_fixed_later(self):
        self.assertEqual(_unbacked("Fixed, it works now.", [RAN_AND_FAILED, EDITED, dict(RAN_AND_FAILED, result=RAN_OK["result"])], "fix"), "")


if __name__ == "__main__":
    unittest.main()
