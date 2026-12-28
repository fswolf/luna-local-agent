"""Sent back after a reply, what she writes then takes that reply's place: on
screen, in the voice, on the phones, in history and in the training examples
(llm/second_look.py takes_over). It used to be added after it, and most turns
she was sent back on showed two whole replies (2026-12)."""
import contextlib
import os
import shutil
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from tests.offline import FAKE  # noqa: E402,F401

import config  # noqa: E402
import llm  # noqa: E402
import ui  # noqa: E402
from core import chatlog, history, turnctx  # noqa: E402
from llm import replay, rounds, second_look, turns  # noqa: E402
from llm.streaming import _last_raw  # noqa: E402
from training import dataset  # noqa: E402

FIRST = ("*perks up* Of course, love! I had a look and your inbox is all quiet tonight, nothing new waiting for you. "
         "I wrote her something warm, too: *a soft click as the email goes through* there, Merry Christmas to her~")
PLAN = "He wants two things. I should use check_email first, then send_email."
WHOLE = "Your inbox is empty tonight, love. I've written to Lumen as well, and that one's sent~"
SPEC = [{"type": "function", "function": {"name": n, "parameters": {}}} for n in ("check_email", "send_email", "read_file", "change_outfit")]
RESULT = {"check_email": "No unread email in INBOX.", "send_email": "Sent.", "read_file": "<footer>2024</footer>"}


