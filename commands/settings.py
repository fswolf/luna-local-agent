"""Settings and tools: /settings, /preset, /set, /tools, /tooltest, /context, /allow, /mcp,
/plugins.

Part of the commands package; see commands/__init__.py.
"""
import os
import threading

import config
from core import logbook
import plugins
from web import portrait_window
import ui

from . import ctx


def _open(url, profile):
    """A settings page: inside the desktop app (LUNA_SHELL) a window of the app's,
    like the portrait and the rest (open_app); otherwise the default browser, as
    before, with its output kept off her screen."""
    if os.environ.get("LUNA_SHELL"):
        portrait_window.open_app(url, 1000, 900, profile=profile)
    else:
        portrait_window.quiet_open(url)


def handle(text):
    """True when text was one of these commands (and it ran)."""
    if text == "/settings":

        from web import settings_web

        if not config.MONITOR_ENABLED:
            ui.add_message("system", "The settings page needs the live monitor - set monitor.enabled "
                           "to true in config.json and restart. Tab three times has the everyday ones.")
            return True


        _open(settings_web.url(), "luna-settings")
        ui.add_message("system", f"Settings: {settings_web.url()}")
        return True

    if text == "/roleplay" or text.startswith("/roleplay "):
        _roleplay(text[len("/roleplay"):].strip().lower())
        return True

    if text == "/connections":
        from web import connections_web

        if not config.MONITOR_ENABLED:
            ui.add_message("system", "The connections page needs the live monitor - set monitor.enabled "
                           "to true in config.json and restart. /plugins and /mcp list them here.")
            return True

        _open(connections_web.url(), "luna-connections")
        ui.add_message("system", f"Connections: {connections_web.url()}")
        return True

    if text == "/preset" or text.startswith("/preset "):
        from web import settings_web
        from config.presets import PRESETS

        name = text[len("/preset"):].strip().lower()

        if not name:
            ui.add_message("system", "\n".join(
                ["Presets (/preset <name>):"]
                + [f"  {n}: {p['about']}" for n, p in PRESETS.items() if p.get("kind") != "size"]
                + ["Model size (one of these as well):"]
                + [f"  {n}: {p['about']}" for n, p in PRESETS.items() if p.get("kind") == "size"]))
            return True

        _ok, said, _entry = settings_web.preset(name)
        ui.add_message("system", said)
        return True

    if text == "/set" or text.startswith("/set "):
        parts = text.split(None, 2)

        if len(parts) == 1:
            grouped = {}

            for path in sorted(config.SETTINGS):
                section = path.split(".")[0] if "." in path else ""
                grouped.setdefault(section, []).append(path)

            lines = ["Change any of these with /set <name> <value> (the settings pane, "
                     "Tab three times, lists every setting with what it does):"]

            for section, paths in grouped.items():
                lines.append(f"  [{section or 'general'}]")

                for path in paths:
                    _name, live = config.SETTINGS[path]
                    lines.append("    {:32} {}{}".format(
                        path, config.current(path),
                        "" if live else "   (needs a restart)",
                    ))

            ui.add_message("system", "\n".join(lines))
            return True

        from config.schema import SCHEMA

        if len(parts) == 2:
            path = parts[1]

            if path not in config.SETTINGS and path not in SCHEMA and not path.startswith("nightstand."):
                ui.add_message("system", f"No setting called {path!r}. /set lists them; "
                               "the settings pane (Tab three times) has every one.")
                return True

            ui.add_message("system", f"{path} = {_shown(path, config.current(path))}")
            return True

        path, value = parts[1], parts[2]

        try:
            # the table's settings may apply now; any other one the schema
            # knows (plugins, the theme...) is saved for the next start
            applied, live = (config.save_setting(path, value) if path in config.SETTINGS
                             else config.save_any(path, value) if path in SCHEMA or path.startswith("nightstand.")
                             else config.save_setting(path, value))
        except ValueError as e:
            ui.add_message("system", f"Couldn't set that: {e}")
            return True
        except OSError as e:
            ui.add_message("system", f"Couldn't write {config.file_of(path)}: {e}")
            return True

        # What the settings pane does after a change, the same here: stt.mode
        # tells the hands-free loop, the portrait's settings tell an open
        # portrait (background, framing, lights...). It says if that fails.
        from ui import settings_pane

        settings_pane._after(path, applied)

        ui.add_message(
            "system",
            "{} = {}{}".format(
                path, _shown(path, applied),
                " - saved" if live else " - saved, takes effect on restart",
            ),
        )
        return True

    if text == "/tools":
        import llm

        if not llm.tools_active():
            ui.add_message(
                "system",
                "Tool calling is off or unsupported by this model - "
                "keyword triggers are handling reminders and search.",
            )
            return True

        import tools as tool_registry

        live, possible = tool_registry.budget()
        saved = possible - live
        header = f"{live} tokens of tool schemas in every prompt"

        if saved:
            header += f" ({saved} saved by switches)"

        lines = [header + " - Tab twice to change them:"]

        # A tool that isn't offered is invisible otherwise, and "why
        # didn't she look at my screen" has exactly one answer worth
        # printing: because she wasn't told she could.
        for name, on, ready, why, cost in tool_registry.inventory():
            if not ready:
                lines.append(f"   -- {name:<16} {why}")
            else:
                lines.append(
                    f"  {'on ' if on else 'off'} {name:<16} {cost:>5} tok"
                )

        ui.add_message("system", "\n".join(lines))
        return True

    if text == "/tooltest":
        import diagnose

        ui.add_message(
            "system",
            "Running the tool-calling check - {} requests, a minute or "
            "two on a local model. Results appear as they finish. "
            "Nothing is scheduled or remembered.".format(len(diagnose.PROBES) * 2),
        )

        def check():
            import diagnose

            def show(line):
                # One message per line, as it happens - a local model
                # takes long enough that waiting for the whole report
                # looks identical to a hang.
                if line.strip():
                    ui.add_message("system", line)
                    logbook.info("diagnose", "%s", line)

            try:
                lines = diagnose.tool_calling(ctx.model, report=show)

                # A clean sweep is the interesting case: the model can
                # call tools, but doesn't when it matters. The only
                # thing left between the probe and a real turn is the
                # prompt, so bisect it.
                if any("healthy here" in line for line in lines):
                    show("")
                    diagnose.prompt_bisect(ctx.model, report=show)
            except Exception as e:
                logbook.exception("diagnose", "tool check failed")
                ui.add_message("system", f"Tool check failed: {e}")

        threading.Thread(target=check, daemon=True).start()
        return True

    if text.strip() in ("/plugins", "/plugin"):
        ui.add_message("system", plugins.overview())
        return True

    if text == "/context":
        import llm

        try:
            parts, total, window = llm.prompt_budget()
        except Exception as e:
            ui.add_message("system", f"Couldn't size the prompt: {e}")
            return True

        rows = "\n".join(f"  {v:6d}  {k}" for k, v in parts.items())
        verdict = (
            f"  {total:6d}  total, of a {window}-token context "
            f"({100 * total // window}% full)" if window else
            f"  {total:6d}  total (LM Studio didn't report the context length)"
        )
        warning = ""

        if window and total >= window * 0.8:
            warning = (
                "\nThat's too close. Options: /clear the conversation, lower "
                "history.max_raw_messages or long_term_memory.context_facts "
                "with /set, or raise the context length in LM Studio."
            )

        from core import history

        sized = history.explain()
        kept = (f"\nHistory kept word for word: {sized['keep']} messages, summary up to {sized['chars']} "
                f"characters ({sized['why'] or 'your history settings'}).")
        steady = ("\nThe clock, the live lines, the mood and the memories picked for your message ride in a "
                  "note on your message (llm.stable_prompt), so llama-server reuses the rest from the last turn."
                  if llm.stable_prompt() else "")
        ui.add_message(
            "system",
            f"Roughly what every turn sends (tokens):\n{rows}\n{verdict}{warning}{kept}{steady}",
        )
        return True

    if text in ("/allow", "/allow off"):
        from tools import files as file_tools
        from tools import shell as shell_tools
        from tools import shell_risk

        if text.endswith("off"):
            file_tools.allow_all(False)
            shell_tools.allow_all(False)
            ui.add_message("system", "File changes and commands ask again.")
        else:
            saved = str(getattr(config, "FILES_WRITE", "ask")).lower()
            ui.add_message("system", "File changes: " + (
                "allowed (Write is set to allow in the tools pane - space it back to ask)"
                if saved == "allow" else
                "allowed without asking until restart (the agent folder, ~/.config and "
                "~/.local still ask) - /allow off" if file_tools.allow_all()
                else "every one asks. Press A on a file popup to stop asking this session.")
                + "\nCommands: " + (
                f"yes to all until restart, except {shell_risk.STILL_ASKS} - /allow off" if shell_tools.allow_all()
                else f"every one asks. Press A on a command popup for yes to all, except {shell_risk.STILL_ASKS}."))
        return True

    if text == "/mcp":
        from core import mcpclient

        ui.add_message("system", mcpclient.status())
        return True

    if text.startswith("/mcp "):
        # /mcp city: that server; /mcp city on|off: switch it. Never on to her:
        # "/mcp city" once went to the model as a message, and she played at joining.
        from core import connections, mcpclient

        name, _, word = text[5:].strip().partition(" ")
        word = word.strip().lower()
        mcpclient.reload_servers()              # one just added to config.json counts
        found = mcpclient.describe(name)
        if found is None:
            known = ", ".join(sorted(getattr(config, "MCP_SERVERS", {}) or {})) or "none"
            plugin = plugins.get(name)
            ui.add_message("system", f"{name} is a plugin, not one of your servers: /{plugin.name} shows it." if plugin
                           else f"No MCP server called {name} in config.json (yours: {known}). /mcp lists them.")
        elif word in ("on", "off"):
            _ok, message = connections.switch(f"server:{name}", word == "on")
            ui.add_message("system", message)
        elif word:
            ui.add_message("system", f"/mcp {name} on|off, or /mcp {name} on its own to see it.")
        else:
            ui.add_message("system", found)
        return True

    return False


def _roleplay(arg):
    """/roleplay on|off, or alone to switch it (tools.roleplay, saved)."""
    from web import settings_web

    if arg not in ("", "on", "off"):
        ui.add_message("system", "/roleplay on, /roleplay off, or /roleplay alone to switch it.")
        return
    want = (arg == "on") if arg else not getattr(config, "TOOLS_ROLEPLAY", False)
    ok, message, _entry = settings_web.change("tools.roleplay", want)
    if not ok:
        ui.add_message("system", f"Couldn't switch roleplay mode: {message}")
    elif want:
        ui.add_message("system", "Roleplay mode on: no tool calls, except changing clothes, its nightstand and adult toys, so small models stay in the scene. "
                                 "Reminders, jobs and games keep their tools. /roleplay off goes back.")
    else:
        ui.add_message("system", "Roleplay mode off: the tools are back.")


def _shown(path, value):
    """A value as /set prints it: keys and passwords never on screen."""
    from ui import settings_pane

    if path in config.KEY_FILES:
        value = config.stored_key(path)
    if settings_pane.describe(path)[0] == "secret":
        return "(set, hidden)" if value else "(not set)"
    return value
