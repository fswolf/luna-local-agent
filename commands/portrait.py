"""Her portrait: /chat, /pose, /monitor, /holo, /outfit, /lights, /portrait and its subcommands.

Part of the commands package; see commands/__init__.py.
"""
import config
from web import livefeed
from web import portrait_window
import ui


_rave = {"on": False}         # what /rave last did, so /rave alone toggles it


def _outfit_set(name):
    """/outfit set [name]: the same bra and panties in another set's pictures
    (outfits.json "sets", outfits.js wearSet). The page reports which it has."""
    from life import clothes

    now = clothes.current()
    names = now["sets"]
    if not name:
        ui.add_message("system", (f"Underwear set: {now['set']}. Sets: {', '.join(names)}  (/outfit set <name>)")
                       if len(names) > 1 else "This model has no other underwear sets (outfits.json \"sets\"), "
                                              "or the portrait isn't open.")
        return
    if names and name not in names:
        ui.add_message("system", f"No set called {name}. Sets: {', '.join(names)}")
        return
    if not clothes._open():
        ui.add_message("system", "The portrait isn't open, so there's nothing to change. Open it first (/portrait).")
        return
    clothes.wear_set(name)
    ui.add_message("system", f"Underwear set: {name}.")


def handle(text):
    """True when text was one of these commands (and it ran)."""
    if text == "/monitor":


        if not config.MONITOR_ENABLED:
            ui.add_message("system", "The live monitor is off - set monitor.enabled "
                           "to true in config.json and restart.")
            return True


        portrait_window.open_app(livefeed.url() + "/", 1200, 900, profile="luna-monitor")   # a window of its own
        ui.add_message("system", f"Live monitor: {livefeed.url()}")
        return True

    if text == "/chat":
        if not config.MONITOR_ENABLED:
            ui.add_message("system", "The chat page is served by the live monitor, which is off - set "
                           "monitor.enabled to true in config.json and restart.")
            return True
        from web import chat_web

        chat_web.open_window()      # a window of its own like the portrait's, else a browser tab
        ui.add_message("system", f"Chat: {chat_web.url()}")
        return True

    if text == "/pose":
        if not config.MONITOR_ENABLED:
            ui.add_message("system", "Pose studio is served by the live monitor, which is off - set "
                           "monitor.enabled to true in config.json and restart.")
            return True
        url = livefeed.url() + "/portrait/?debug=1"
        portrait_window.open_app(url, 1600, 960, profile="luna-studio")   # the studio's own window size
        ui.add_message("system", f"Pose studio: {url}")
        return True

    if text in ("/holo", "/holo on", "/holo off"):

        word = text.split()[1] if " " in text else ("off" if config.PORTRAIT_HOLOGRAM_ENABLED else "on")
        config.save_setting("portrait.hologram.enabled", "true" if word == "on" else "false")
        livefeed.emit("holo", on=word == "on")
        ui.add_message("system", f"Portrait hologram {word} (saved; an open portrait switches now).")
        return True

    if text in ("/blanket", "/blanket on", "/blanket off"):
        # the blanket round the shoulders (portrait/props/blanket.glb, worn: props.js), off the nightstand
        from life import nightstand

        word = text.split()[1] if " " in text else ("off" if nightstand.is_out("blanket") else "on")
        if word == "on":
            nightstand.take("blanket")
        elif not nightstand.put_back("blanket"):
            livefeed.emit("prop", name="blanket", on=False)            # the one it dozed off under (life/dozing.py)
        ui.add_message("system", "Blanket on." if word == "on" else "Blanket off.")
        return True

    if text in ("/rave", "/rave on", "/rave off"):
        # the rave set: a pacifier and a glow stick in each hand (portrait/props, props.js). A binky
        # or glow sticks she took from her nightstand herself stay when the set goes
        from life import nightstand

        word = text.split()[1] if " " in text else ("off" if _rave["on"] else "on")
        _rave["on"] = word == "on"
        livefeed.emit("prop", name="pacifier", on=_rave["on"] or nightstand.is_out("binky"))
        livefeed.emit("prop", name="glowstick_pink", on=_rave["on"] or nightstand.is_out("glowsticks"))
        ui.add_message("system", "Rave set on: pacifier and glow sticks." if _rave["on"] else "Rave set off.")
        return True

    if text == "/outfit" or text.startswith("/outfit "):

        # Her clothes on a human model whose clothes come off (outfits.js on
        # the page does it; it reports back to life/clothes.py)
        from life import clothes, clothes_lang

        words = text.split()[1:]
        if words and words[0] == "set":
            _outfit_set(words[1].lower() if len(words) > 1 else "")
            return True
        if words and words[0] == "wear":
            # a whole outfit (outfits.json "outfits"): /outfit wear nightgown, /outfit wear clothes
            got = clothes.known()       # the saved record too: with the portrait closed, it opens in it
            have = got["outfits"]
            name = words[1].lower() if len(words) > 1 else ""
            named = {clothes_lang.outfit_called(o, (got.get("outfit_pieces") or {}).get(o)): o for o in have}    # "dress" is the everyday one
            name = name if name in have else named.get(name, name)
            if len(have) < 2 or name not in have:
                ui.add_message("system", f"/outfit wear <outfit>: {', '.join(named)}" if len(have) > 1
                               else "This model has only the one outfit (or the portrait hasn't reported yet).")
                return True
            from mind import mood
            if mood.tame() and name in got["not_tame"]:
                ui.add_message("system", f"Not now: the {name} isn't for tame mode, which is on while streaming.")
                return True
            clothes.wear_outfit(name)
            ui.add_message("system", f"Changing into: {next((n for n, o in named.items() if o == name), name)}.")
            return True
        if not words:
            now = clothes.current()
            said = {"dressed": "dressed", "underwear": "in underwear", "bare": "wearing nothing",
                    "none": "on a model whose clothes don't come off",
                    "partly": "dressed, without: " + ", ".join(map(clothes_lang.called, now["off"]))}.get(now["wearing"], "not reported yet (is the portrait open?)")
            sets = (f"\n  Underwear set: {now['set']} (/outfit set <name>: {', '.join(now['sets'])})"
                    if len(now["sets"]) > 1 else "")
            if len(now["outfits"]) > 1:
                names = {o: clothes_lang.outfit_called(o, (now.get("outfit_pieces") or {}).get(o)) for o in now["outfits"]}
                sets += (f"\n  Outfit: {names.get(now['outfit'], now['outfit']) or names[now['outfits'][0]]} "
                         f"(/outfit wear <name>: {', '.join(names.values())})")
            pieces = ", ".join(dict.fromkeys(clothes_lang.called(clothes.kind(p)) for p in now["pieces"]))
            ui.add_message("system", f"Right now: {said}.\n  /outfit dressed | underwear | bare | off <piece> | on <piece>   "
                           + (f"(pieces: {pieces})" if pieces else "(pieces: top, tie, bottoms...)") + sets)
            return True
        piece = " ".join(words[1:]).lower()
        if words[0] == "dressed":
            said = "Getting dressed."
        elif words[0] == "underwear":
            said = "Down to the underwear."
        elif words[0] == "bare":
            said = "Taking everything off."
        elif words[0] in ("off", "on") and piece:
            said = f"Taken off: {piece}." if words[0] == "off" else f"Back on: {piece}."
        else:
            ui.add_message("system", "/outfit dressed | underwear | bare | off <piece> | on <piece>")
            return True

        # taking things off waits while a stream has lewd off; putting them on never does
        from mind import mood
        held = mood.tame()
        if words[0] in ("underwear", "bare", "off") and held:
            ui.add_message("system", f"Not now: tame mode is on while {', '.join(held)} is live, so nothing comes off.")
            return True
        clothes.wear_pieces(**({"wear": words[0]} if words[0] in ("dressed", "underwear", "bare") else {words[0]: clothes_lang.heard(piece, clothes.known())}))
        ui.add_message("system", said)
        return True

    if text in ("/lights", "/lights on", "/lights off"):

        word = text.split()[1] if " " in text else ("off" if config.PORTRAIT_LIGHTS_ENABLED else "on")
        config.save_setting("portrait.lights.enabled", "true" if word == "on" else "false")
        livefeed.lights_changed()
        ui.add_message("system", f"Light strips {word} (saved; an open portrait switches now).")
        return True

    if text == "/portrait models" or text.startswith("/portrait use"):

        found = livefeed.portrait_models()
        want = text[len("/portrait use"):].strip().lower() if text.startswith("/portrait use") else ""

        if not want:
            ui.add_message("system", "\n".join(
                ["Portrait models (in portrait/models):"]
                + [f"  {i}. {m}" + ("  <- in use" if m == config.PORTRAIT_MODEL else "")
                   for i, m in enumerate(found, 1)]
                + ["  /portrait use <number or name> switches"] if found else
                ["No models in portrait/models - drop a Live2D folder, a .vrm or a line face (.face.json) in there."]))
            return True

        pick = (found[int(want) - 1] if want.isdigit() and 0 < int(want) <= len(found)
                else next((m for m in found if want in m.lower()), None))

        if not pick:
            ui.add_message("system", f"No model matching {want!r} - /portrait models lists them.")
            return True

        config.save_setting("portrait.model", pick)
        livefeed.emit("reload")
        ui.add_message("system", f"Portrait model: {pick} (saved; an open portrait reloads now).")
        return True

    if text == "/portrait gestures" or text.startswith("/portrait gestures "):
        from life import gestures

        want = text[len("/portrait gestures"):].strip().lower()
        if want in gestures.MODES:
            config.save_setting("portrait.gestures", want)
            livefeed.gesture_mode_changed()
        elif want:
            ui.add_message("system", f"Gesture modes: {', '.join(gestures.MODES)}.")
            return True
        ui.add_message("system", f"Portrait gestures: {gestures.mode()} "
                       f"(tags: the model picks / meaning: embedding model / keywords / off). "
                       f"Chat gestures {'on' if config.PORTRAIT_CHAT_GESTURES else 'off'}.")
        return True

    if text == "/portrait sounds" or text.startswith("/portrait sounds "):
        want = text[len("/portrait sounds"):].strip().lower()
        try:
            if want in ("on", "off"):
                config.save_setting("portrait.sounds", "true" if want == "on" else "false")
            elif want:
                level = float(want.rstrip("%"))
                level = level / 100 if want.endswith("%") or level > 1 else level
                config.save_setting("portrait.sound_volume", str(max(0.0, min(1.0, level))))
                config.save_setting("portrait.sounds", "true")
        except ValueError:
            ui.add_message("system", "/portrait sounds on, off, or a volume: 0.5 or 50%.")
            return True
        livefeed.sounds_changed()
        ui.add_message("system", f"Gesture sounds: {'on' if config.PORTRAIT_SOUNDS else 'off'}, volume "
                       f"{round(float(config.PORTRAIT_SOUND_VOLUME) * 100)}% (saved; an open portrait follows now).")
        return True

    if text == "/portrait clothes" or text.startswith("/portrait clothes "):
        from life import clothes

        want = text[len("/portrait clothes"):].strip().lower()
        if want in clothes.MODES:
            config.save_setting("portrait.clothes", want)
            livefeed.gesture_mode_changed()
        elif want:
            ui.add_message("system", f"Clothes modes: {', '.join(clothes.MODES)}.")
            return True
        setting = str(getattr(config, "PORTRAIT_CLOTHES", "model") or "model").lower()
        ui.add_message("system", f"Clothes from the conversation: {clothes.mode()}"
                       + (" (following gestures)" if setting == "gestures" else "")
                       + " (model: the change_outfit tool / both: that and keywords / tags: that and [tags] / "
                         "gestures: follow the gestures setting / off: /outfit only).")
        return True

    if text == "/portrait frame" or text.startswith("/portrait frame "):

        want = text[len("/portrait frame"):].strip().lower()
        if want in config.FRAMES or want == "face":
            config.save_setting("portrait.frame", want)
            livefeed.emit("frame", frame=want)
        elif want:
            ui.add_message("system", "Framing: bust (head and shoulders) or full (head to toe).")
            return True
        ui.add_message("system", f"Portrait framing: {config.PORTRAIT_FRAME} "
                       "(bust: head and shoulders / full: head to toe). The tools pane switches it too.")
        return True

    if text.startswith("/portrait meaning "):
        from life import gestures

        pick, scores = gestures.classify(text[len("/portrait meaning "):])
        ui.add_message("system", "No embedding server answering." if scores is None else
                       f"{pick or 'no gesture'}: " + ", ".join(
                           f"{k} {v:.3f}" for k, v in sorted(scores.items(), key=lambda kv: -kv[1]))
                       + f"  (margin over none: {config.PORTRAIT_MEANING_MARGIN})")
        return True

    if text.startswith("/portrait ") and len(text.split()) == 2 and text.split()[1] not in (
            "models", "obs", "gestures", "clothes"):
        from life import gestures as _g

        _GESTURES = tuple(_g.all_names())
        name = text.split()[1].replace("-", "_")
        if name not in _GESTURES and name not in {c["name"] for c in livefeed.portrait_clips()}:
            ui.add_message("system", f"No gesture or clip called {name!r} - built in: "
                           f"{', '.join(_GESTURES)}; clips go in portrait/animations.")
            return True
        livefeed.emit("gesture", name=name)
        ui.add_message("system", f"Portrait: {name} (3D models only).")
        return True

    if text in ("/portrait", "/portrait obs"):
        portrait_window.toggle(obs=text.endswith("obs"))
        return True

    return False
