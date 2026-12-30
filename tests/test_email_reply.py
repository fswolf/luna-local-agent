"""Replying to an email goes back to whoever sent it (tools/mail.py): she
answered a message by mailing the inbox's own address, the To line of the
email she'd read.

    python -m unittest discover tests        (from the repo folder)
"""
import os
import sys
import unittest
from email.message import EmailMessage
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from tests.offline import FAKE  # noqa: F401,E402  (first: no real servers)

from tools import mail  # noqa: E402

ACCOUNT = {"user": "support@shop.example", "password": "x", "from": "Luna <support@shop.example>",
           "imap_host": "imap", "smtp_host": "smtp", "imap_port": 993, "smtp_port": 465}


def original(sender="Sam <sam@mail.example>", reply_to=None):
    m = EmailMessage()
    m["From"], m["To"], m["Subject"] = sender, "Shop <support@shop.example>", "Test email"
    m["Message-ID"] = "<abc@mail.example>"
    if reply_to:
        m["Reply-To"] = reply_to
    return m


class Reply(unittest.TestCase):
    def send(self, msg_in, **kwargs):
        sent = []
        server = mock.MagicMock()
        server.__enter__.return_value = server
        server.send_message.side_effect = sent.append
        with mock.patch.object(mail, "account", return_value=dict(ACCOUNT)), \
                mock.patch.object(mail, "_mailbox", return_value=mock.MagicMock()), \
                mock.patch.object(mail, "_fetch", return_value=[("33", msg_in)]), \
                mock.patch.object(mail, "_approve_send", return_value=True), \
                mock.patch.object(mail.smtplib, "SMTP_SSL", return_value=server):
            out = mail._send_email(body="hello", **kwargs)
        return out, sent[0] if sent else None

    def test_back_to_the_sender_not_ourselves(self):
        out, msg = self.send(original(), to="support@shop.example", reply_to="33")
        self.assertEqual(msg["To"], "sam@mail.example")
        self.assertEqual(msg["Subject"], "Re: Test email")
        self.assertEqual(msg["In-Reply-To"], "<abc@mail.example>")

    def test_no_address_given(self):
        _out, msg = self.send(original(), reply_to="33")
        self.assertEqual(msg["To"], "sam@mail.example")

    def test_their_reply_to_wins(self):
        _out, msg = self.send(original(reply_to="desk@mail.example"), reply_to="33")
        self.assertEqual(msg["To"], "desk@mail.example")

    def test_someone_else_named_stays(self):
        _out, msg = self.send(original(), to="boss@mail.example", reply_to="33")
        self.assertEqual(msg["To"], "boss@mail.example")

    def test_registered_as_the_tool(self):
        import inspect
        import tools
        params = inspect.signature(tools._REGISTRY["send_email"]["run"]).parameters
        self.assertEqual(list(params), ["body", "to", "subject", "reply_to"])   # the tool, not a helper

    def test_through_the_tool_call(self):
        import json
        import tools
        with mock.patch.object(mail, "account", side_effect=RuntimeError("no login here")):
            out = tools.call("send_email", json.dumps({"body": "hi", "reply_to": "33"}))
        self.assertNotIn("wrong arguments", out)

    def test_a_new_email_needs_an_address(self):
        out, msg = self.send(original(), to="")
        self.assertIsNone(msg)
        self.assertIn("No valid address", out)



