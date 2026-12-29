"""Her own life: /mood, /nightstand, /coffee, /read, /plushie, /freetime, /doze, /music, /situation.

Part of the commands package; see commands/__init__.py.
"""
import threading

from life import coffee
import config
from core import logbook
from mind import mood
from life import dozing
from life import nightstand
from life import plushie
from life import reading
from life import storybook
import ui


def _bar(value, half=10):
    """-1..1 as a bar either side of a centre line: put off [####|     ] aroused."""
    n = round(max(-1.0, min(1.0, value)) * half)
    left = " " * (half - max(0, -n)) + "#" * max(0, -n)
    right = "#" * max(0, n) + " " * (half - max(0, n))
    return f"put off [{left}|{right}] aroused"


def _arousal_fade(extra):
    """How arousal is moving on its own right now."""
    from mind.mood import drift
    if extra["arousal"] < 0:
        return f"(wearing off, half every {drift.put_off_minutes():g} min)"
    if extra["arousal"] > 0:
        if extra["held"]:
            return (f"(not fading while the scene goes on: {extra['held'] / 60:.0f} min without a flirty "
                    "message, or 3 ordinary ones, ends it)")
        return f"(fading, half every {drift.arousal_minutes():g} min)"
    return ""


def _nightstand(said):
    """/nightstand: what's on it and what she has with her. /nightstand mochi: she takes him;
    /nightstand off mochi: he goes back; /nightstand off: all of it does."""
    if not nightstand.shows():
        ui.add_message("system", "This portrait can't hold anything: her nightstand needs a 3D model (portrait.model).")
        return
    off, items = said.split()[:1] == ["off"], nightstand.named(said)
    mine = nightstand.have()
    if off:
        back = [i for i in (items or nightstand.out()) if nightstand.put_back(i)]
        ui.add_message("system", f"Back on her nightstand: {nightstand.short(back)}." if back else "She doesn't have that with her."
                       if items else "It's all on her nightstand already.")
        return
    if items:
        took = [i for i in nightstand.fits(items) if nightstand.take(i)]
        ui.add_message("system", f"She takes {nightstand.short(took)}." if took else "She has that already.")
        return
    now = nightstand.out()
    ui.add_message("system", f"With her: {nightstand.short(now)}.\n"
                   f"On her nightstand: {nightstand.short([i for i in mine if i not in now])}.\n"
                   "She picks for herself, talking to you or in her free time. /nightstand mochi hands her something, "
                   "/nightstand off mochi (or off alone) puts it back.")


def _book_notes():
    """/read notes: what was written about each chapter, and where the bookmark is."""
    had, c = storybook.notes(), storybook.coming()
    if c is None:
        return "The book is missing: life/books/moonlit_library.md."
    lines = [f"{storybook.TITLE}, by {storybook.AUTHOR}. Next: {storybook.name(c)} (/read chapter 1 starts it over)."]
    lines += [f"{storybook.name(storybook.chapter(n))} ({had[n][0][:10]})\n  {had[n][1]}" for n in sorted(had)]
    return "\n\n".join(lines + ([] if had else ["No notes yet: one is written each time a chapter has been read."]))


def _bookmark(said):
    """/read chapter 3 (or three): the bookmark moved there."""
    from core.timewords import WORD_NUMBERS

    word = said[0] if said else ""
    c = storybook.move_to(int(word) if word.isdigit() else int(WORD_NUMBERS.get(word, 0)))
    ui.add_message("system", f"The bookmark is at {storybook.name(c)}." if c
                   else f"Which one? /read chapter 1 to {len(storybook.chapters())}.")


def _mood_check(count):
    """/mood check [n]: the exchange reader's old prompt and new one over
    your last n exchanges (mind/mood/appraise.py check). Two model calls
    each, so on a worker, and one message at the end."""
    import sys

    from mind.mood import appraise

    model = getattr(sys.modules.get("__main__"), "MODEL", None)
    if not model:
        ui.add_message("system", "No model loaded to check with.")
        return
    try:
        n = max(1, min(60, int(count or 20)))
    except ValueError:
        ui.add_message("system", "/mood check takes a number of exchanges, e.g. /mood check 30")
        return
    ui.add_message("system", f"Checking how the mood reader rates your last {n} exchanges, old prompt and new "
                             f"({2 * n} small model calls)...")

    def run():
        lines = []
        try:
            appraise.check(model, n, say=lines.append)
        except Exception as e:
            logbook.exception("mood", "mood check failed")
            lines.append(f"The check failed: {e}")
        ui.add_message("system", "\n".join(lines))
        logbook.info("mood", "mood check:\n%s", "\n".join(lines))

    threading.Thread(target=run, daemon=True, name="mood-check").start()