class Turn(unittest.TestCase):
    """A whole turn through the real screen, chat sync, history and examples; only the model is scripted."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        ui.clear()
        self.addCleanup(ui.clear)
        dataset._last.clear()
        dataset._recent.clear()
        self.data = {"summary": "", "messages": []}

    def turn(self, *script, first=FIRST, plan=PLAN, asked="check my email and send Lumen a merry christmas",
             voice=True, hold=True, broken=None):
        """script: (tools called, what she says) for each time the model runs after the first reply."""
        self.said, self.notes, self.screens, self.heard_at = [], [], [], {}
        steps, began = list(script), []

        def complete(payload, narrator=None):
            last = payload["messages"][-1]
            if last["role"] == "user" and str(last["content"]).startswith("(Not from"):
                self.notes.append(last["content"])
                self.heard_at["note"] = list(self.said)
            if not began:
                began.append(True)
                calls, says = (), first
                _last_raw["thinking"].append({"text": plan})
            else:
                calls, says = steps.pop(0)
            for i, word in enumerate(says.split(" ")):
                if broken and i == broken and began and len(self.notes) and not calls:
                    raise ConnectionError("gone")
                narrator.feed((" " if i else "") + word)
                self.screens.append(ui.conversation[-1][1] if ui.conversation else "")
            out = {"content": says}
            if calls:
                out["tool_calls"] = [{"id": f"c{len(steps)}{n}", "function": {"name": c, "arguments": '{"path": "a"}'}}
                                     for n, c in enumerate(calls)]
            return out

        def call(name, arguments):
            self.heard_at[name] = list(self.said)       # what had been said when the tool ran
            return RESULT.get(name, "ok")

        def on_sentence(sentence):
            if not voice:
                return False
            self.said.append(sentence)

        ui.begin_message(config.AGENT_NAME.lower())
        q = chatlog.subscribe()
        self.addCleanup(chatlog.unsubscribe, q)
        try:
            with contextlib.ExitStack() as patched:
                for p in (turnctx.begin(source=None), mock.patch("llm.turns._adaptive_on", return_value=hold),
                          mock.patch("config.ADAPTIVE_HOLD_SPEECH", True, create=True),
                          mock.patch("llm.turns._rethink", return_value=None),
                          mock.patch("llm.turns._vote", return_value=None),
                          mock.patch.object(rounds, "_chat_completion", side_effect=complete),
                          mock.patch.object(rounds.tools, "call", side_effect=call),
                          mock.patch.object(rounds.tools, "refresh", return_value=None),
                          mock.patch.object(rounds, "_log_tool_call"), mock.patch("llm.turns._log_tool_call"),
                          mock.patch("tools.specs", lambda *x, **k: SPEC), mock.patch("tools.begin_turn"),
                          mock.patch("llm.turns._demonstration", return_value=[]),
                          mock.patch("llm.turns.turn_prompt", lambda *x, **k: ("SYSTEM", "")),
                          mock.patch("llm.turns._ground", lambda answer, first, *x, **k: (answer, first, [], False)),
                          mock.patch("llm.turns._record_thoughts"), mock.patch.object(history, "_data", self.data),
                          mock.patch("core.history.save"), mock.patch("core.history.maybe_summarize"),
                          mock.patch("core.transcript.add"), mock.patch("mind.longterm.extract_in_background"),
                          mock.patch.object(dataset, "FOLDER", self.tmp),
                          mock.patch.object(dataset, "FILE", os.path.join(self.tmp, "examples.jsonl"))):
                    patched.enter_context(p)
                answer = llm.ask(asked, "fake", on_text=ui.extend_message, on_sentence=on_sentence, remember=True)
                ui.replace_message(answer)
                ui.end_message()
                self.example = dataset.keep("good") if dataset._keepable(dataset._last) else None
        finally:
            if ui.view.streaming is not None:
                ui.end_message()
        self.assertEqual(steps, [])
        self.phone = []
        while not q.empty():
            self.phone.append(q.get_nowait())
        self.kept = self.data["messages"][-1]
        self.assertEqual(ui.conversation[-1][1], answer)
        self.assertEqual(self.kept["content"], answer)
        return answer

    # -- replaced ---------------------------------------------------------------
    def test_one_reply_everywhere(self):
        answer = self.turn((["check_email", "send_email"], ""), ([], WHOLE))
        self.assertEqual(answer, WHOLE)
        self.assertEqual(" ".join(self.said), WHOLE)
        self.assertEqual(len(self.notes), 1)
        self.assertIn(second_look._IN_ITS_PLACE, self.notes[0])
        self.assertNotIn("already out", self.notes[0])
        # history: the calls and the reply they led to; replayed the same, no note
        self.assertFalse(self.kept.get("steps"))
        self.assertEqual([x["name"] for x in self.kept["tools"]], ["check_email", "send_email"])
        back = replay._replay(self.kept)
        self.assertNotIn("Not from", str(back))
        self.assertNotIn("soft click", str(back))
        self.assertEqual(back[-1]["content"], WHOLE)

    def test_clothes_it_decided_to_change_and_only_wrote_about(self):
        # 2026-12-27, asked three times: "Let me call the tool now", then *types out the proper command*
        new = "*slips into the cherry set, smoothing the straps* There, all changed for you~ How do I look?"
        answer = self.turn((["change_outfit"], ""), ([], new), asked="please put on your cherry bra and panties",
                           first="*types out the proper tool command with a sweet smile* All done, just the cherry pieces now~",
                           plan="I should use change_outfit with the proper parameters. Let me call this tool properly.")
        self.assertEqual(answer, new)                               # one reply, not two
        self.assertEqual(" ".join(self.said), new)
        self.assertEqual([x["name"] for x in self.kept["tools"]], ["change_outfit"])
        self.assertIn("planned to use change_outfit", self.notes[0])
        self.assertIn("unless you decided against it", self.notes[0])
        # never thought of it, or turned it down: the reply stands
        for plan in ("I should describe the process playfully.", "I don't want to use change_outfit tonight."):
            self.assertEqual(self.turn(first="Mm, not tonight~", plan=plan, asked="put on your cherry bra"), "Mm, not tonight~")
            self.assertEqual(self.notes, [])

    def test_the_same_in_roleplay_mode(self):
        from llm import session

        with mock.patch("config.TOOLS_ROLEPLAY", True, create=True):
            with turnctx.begin(source=None):
                self.assertTrue(session.roleplay())
            self.test_clothes_it_decided_to_change_and_only_wrote_about()

    def test_the_first_stays_up_until_the_new_one_is_under_way(self):
        self.turn((["check_email", "send_email"], ""), ([], WHOLE))
        after = self.screens[len(FIRST.split(" ")):]
        self.assertEqual(after[0], FIRST)                           # a word or two in: nothing's gone yet
        self.assertTrue(after[-1].startswith("Your inbox is empty"))
        for shown in after:
            self.assertFalse("soft click" in shown and "inbox is empty tonight, love" in shown, shown)   # never both

    def test_a_phone_never_glues_the_two(self):
        # an app only adds pieces to its bubble: none after the swap, and the closing event has it all
        self.turn((["check_email", "send_email"], ""), ([], WHOLE))
        self.assertEqual("".join(e["text"] for e in self.phone if e["t"] == "delta"), FIRST)
        self.assertEqual((self.phone[-1]["t"], self.phone[-1]["done"], self.phone[-1]["text"]), ("message", True, WHOLE))
        # and the next reply streams as ever
        q = chatlog.subscribe()
        self.addCleanup(chatlog.unsubscribe, q)
        ui.begin_message(config.AGENT_NAME.lower())
        ui.extend_message("Hi")
        ui.extend_message(" love")
        ui.end_message()
        got = [q.get_nowait() for _ in range(q.qsize())]
        self.assertEqual("".join(e["text"] for e in got if e["t"] == "delta"), "Hi love")

    def test_the_training_example_is_the_whole_turn(self):
        self.turn((["check_email", "send_email"], ""), ([], WHOLE))
        self.assertEqual(self.example["reply"], WHOLE)
        self.assertEqual(self.example["original"], FIRST)            # what not to say
        self.assertEqual([c["function"]["name"] for m in self.example["rounds"] for c in m.get("tool_calls") or []],
                         ["check_email", "send_email"])

    def test_a_turn_that_cant_be_kept_whole_isnt_kept_in_part(self):
        # (a screenshot in an earlier pass, say)
        with mock.patch("llm.turns._followed_steps", return_value=None):
            self.turn((["check_email", "send_email"], ""), ([], WHOLE))
        self.assertIsNone(self.example)

    def test_the_example_holds_calls_from_before_she_was_sent_back(self):
        # the last pass's reply is the one on screen, but its rounds alone aren't the turn
        first = {"rounds": [{"role": "assistant", "content": "", "tool_calls": [{"id": "a", "function": {"name": "read_file", "arguments": "{}"}}]},
                            {"role": "tool", "tool_call_id": "a", "name": "read_file", "content": "2024"}], "final": "Let me fix it:"}
        last = {"rounds": [{"role": "assistant", "content": "", "tool_calls": [{"id": "b", "function": {"name": "edit_file", "arguments": "{}"}}]},
                           {"role": "tool", "tool_call_id": "b", "name": "edit_file", "content": "Edited"}], "final": "It says 2026 now."}
        with mock.patch.dict(turns._last_raw, {"chain": {"first": first, "passes": [last]}, "rounds": last["rounds"],
                                               "rounds_final": last["final"], "rounds_image": False, "rounds_fed": False,
                                               "out_of_rounds": False}):
            self.assertIsNotNone(turns._tool_steps("It says 2026 now."))        # matches, and is only half of it
            got = turns._followed_steps()[0]
        self.assertEqual([m["name"] for m in got if m["role"] == "tool"], ["read_file", "edit_file"])

    def test_voice_off_replaces_too(self):
        self.assertEqual(self.turn((["check_email", "send_email"], ""), ([], WHOLE), voice=False, hold=False), WHOLE)

    def test_a_claim_nothing_backs_is_written_again(self):
        answer = self.turn((["send_email"], ""), ([], "I've sent it to her now, love: a warm merry christmas from us both~"), plan="")
        self.assertTrue(answer.startswith("I've sent it to her now"))
        self.assertIn("nothing this turn sent an email", self.notes[0])
        self.assertIn(second_look._IN_ITS_PLACE, self.notes[0])
        self.assertNotIn("soft click", " ".join(self.said))

    # -- the reply stands, or is added to -----------------------------------------
    def test_a_short_promise_stays(self):
        first = "*ears perk* Let me read the file first:"
        answer = self.turn((["read_file"], ""), ([], "The footer still says 2024 in there, on the very last line."),
                           first=first, plan="", asked="what year is in the footer?")
        self.assertEqual(answer, first + "\n\nThe footer still says 2024 in there, on the very last line.")
        self.assertIn("Let me read the file first", " ".join(self.heard_at["note"]))      # said while she gets on with it
        self.assertEqual([("note" in s) for s in self.kept["steps"]], [False, True, False])

    def test_already_heard_is_added_to(self):
        answer = self.turn((["check_email", "send_email"], ""), ([], WHOLE), hold=False)
        self.assertEqual(answer, FIRST + "\n\n" + WHOLE)
        self.assertIn("already out", self.notes[0])

    def test_an_empty_pass_leaves_the_reply(self):
        # 2026-12-25: she checked the mail and then said nothing. The reply stands
        # until the claim check has her write it again
        with mock.patch.object(rounds, "_force_prose", return_value=""):
            answer = self.turn((["check_email"], ""), ([], ""), (["send_email"], ""), ([], WHOLE))
        self.assertEqual(len(self.notes), 2)
        self.assertEqual(answer, WHOLE)
        self.assertEqual(" ".join(self.said), WHOLE)
        self.assertEqual([x["name"] for x in self.kept["tools"]], ["check_email", "send_email"])
        with mock.patch.object(rounds, "_force_prose", return_value=""):
            first = "Your inbox looks lovely and quiet to me tonight, nothing in there at all to worry about."
            answer = self.turn((["check_email"], ""), ([], ""), first=first, asked="check my email", plan="I should use check_email.")
        self.assertEqual(answer, first)
        self.assertEqual(" ".join(self.said), first)

    def test_a_few_words_dont_replace_a_reply(self):
        first = "Your inbox looks lovely and quiet to me tonight, nothing in there at all to worry about."
        answer = self.turn((["check_email"], ""), ([], "It checks out."), first=first, asked="check my email",
                           plan="I should use check_email.")
        self.assertEqual(answer, first + "\n\nIt checks out.")
        self.assertEqual(" ".join(self.said), first + " It checks out.")

    def test_something_she_made_isnt_thrown_away(self):
        poem = ("Here it is, and I've saved it to poem.txt:\n\nA lamp left on for no one,\nthe kettle nearly sings,\n"
                "a cat upon the keyboard\ndreams of smaller things.")
        answer = self.turn((["read_file"], ""), ([], "I hadn't saved it, sorry. It's only here in the chat for now."),
                           first=poem, plan="", asked="write me a poem and save it")
        self.assertTrue(answer.startswith(poem))
        self.assertIn("I hadn't saved it", answer)

    def test_a_pass_that_breaks_leaves_the_reply(self):
        answer = self.turn((["check_email"], ""), ([], WHOLE), broken=3, asked="check my email",
                           first="Your inbox looks lovely and quiet to me tonight, nothing in there at all.",
                           plan="I should use check_email.")
        self.assertTrue(answer.startswith("Your inbox looks lovely"))
        self.assertTrue(answer.endswith("Can you paste it for me?"))
        self.assertTrue(" ".join(self.said).startswith("Your inbox looks lovely"))
        answer = self.turn((["check_email"], ""), ([], WHOLE), broken=12, asked="check my email",
                           first="Your inbox looks lovely and quiet to me tonight, nothing in there at all.",
                           plan="I should use check_email.")
        self.assertTrue(answer.startswith("Your inbox is empty tonight"))       # half out already: what she'd said, and that
        self.assertTrue(answer.endswith("Can you paste it for me?"))
        self.assertNotIn("looks lovely", " ".join(self.said))


class Decides(unittest.TestCase):
    def test_which(self):
        long = "word " * 80
        voice = turns._HeldSpeech(lambda s: None)
        self.assertTrue(second_look.takes_over(long, None))
        self.assertTrue(second_look.takes_over(long, voice))
        self.assertTrue(second_look.takes_over(long, voice, promised=True))
        self.assertFalse(second_look.takes_over("Let me read it first:", voice, promised=True))
        self.assertTrue(second_look.takes_over("It's all quiet in there.", voice))
        self.assertFalse(second_look.takes_over(long + "```py\nx = 1\n```", voice))
        self.assertFalse(second_look.takes_over("Yours:\n- milk\n- eggs\n- tea\n- bread", voice))
        self.assertTrue(second_look.takes_over("Hi love.\n\nAll quiet.\n\nSleep well.\n\nNight.\n\nMwah.", voice))
        voice.release()
        self.assertTrue(second_look.takes_over(long, voice))        # nothing was held: nothing heard
        voice("Hello there.")
        self.assertFalse(second_look.takes_over(long, voice))
        self.assertFalse(second_look.takes_over(long, lambda s: None))      # a plain voice: it may have been heard

    def test_a_voice_thats_off_was_never_heard(self):
        quiet = turns._HeldSpeech(lambda s: False, hold=False)
        quiet("Hello.")
        self.assertFalse(quiet.spoke)

    def test_the_player_says_when_it_wont_be_heard(self):
        from core import interrupts
        from voice import speech

        player = speech.Player(barge_in=False, stop=interrupts.Stop())
        with mock.patch.object(speech, "voice_on", return_value=False):
            self.assertIs(player.say("hi"), False)
        with mock.patch.object(speech, "voice_on", return_value=True), mock.patch.object(speech.threading, "Thread"), \
                mock.patch.object(speech.ui, "set_status"):
            self.assertTrue(player.say("hi"))


class LaterPasses(unittest.TestCase):
    """Sent back twice: what stays, and history's steps."""

    def setUp(self):
        saved = {k: _last_raw.get(k) for k in ("steps", "steps_said", "exchanges", "called", "chain")}
        _last_raw.update(steps=[], steps_said="", exchanges=[], called=set(), chain=None)
        self.addCleanup(_last_raw.update, saved)

    def follow(self, answer, more, calls, **k):
        def run(payload, model, on_text, on_sentence):
            _last_raw["exchanges"] = [{"name": c, "arguments": "{}", "result": "x"} for c in calls]
            return more
        with mock.patch.object(second_look, "_tool_rounds", side_effect=run):
            return second_look._follow_through({"messages": []}, [], answer, "m", None, None, "", "(Not from: go.)", **k)

    def test_the_promise_stays_and_the_stall_after_it_goes(self):
        first = self.follow("Let me read it first:", "I read it, and here is a long account of it. Let me fix it:", ["read_file"])
        at = _last_raw["went_on"]
        self.assertEqual(first[at:].strip()[:9], "I read it")
        full = self.follow(first, "Fixed: the footer says 2026 now, I checked it.", ["edit_file"], take=True, start=at)
        self.assertEqual(full, "Let me read it first:\n\nFixed: the footer says 2026 now, I checked it.")
        self.assertEqual(full[_last_raw["went_on"]:], "Fixed: the footer says 2026 now, I checked it.")
        steps = second_look.turn_steps(full)
        self.assertEqual([s.get("content", "note") for s in steps],
                         ["Let me read it first:", "note", "Fixed: the footer says 2026 now, I checked it."])
        self.assertEqual([x["name"] for x in steps[-1]["tools"]], ["read_file", "edit_file"])
        self.assertEqual([x["name"] for x in _last_raw["exchanges"]], ["read_file", "edit_file"])

    def test_replacing_all_of_it_leaves_no_steps(self):
        first = self.follow("Let me read it first:", "It's all done, every last bit of it~", ["read_file"])
        full = self.follow(first, "Now it's really done: the footer says 2026.", ["edit_file"], take=True)
        self.assertEqual(full, "Now it's really done: the footer says 2026.")
        self.assertIsNone(second_look.turn_steps(full))
        self.assertEqual([x["name"] for x in _last_raw["exchanges"]], ["read_file", "edit_file"])

    def test_the_same_opening_again_isnt_taken_for_an_addition(self):
        full = self.follow("Your inbox is empty tonight, love.", "Your inbox is empty tonight, love. And it's sent.", ["send_email"], take=True)
        self.assertEqual(full[_last_raw["went_on"]:], full)


if __name__ == "__main__":
    unittest.main()