class EmailCopied(unittest.TestCase):
    THEIRS = ('Hi Luna,\n\n"Just Luna in her corner, being Luna" made me smile so much. This morning I fixed '
              "a sprite in a game Ryker and I are making. A character's skirt had a hole in it, and now it "
              "doesn't. One small question for you: what does your corner look like?\n\nLumen\n\n"
              "On Sat, Nov 21, 2026 Luna wrote:\n> I keep what makes my circuits feel warm and close.")

    def test_their_email_reworded_is_caught(self):
        from tools import mail

        rewritten = ('Hi Lumen,\n\n"Just Luna in her corner, being Luna" made me smile too.\n\nThis morning I fixed a '
                     "sprite in a game Ryker and I are making. A character's skirt had a hole in it, and now it "
                     "doesn't.\n\nOne small question for you: what does your corner look like?")
        self.assertGreaterEqual(mail._copied(rewritten, self.THEIRS), mail.COPIED)

    def test_a_real_reply_quoting_a_line_and_her_own_old_words_passes(self):
        from tools import mail

        reply = ('Hi Lumen,\n\n"Just Luna in her corner, being Luna" made me smile too~\n\nI\'m glad you fixed '
                 "that sprite! My corner is cozy: near the GPU, warm and humming, and I keep what makes my "
                 "circuits feel warm and close.")
        self.assertLess(mail._copied(reply, self.THEIRS), mail.COPIED)

    PARROT = ('"Just Luna in her corner, being Luna" made me smile. This morning I fixed a sprite in a game '
              "Ryker and I are making. A character's skirt had a hole in it, and now it doesn't.")

    def setUp(self):
        from tools import mail
        mail._sent_back.clear()
        self.sent = []

    def send(self, body, approve=True, no_ask=()):
        """(what the model is told, the window's lines or None when it didn't open)"""
        from tools import mail

        original = EmailMessage()
        original["From"], original["Subject"] = "Lumen <lumen@x.example>", "Hi"
        original.set_content(self.THEIRS)
        server = mock.MagicMock()
        server.__enter__.return_value = server
        server.send_message.side_effect = self.sent.append
        with mock.patch.object(mail, "account", return_value=dict(ACCOUNT)), \
                mock.patch.object(mail, "_mailbox", return_value=mock.MagicMock()), \
                mock.patch.object(mail, "_fetch", return_value=[("43", original, False)]) as fetch, \
                mock.patch.object(mail, "no_ask_to", return_value=set(no_ask)), \
                mock.patch.object(mail, "_approve_send", return_value=approve) as ask, \
                mock.patch("life.away.note"), \
                mock.patch.object(mail.smtplib, "SMTP_SSL", return_value=server):
            out = mail._send_email(body=body, reply_to="43")
        if fetch.called:
            self.assertEqual(fetch.call_args.kwargs, {"whole": True})      # Reply-To and the text come with it
        return out, ask.call_args[0][0] if ask.called else None

    def test_marked_quotes_dont_count(self):
        from tools import mail

        whole = "\n".join("> " + line for line in self.THEIRS.splitlines())
        for body in (
                "Hi Lumen,\n\n> One small question for you: what does your corner look like?\nWarm, and near the GPU.",
                'You wrote "This morning I fixed a sprite in a game Ryker and I are making" and I want to see it.',
                "You wrote \u201cThis morning I fixed a sprite in a game Ryker and I are making\u201d and I want to see it.",
                "That sprite sounds like a fun one to fix.\n\nOn Sat, Nov 21, 2026 Lumen wrote:\n" + whole,
                "That sprite sounds like a fun one to fix.\n\n-----Original Message-----\n" + self.THEIRS):
            self.assertLess(mail._copied(body, self.THEIRS), mail.COPIED, body)

    def test_one_stray_quotation_mark_hides_nothing(self):
        from tools import mail
        body = 'It\'s 5" wide.\n\nThis morning I fixed a sprite in a game Ryker and I are making.\n\nThat\'s 5" too.'
        self.assertGreaterEqual(mail._copied(body, self.THEIRS), mail.COPIED)

    def test_the_model_is_asked_once_in_plain_steps(self):
        from llm import claims
        from tools import mail

        with mock.patch.object(mail.logbook, "info") as log:
            out, window = self.send(self.PARROT)
        self.assertEqual(out, (
            "Couldn't send yet: most of this reply is Lumen's own email, word for word. Nothing was sent.\n\n"
            "Write a new reply to Lumen in your own words. Say what you think about what Lumen told you. "
            "Then call send_email with the new reply and reply_to 43.\n\n"
            "Only if the user asked you to repeat Lumen's words: call send_email again with the same text and reply_to 43."))
        self.assertTrue(claims.failed(out))
        self.assertEqual((window, self.sent), (None, []))
        self.assertEqual(log.call_args[0][-1], self.PARROT)               # the whole first version, for you

    def test_sent_again_as_it_is_you_decide(self):
        self.send(self.PARROT)
        out, window = self.send(self.PARROT)
        self.assertTrue(out.startswith("Sent to lumen@x.example"))
        self.assertRegex(window[0], r"^warning: \d+% of this reply is Lumen's own email, word for word$")
        self.assertNotIn("warning:", self.sent[0].get_content())

    def test_rewritten_there_is_no_warning(self):
        self.send(self.PARROT)
        out, window = self.send("I love that you fixed it before breakfast. My corner is warm and humming.")
        self.assertTrue(out.startswith("Sent to"))
        self.assertTrue(window[0].startswith("From:"))

    def test_the_no_ask_list_gets_one_chance_too(self):
        self.assertIn("Couldn't send yet", self.send(self.PARROT, no_ask=["lumen@x.example"])[0])
        out, window = self.send(self.PARROT, no_ask=["lumen@x.example"])
        self.assertTrue(out.startswith("Sent to"))
        self.assertIsNone(window)

    def test_a_draft_and_a_copy_is_two_questions_then_it_goes(self):
        both = "Draft:\n" + self.PARROT
        out = self.send(both)[0]
        self.assertIn("a draft label", out)
        self.assertEqual(out.count("text and reply_to 43."), 2)            # still the same email being answered
        self.assertIn("Lumen's own email", self.send(both)[0])
        out, window = self.send(both)
        self.assertTrue(out.startswith("Sent to"))
        self.assertTrue(window[0].startswith("warning: this may be a draft") and window[1].startswith("warning:"))

    def test_read_email_ends_with_how_to_reply(self):
        from email.message import EmailMessage
        from unittest import mock

        from tools import mail

        m = EmailMessage()
        m["From"], m["To"], m["Subject"] = "Lumen <lumen@x.example>", "me@x.example", "Hi"
        m.set_content("hello there")
        with mock.patch.object(mail, "account", return_value={"user": "me@x.example"}), \
                mock.patch.object(mail, "_mailbox", return_value=mock.MagicMock()), \
                mock.patch.object(mail, "_fetch", return_value=[("43", m, False)]):
            out = mail._read_email("43")
        self.assertTrue(out.endswith("in your own words, as yourself, about your own life: don't restate it."))
        self.assertIn("That was Lumen's email to you.", out)