def _free_time(word):
    """/freetime: what she did with her free time. /freetime now: some now."""
    import sys

    from mind import freetime

    if word in ("now", "go"):
        model = getattr(sys.modules.get("__main__"), "MODEL", None)
        if freetime.busy():
            ui.add_message("system", "She's already having some free time.")
            return
        if not model or not freetime.menu():
            ui.add_message("system", "No model loaded." if not model else
                           "Nothing on her free-time menu right now (self.free_time_choices).")
            return

        def run():
            from mind import reflect

            try:
                entry = freetime.spend(model)
            except reflect.Interrupted:
                return
            except Exception as e:
                logbook.exception("freetime", "/freetime now failed")
                ui.add_message("system", f"Free time failed: {e}")
                return
            ui.add_message("system", _entry_lines(entry) if entry else "She didn't pick anything.")

        ui.add_message("system", "She has some free time...")
        threading.Thread(target=run, daemon=True, name="free-time").start()
        return

    entries = freetime.recent_entries(10)
    if not entries:
        ui.add_message("system", "No free time yet. It comes every "
                       f"{int(freetime._every())} minutes or so while she's idle (not at night); /freetime now for some now."
                       + ("" if freetime.on() else " It's off: /set self.free_time true"))
        return
    ui.add_message("system", "\n\n".join(_entry_lines(e) for e in entries))


def _entry_lines(e):
    head = f"{e['at'][5:16].replace('T', ' ')}  {e['what']}" + (f": {e['title']}" if e.get("title") else "")
    return "\n".join(x for x in (head, f"  why: {e['why']}" if e.get("why") else "",
                                 f"  {e['note']}" if e.get("note") else "") if x)


