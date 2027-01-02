"""The authwatch plugin (plugins/authwatch.py): host checks and the state diff,
with the ssh command a fake, so no real server is contacted."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from tests.offline import FAKE  # noqa: E402,F401  (first: no real servers)

from plugins import authwatch  # noqa: E402


def new_snap(users=None, groups=None, members=None, login_ips=None, fail_ips=None,
             fail_count=0, cron_hash="c", timers_hash="t", sudo_hash="s"):
    return {
        "users": dict(users or {}),
        "groups": list(groups or []),
        "members": {g: list(m) for g, m in (members or {}).items()},
        "login_ips": list(login_ips or []),
        "fail_ips": list(fail_ips or []),
        "fail_count": fail_count,
        "cron_hash": cron_hash,
        "timers_hash": timers_hash,
        "sudo_hash": sudo_hash,
        "errors": [],
    }


def old_snap(users=None, groups=None, members=None, login_ips_seen=None,
             fail_alerted=False, cron_hash="c", timers_hash="t", sudo_hash="s"):
    return {
        "users": dict(users or {}),
        "groups": list(groups or []),
        "members": {g: list(m) for g, m in (members or {}).items()},
        "login_ips_seen": list(login_ips_seen or []),
        "fail_alerted": fail_alerted,
        "cron_hash": cron_hash,
        "timers_hash": timers_hash,
        "sudo_hash": sudo_hash,
        "errors": [],
    }


class HostsFile(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="authwatch-")
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.file = os.path.join(self.tmp, "authwatch.json")
        patcher = mock.patch.object(authwatch, "HOSTS_FILE", self.file)
        patcher.start()
        self.addCleanup(patcher.stop)

    def write(self, data):
        with open(self.file, "w", encoding="utf-8") as f:
            json.dump(data, f)

    def test_parses_and_normalizes_hosts(self):
        self.write({"hosts": ["local", "", "ryan@192.168.0.82", "ryan@192.168.0.82"]})
        self.assertEqual(authwatch.hosts(), ["local", "ryan@192.168.0.82"])

    def test_a_missing_file_and_bad_json_are_told_apart(self):
        with self.assertRaises(authwatch.Cant) as ctx:
            authwatch.hosts()
        self.assertIn("No authwatch hosts file:", str(ctx.exception))
        with open(self.file, "w", encoding="utf-8") as f:
            f.write("{not json")
        with self.assertRaises(authwatch.Cant) as ctx:
            authwatch.hosts()
        self.assertIn("isn't valid JSON", str(ctx.exception))

    def test_wrong_shape_is_refused(self):
        self.write({"hosts": "ryan@host"})
        with self.assertRaises(authwatch.Cant):
            authwatch.hosts()


class Parsing(unittest.TestCase):
    def test_parses_a_snapshot(self):
        out = "\n".join([
            "USERS\t0\troot", "USERS\t1000\talice", "USERS\t900\tsvc",
            "GROUPS\twheel", "MEMBER\tsudo\talice", "MEMBER\twheel\tbob",
            "LOGIN\t192.0.2.5", "LOGIN\t2001:db8::1", "LOGIN\t192.0.2.5",
            "FAILCOUNT\t3", "FAILIP\t203.0.113.9",
            "CRON\tdeadbeef", "TIMERS\tcafebabe", "SUDO\tfeedface",
            "ERR\tsomething unreadable", "SUDO_UNREADABLE",
            "END\tok",
        ])
        got = authwatch._parse(out)
        self.assertEqual(got["users"], {"root": 0, "alice": 1000, "svc": 900})
        self.assertEqual(got["groups"], ["wheel"])
        self.assertEqual(got["members"], {"sudo": ["alice"], "wheel": ["bob"]})
        self.assertEqual(got["login_ips"], ["192.0.2.5", "2001:db8::1"])
        self.assertEqual(got["fail_count"], 3)
        self.assertEqual(got["fail_ips"], ["203.0.113.9"])
        self.assertEqual(got["cron_hash"], "deadbeef")
        self.assertEqual(got["timers_hash"], "cafebabe")
        self.assertEqual(got["sudo_hash"], "feedface")
        self.assertIn("something unreadable", got["errors"])
        self.assertIn("sudoers unreadable (needs root)", got["errors"])


class Changes(unittest.TestCase):
    def test_extra_root_is_said_even_on_the_first_look(self):
        new = new_snap(users={"root": 0, "evil": 0})
        self.assertEqual(authwatch.changes(None, new, "host", 5),
                         [("root", "Extra root account evil on host.")])

    def test_new_user_group_member_and_address(self):
        old = old_snap(users={"root": 0, "svc": 900}, groups=["wheel"],
                       members={"sudo": []}, login_ips_seen=["192.0.2.5"])
        new = new_snap(users={"root": 0, "svc": 900, "app": 999},
                       groups=["wheel", "docker"], members={"sudo": ["alice"]},
                       login_ips=["192.0.2.5", "198.51.100.7"])
        got = authwatch.changes(old, new, "host", 5)
        self.assertIn(("user", "New user app on host."), got)
        self.assertIn(("group", "New group docker on host."), got)
        self.assertIn(("member", "alice added to sudo on host."), got)
        self.assertIn(("login", "Login from a new address 198.51.100.7 on host."), got)

    def test_a_new_extra_root_is_not_also_a_new_user(self):
        old = old_snap(users={"root": 0})
        new = new_snap(users={"root": 0, "evil": 0})
        got = authwatch.changes(old, new, "host", 5)
        self.assertEqual([w for w, _ in got], ["root"])

    def test_an_old_address_coming_back_is_not_new(self):
        old = old_snap(login_ips_seen=["192.0.2.5"])
        new = new_snap(login_ips=["192.0.2.5"])
        self.assertEqual(authwatch.changes(old, new, "host", 5), [])

    def test_rotating_failed_sources_roll_into_the_spike_not_per_ip(self):
        old = old_snap(fail_alerted=False)
        new = new_snap(fail_count=6, fail_ips=["203.0.113.1", "203.0.113.2"])
        got = authwatch.changes(old, new, "host", 5)
        fails = [t for w, t in got if w == "fail"]
        self.assertEqual(len(fails), 1)
        self.assertIn("6 failed logins on host", fails[0])

    def test_a_spike_below_threshold_says_nothing(self):
        old = old_snap(fail_alerted=False)
        new = new_snap(fail_count=4)
        self.assertEqual(authwatch.changes(old, new, "host", 5), [])

    def test_cron_timer_and_sudo_changes(self):
        old = old_snap(cron_hash="a", timers_hash="b", sudo_hash="c")
        new = new_snap(cron_hash="a2", timers_hash="b2", sudo_hash="c2")
        got = authwatch.changes(old, new, "host", 5)
        self.assertIn(("cron", "Cron changed on host."), got)
        self.assertIn(("timer", "Systemd timers changed on host."), got)
        self.assertIn(("sudo", "Sudoers changed on host."), got)

    def test_unreadable_hashes_do_not_alert(self):
        old = old_snap(cron_hash=None, timers_hash=None, sudo_hash=None)
        new = new_snap(cron_hash="a", timers_hash="b", sudo_hash="c")
        self.assertEqual(authwatch.changes(old, new, "host", 5), [])


class Finalize(unittest.TestCase):
    def test_first_look_flags_an_existing_spike(self):
        new = new_snap(fail_count=8, login_ips=["192.0.2.5"], fail_ips=["203.0.113.9"])
        got = authwatch._finalize(new, None, 5, 500)
        self.assertTrue(got["fail_alerted"])
        self.assertEqual(got["login_ips_seen"], ["192.0.2.5"])
        self.assertEqual(got["fail_ips_seen"], ["203.0.113.9"])

    def test_a_burst_is_said_once_then_again_after_it_drops(self):
        old = old_snap(fail_alerted=False)
        up = new_snap(fail_count=6)
        self.assertTrue(any(w == "fail" for w, _ in authwatch.changes(old, up, "host", 5)))
        flagged = authwatch._finalize(up, old, 5, 500)
        down = new_snap(fail_count=2)
        self.assertFalse(any(w == "fail" for w, _ in authwatch.changes(flagged, down, "host", 5)))
        cleared = authwatch._finalize(down, flagged, 5, 500)
        self.assertFalse(cleared["fail_alerted"])
        again = new_snap(fail_count=7)
        self.assertTrue(any(w == "fail" for w, _ in authwatch.changes(cleared, again, "host", 5)))

    def test_seen_addresses_accumulate_and_are_capped(self):
        old = old_snap(login_ips_seen=["a", "b"])
        new = new_snap(login_ips=["c", "d", "e"])
        got = authwatch._finalize(new, old, 5, 4)
        self.assertEqual(got["login_ips_seen"], ["b", "c", "d", "e"])


class Running(unittest.TestCase):
    def test_remote_command_puts_dash_dash_before_the_host(self):
        with mock.patch.object(authwatch.subprocess, "run") as run:
            run.return_value = subprocess.CompletedProcess([], 0, "USERS\t0\troot\nEND\tok\n", "")
            authwatch._run("ryan@host", "echo")
            argv = run.call_args.args[0]
        self.assertEqual(argv[0], "ssh")
        self.assertIn("BatchMode=yes", argv)
        self.assertEqual(argv[-4:], ["--", "ryan@host", "bash", "-s"])

    def test_the_script_uses_a_window_not_lifetime(self):
        self.assertNotIn("lastb", authwatch._SCRIPT)
        self.assertIn("--since=-__WINDOW__min", authwatch._SCRIPT)
        self.assertIn("[Aa]ccepted", authwatch._SCRIPT)
        self.assertIn("Failed password", authwatch._SCRIPT)
        self.assertIn("Invalid user", authwatch._SCRIPT)
        self.assertIn("not seeing messages", authwatch._SCRIPT)

    def test_incomplete_output_is_a_miss_and_changes_nothing(self):
        with mock.patch.object(authwatch, "hosts", lambda: ["local"]), \
                mock.patch.object(authwatch, "_run", lambda host, script: "USERS\t0\troot\n"), \
                mock.patch.object(authwatch, "_save_state"), \
                mock.patch.object(authwatch, "_tell") as tell, \
                mock.patch.object(authwatch, "settings", lambda: {"every": 300, "fail_window": 10, "fail_threshold": 5, "max_seen": 500}):
            authwatch._state.clear()
            authwatch._misses.clear()
            seen = authwatch._look(tell=True)
        self.assertEqual(seen["local"], "incomplete output (the session may have dropped)")
        self.assertEqual(authwatch._state, {})
        tell.assert_not_called()

    def test_the_window_is_substituted(self):
        captured = {}
        with mock.patch.object(authwatch, "hosts", lambda: ["local"]), \
                mock.patch.object(authwatch, "_run", lambda host, script: captured.setdefault("s", script) or "END\tok\n"), \
                mock.patch.object(authwatch, "_save_state"), \
                mock.patch.object(authwatch, "_tell"), \
                mock.patch.object(authwatch, "settings", lambda: {"every": 3600, "fail_window": 10, "fail_threshold": 5, "max_seen": 500}):
            authwatch._look(tell=False)
        self.assertIn("--since=-10min", captured["s"])
        self.assertIn("--since=-60min", captured["s"])
        self.assertNotIn("__WINDOW__", captured["s"])
        self.assertNotIn("__LOGIN_WINDOW__", captured["s"])


class Tool(unittest.TestCase):
    def test_a_missing_hosts_file_returns_text_not_an_exception(self):
        with mock.patch.object(authwatch, "HOSTS_FILE", "/nonexistent/authwatch.json"):
            out = authwatch._authwatch_status()
        self.assertIn("No authwatch hosts file:", out)

    def test_status_reads_state_without_looking(self):
        with mock.patch.object(authwatch, "hosts", lambda: ["host1"]), \
                mock.patch.object(authwatch, "look") as look, \
                mock.patch.object(authwatch.time, "time", lambda: 1000.0):
            snap = new_snap(users={"root": 0}, fail_count=2)
            snap["login_ips_seen"] = ["192.0.2.5"]
            snap["at"] = 940.0
            authwatch._state = {"host1": snap}
            authwatch._misses = {}
            out = authwatch._authwatch_status()
        look.assert_not_called()
        self.assertIn("host1:", out)
        self.assertIn("failed logins 2", out)
        self.assertIn("looked 60 seconds ago", out)

    def test_registered_as_outside_not_looks(self):
        import tools
        self.assertIn("authwatch_status", tools.OUTSIDE)
        self.assertNotIn("authwatch_status", tools.LOOKS)


if __name__ == "__main__":
    unittest.main()