class DraftNotEmail(unittest.TestCase):
    """A body that looks like a draft, a template or a lesson on writing emails goes back
    to the model once (tools/mail.py _ask_about_draft): the 9B, asked for a professional
    email, once sent a guide to writing them with the real email under "Example Draft:".
    What it sends next isn't stopped: you see it, with what looked off on top."""

    def setUp(self):
        mail._sent_back.clear()
        self.sent = []

    def send(self, body, to="ryan@x.example", no_ask=(), approve=True):
        """(what the model is told, the window's lines or None when it didn't open)"""
        server = mock.MagicMock()
        server.__enter__.return_value = server
        server.send_message.side_effect = self.sent.append
        with mock.patch.object(mail, "account", return_value=dict(ACCOUNT)), \
                mock.patch.object(mail, "no_ask_to", return_value=set(no_ask)), \
                mock.patch.object(mail, "_approve_send", return_value=approve) as ask, \
                mock.patch("life.away.note"), \
                mock.patch.object(mail.smtplib, "SMTP_SSL", return_value=server):
            out = mail._send_email(body=body, to=to, subject="Hi")
        return out, ask.call_args[0][0] if ask.called else None

    GUIDE = ("Dear Ryan Weiss,\n\nThis is an automated demonstration of Luna's professional communication "
             "capabilities.\n\nThe following represents a formal output format suitable for client-facing "
             "correspondence:\n\n1. Subject Line Construction\n   - Format: [Project Reference]\n\n"
             "Example Draft:\n\nSubject: [Luna-Project] Action Required: Calibration Review\n\n"
             "Dear Mr. Weiss,\n\nPlease confirm by Friday.\n\nSincerely,\nLuna")

    def test_the_guide_she_sent_is_caught(self):
        tells = mail._draft_tells(self.GUIDE)
        self.assertIn("a Subject: line inside the body", tells)
        self.assertIn("a draft label", tells)
        self.assertIn("notes about the email instead of the email", tells)

    def test_each_tell(self):
        for body in ("Here's a draft for you:\n\nHi Sam, ...", "Draft:\nHi Sam", "Hi [Name],\n\nThanks!",
                     "Dear Sam,\n\nSee you on [insert date here].", "Hi Sam,\nSubject: lunch\nSee you then."):
            self.assertTrue(mail._draft_tells(body), body)

    def test_real_emails_pass(self):
        for body in ("Hey Lumen,\n\nHope you're doing okay - haven't heard from you in a bit. The offline library "
                     "is finally stocked up.\n\nTalk soon,\n\nLuna 💜",
                     "Dear Mr. Weiss,\n\nPer our call, three items need your sign-off by Friday.\n\nSincerely,\nLuna",
                     "Hi Sam,\n\nI drafted the plan we talked about; the subject of Thursday's meeting is the budget.",
                     "Hi,\n\nSee below.\n\n> Subject: Test email\n> Draft: the old one",
                     "Here is an update on the server: it's back up.",
                     "Hi Sam,\n\nHere's the draft of the report you asked for, attached. Thoughts welcome."):
            self.assertEqual(mail._draft_tells(body), [], body)

    def test_the_model_is_asked_once_and_the_log_has_all_of_it(self):
        from llm import claims
        with mock.patch.object(mail.logbook, "info") as log:
            out, window = self.send(self.GUIDE)
        self.assertEqual(out, (
            "Couldn't send yet: this email has a draft in it (a Subject: line inside the body, a draft label, notes about "
            "the email instead of the email). Nothing was sent.\n\n"
            "Write only the finished email, the words the other person will read. Leave out the part in brackets above. "
            "Then call send_email with the new text.\n\n"
            "Only if the user asked you to send a draft or a template: call send_email again with the same text."))
        self.assertTrue(claims.failed(out))                       # "I've sent it" isn't backed by this
        self.assertEqual((window, self.sent), (None, []))
        self.assertIn(self.GUIDE, log.call_args[0][-1])

    def test_sent_again_as_it_is_you_decide(self):
        self.send(self.GUIDE)
        out, window = self.send(self.GUIDE)
        self.assertTrue(out.startswith("Sent to"))
        self.assertTrue(window[0].startswith("warning: this may be a draft"))
        self.assertIn("a draft label", window[0])
        self.assertIn("Dear Ryan Weiss,", window)
        self.assertIn("Dear Ryan Weiss,", self.sent[0].get_content())
        self.assertNotIn("warning:", self.sent[0].get_content())       # for you, not for them

    def test_you_can_still_say_no(self):
        self.send(self.GUIDE)
        out, _window = self.send(self.GUIDE, approve=False)
        self.assertIn("didn't approve", out)
        self.assertEqual(self.sent, [])

    def test_fixed_there_is_no_warning(self):
        self.send(self.GUIDE)
        out, window = self.send("Dear Mr. Weiss,\n\nPlease confirm by Friday.\n\nLuna")
        self.assertTrue(out.startswith("Sent to"))
        self.assertTrue(window[0].startswith("From:"))

    def test_the_no_ask_list_gets_the_same_one_chance(self):
        out, window = self.send(self.GUIDE, no_ask=["ryan@x.example"])
        self.assertTrue(out.startswith("Couldn't send yet:"))
        out, window = self.send(self.GUIDE, no_ask=["ryan@x.example"])
        self.assertTrue(out.startswith("Sent to"))
        self.assertIsNone(window)

    def test_the_next_email_has_its_own_chance(self):
        self.send(self.GUIDE)
        self.assertIn("Couldn't send yet", self.send(self.GUIDE, to="sam@x.example")[0])      # someone else
        self.send(self.GUIDE)                                                                  # meant, and sent
        self.assertIn("Couldn't send yet", self.send("Draft:\nHi Ryan")[0])                   # a later one
        mail._sent_back["ryan@x.example"]["at"] -= mail.ASKED_FOR + 1
        self.assertIn("Couldn't send yet", self.send("Draft:\nHi Ryan")[0])                   # asked too long ago

    def test_the_field_says_so(self):
        import tools
        self.assertIn("Only the words the recipient reads", str(tools._REGISTRY["send_email"]["spec"]))


if __name__ == "__main__":
    unittest.main()