def handle(text):
    """True when text was one of these commands (and it ran)."""
    if text.startswith("/mood"):
        argument = text[5:].strip().lower()

        if argument == "reset":
            mood.reset()
            ui.add_message("system", f"Mood reset - she's {mood.label()}.")
            return True

        if argument == "check" or argument.startswith("check "):
            _mood_check(argument[5:].strip())
            return True

        if not config.MOOD_ENABLED:
            ui.add_message(
                "system",
                "Moods are off - /set mood.enabled true switches them on.",
            )
            return True

        emotion, energy, warmth, why = mood.state()
        energy_word, warmth_word = mood.bands()
        extra = mood.layers()
        hidden = extra["arousal_band"] and not mood.arousal()[1]
        lines = [
            f"Emotion: {emotion}  (energy {energy:+.2f} {energy_word}, warmth {warmth:+.2f} {warmth_word})"
            + (f" · holding a grudge, {extra['grudge'] / 60:.0f} min left" if extra["grudge"] else ""),
            f"Arousal: {extra['arousal_band'] or 'neither'}  {_bar(extra['arousal'])} {extra['arousal']:+.2f}  "
            + _arousal_fade(extra)
            + (f" · shown as none while {', '.join(mood.tame())} is live" if mood.tame()
               else " · shown as neither while she's cool" if hidden else ""),
        ]

        if why:
            lines.append("Lately: " + "; ".join(why))

        if config.MOOD_AFFECTION:
            rating = mood.last_rating()
            feeling = mood.last_feeling()
            lines.append(
                "Reading the exchange: last message rated "
                + (f"{rating}/3" if rating is not None
                   else "nothing yet this session")
                + (f", she felt {feeling}" if feeling else "")
            )

        from mind.mood import heavy
        if heavy.describe():
            lines.append(heavy.describe())

        if config.MOOD_INTENSITY != 1.0:
            lines.append(f"Intensity {config.MOOD_INTENSITY:g} (0 flat, 1 normal, 2 very visible)")

        if getattr(mood, "_moods", {}).get("error"):
            lines.append("Moods file problem: " + mood._moods["error"])

        lines.append(
            "Drifts back on its own - /mood reset to force it, "
            "/set mood.recovery to change how fast."
        )
        ui.add_message("system", "\n".join(lines))
        return True

    if text == "/offers" or text.startswith("/offers "):
        from life import offers

        word = text[len("/offers"):].strip().lower()
        if word in ("on", "off"):
            config.save_any("offers.enabled", word)
            ui.add_message("system", f"Offers {word}." + (" She'll keep what she notices to herself." if word == "off" else ""))
        elif word == "unmute":
            ui.add_message("system", f"Unmuted {offers.unmute_all()} - she may bring them up again.")
        elif word == "now":
            # Off the UI thread: the scan runs systemctl and reads the
            # journal, up to half a minute with the screen frozen.
            def scan():
                try:
                    offers.scan()
                    ui.add_message("system", offers.status())
                except Exception as e:
                    logbook.exception("offers", "/offers now failed")
                    ui.add_message("system", f"Couldn't check for offers: {e}")

            ui.add_message("system", "Looking around...")
            threading.Thread(target=scan, daemon=True, name="offers-now").start()
        else:
            ui.add_message("system", offers.status())
        return True

    if text == "/nightstand" or text.startswith("/nightstand "):
        _nightstand(text[len("/nightstand"):].strip().lower())
        return True

    if text == "/coffee" or text.startswith("/coffee "):

        word = text[len("/coffee"):].strip().lower()

        if word in ("", "on", "now"):
            ui.add_message("system", "Coffee time. She picks up her mug." if nightstand.take("cup")
                           else "She already has her coffee.")
        elif word in ("off", "done"):
            ui.add_message("system", "She puts her mug down." if nightstand.put_back("cup") else "She isn't holding one.")
        elif word == "sip":
            ui.add_message("system", "A sip." if coffee.sip() else "She has no coffee - /coffee first.")
        return True

    if text == "/read" or text.startswith("/read "):

        word = text[len("/read"):].strip().lower()

        if word in ("", "on", "now"):
            c = storybook.coming()
            ui.add_message("system", ("She picks up her book" + (f", at {storybook.name(c)}." if c else "."))
                           if nightstand.take("book") else "She's already reading.")
        elif word in ("notes", "note", "story"):
            ui.add_message("system", _book_notes())
        elif word.split()[0] in ("chapter", "from"):
            _bookmark(word.split()[1:])
        elif word in ("off", "done", "stop"):
            ui.add_message("system", "She puts her book down." if nightstand.put_back("book") else "She isn't reading.")
        elif word in ("page", "turn"):
            ui.add_message("system", "She turns a page." if reading.page(lookup=False) else "She isn't reading - /read first.")
        elif word in ("look", "up"):
            ui.add_message("system", "She looks up at you." if reading.page(lookup=True) else "She isn't reading - /read first.")
        return True

    if text == "/freetime" or text.startswith("/freetime "):
        _free_time(text[len("/freetime"):].strip().lower())
        return True

    if text == "/doze" or text.startswith("/doze "):
        word = text[len("/doze"):].strip().lower()
        if word in ("", "on", "now"):
            ui.add_message("system", "She pulls her blanket round her and dozes off." if dozing.begin()
                           else "She's already asleep.")
        elif word in ("off", "wake", "up"):
            ui.add_message("system", "She wakes up." if dozing.wake() else "She isn't asleep.")
        return True

    if text == "/plushie" or text.startswith("/plushie "):
        word = text[len("/plushie"):].strip().lower()
        if word in ("", "on", "now"):
            ui.add_message("system", f"She picks up {plushie.NAME} and holds him close." if nightstand.take("mochi")
                           else f"She already has {plushie.NAME}.")
        elif word in ("off", "down", "done"):
            ui.add_message("system", f"She sets {plushie.NAME} down." if nightstand.put_back("mochi") else "She isn't holding him.")
        elif word in ("squeeze", "hug"):
            ui.add_message("system", "A squeeze." if plushie.squeeze() else "She isn't holding him - /plushie first.")
        return True

    if text == "/music" or text.startswith("/music "):
        from life import music, musicplayer

        word = text[len("/music"):].strip().lower()
        verb, _, rest = word.partition(" ")
        # her player (the music tool), by hand: the same calls she makes
        player = {"play": lambda: musicplayer.play(rest), "queue": lambda: musicplayer.add(rest),
                  "pause": musicplayer.pause, "resume": musicplayer.resume, "next": musicplayer.skip,
                  "skip": musicplayer.skip, "back": musicplayer.back, "stop": musicplayer.stop,
                  "volume": lambda: musicplayer.set_volume(rest) if rest else musicplayer.status(),
                  "library": musicplayer.library}.get(verb)
        if player:
            def run():
                ui.add_message("system", player())
            # play and library may read the whole folder the first time
            threading.Thread(target=run, daemon=True, name="music-cmd").start()
        elif not word and (musicplayer.active() or not config.MUSIC_URL):
            ui.add_message("system", musicplayer.status() + ("\n" + music.describe() if music.describe() else "")
                           + ("" if musicplayer.available() else f"\nThe music player: {musicplayer.why_unavailable()}."))
        elif not config.MUSIC_URL:
            ui.add_message("system", "Her music listening is off: set music.url to the listening service "
                                     "(server/music/install.sh), e.g. /set music.url http://192.168.0.186:8795")
        elif word in ("now", "listen"):
            ui.add_message("system", "Listening...")

            def go():
                s = music.listen_now(wait=True)
                if s and not music.describe():          # heard, but the player says nothing's playing now
                    ui.add_message("system", f"She heard: {s['kind']}, {s['bpm']} BPM ({s['style'] or 'no style'})")
                else:
                    ui.add_message("system", music.describe() or f"Couldn't listen: {music._state['why'] or 'nothing heard'}")
            threading.Thread(target=go, daemon=True, name="music-now").start()
        else:
            ui.add_message("system", music.describe() or "Nothing she's listened to is playing. /music now to listen.")
        return True

    if text == "/situation":
        from mind import situation

        found = situation.lines(fresh=True)
        state_word = "on" if situation.enabled() else "off (/set situation.enabled true)"
        ui.add_message("system", "\n".join(
            [f"Situation block: {state_word}. What she'd see this turn:"]
            + ([f"  - {line}" for line in found] or ["  (nothing to report)"])))
        return True

    return False
