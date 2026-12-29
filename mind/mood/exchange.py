"""What a turn did to her: the side question's answer turned into warmth and
energy, arousal (its own track, -1 put off .. +1 aroused) and the grudge, a
quick feeling on her face, a compliment's emote - and spanks.

Part of mind/mood (see mind/mood/__init__.py).
"""
import threading
import time
import config
from core import logbook
from core import safe
from mind.mood.core import S, _extra, _grudging, _intensity, _lock, _settle
from mind.mood.files import moods
from mind.mood import appraise, drift, show, walkaway


# ---------------------------------------------------------------------------
# Being nice to her: the one model call that reads each exchange, and why,
# is in mind/appraise.py. What it does to her dials is below.
# ---------------------------------------------------------------------------

# Arousal, its own track beside the grid (-1 very put off .. +1 very
# aroused). Flirting builds it, faster the warmer she is, with no gate: it
# can start from a first suggestive line. It holds while the scene stays
# intimate (INTIMATE_HOLD after each flirty message, until SCENE_MOVED
# ordinary ones in a row) and time winds it down after that
# (mood.arousal_minutes, drift._decay). Something off-putting, or real
# hostility, drops it below zero at once from wherever it was: put off, which
# wears off fast (mood.put_off_minutes) and is eased by ordinary and kind
# messages. Coming back only reaches zero; aroused has to be built again.
# 2026-12-15: 0.15 / 0.28, a 10-minute hold and a 45-minute half-life had it
# worked up in a few lines and still aroused an hour after the scene ended.
AROUSAL_FLIRT = {1: 0.10, 2: 0.18}  # per flirtatious message (field 5), before the warmth rate and mood.arousal_build
AROUSAL_AFFECTION = 0.04            # a clearly affectionate message adds a little
OFF_PUTTING = 0.45                  # field 5 "-1": below zero by this much (put off)
HOSTILE_PUT_OFF = 0.50              # a hostile message: below zero by this much
PUT_OFF_EASE = 0.08                 # an ordinary message while put off, back toward zero
PUT_OFF_KIND = 0.20                 # a kind one or an apology
INTIMATE_HOLD = 5 * 60              # seconds after a flirty message that arousal doesn't fade
SCENE_MOVED = 3                     # ordinary messages in a row that end the scene
RECENT_FLIRT = 30 * 60              # seconds after a flirty message the "not aroused" line still shows
HOSTILE_HIT = 0.27                  # warmth, on top of the exchange's own -0.08
# A finish (field 5 "done", 2026-12-18): before it only time and three ordinary
# messages wound arousal down, so she stayed worked up after it was over.
# Most of it goes at once, the scene ends, and she's a little spent: an
# afterglow that lands warm and sleepy on the grid.
RELEASE = 0.25                      # arousal kept after a finish
RELEASE_ENERGY = -0.15              # and a little tired


def _build():
    """mood.arousal_build: how fast flirting builds arousal, 1 as tuned."""
    try:
        return max(0.1, min(3.0, float(getattr(config, "MOOD_AROUSAL_BUILD", 1.0))))
    except (TypeError, ValueError):
        return 1.0


def _rate():
    """How fast flirting builds arousal: warmer, faster. 1.25 at full warmth,
    about 1 at her resting warmth, a quarter at the very bottom: cool still
    counts. Caller holds _lock."""
    return max(0.25, min(1.25, 0.75 + 0.5 * S.warmth))


def _apply_exchange(said, answer, model):
    """On its own thread, once per turn: anything that goes wrong here goes
    to the log. Uncaught, it printed a traceback over the screen every turn."""
    try:
        _apply(said, answer, model)
    except Exception:
        logbook.exception("mood", "reading the exchange failed")


def _apply(said, answer, model):

    rating, energy, warmth, feeling, flirt = appraise._appraise(said, answer, model)

    with _lock:
        # Repeats fade: the fifth kind word in a row shouldn't land like
        # the first, which is both truer and stops the dial being a
        # button. Everything decays as turns pass, so affection spread
        # through a conversation keeps its value.
        #
        # The taper used to be 1/(1+n), which halved the second kind
        # word and quartered the fourth - so a conversation where you
        # were consistently warm registered less than a single stray
        # "thanks". It tapers now, it doesn't collapse.
        scaled = appraise._RATING.get(rating, 0.0) / (1.0 + S.affection_recent * 0.4)

        if rating >= 1:
            S.affection_recent += 1.0

        S.last_rating = rating
        S.last_feeling = feeling

    with _lock:
        cold = S.warmth < drift._warmth_baseline()

    if scaled:
        # Below her resting warmth (hurt, sulking) a kind word counts for
        # less: winning her back takes a while (mood.forgive).
        warm = scaled * (drift._forgive() if cold else 1.0)
        drift._nudge(energy=scaled * 0.45, warmth=warm, why=f"you were warm ({rating})")

    # The exchange itself: small. A cold one is scaled by mood.hurt (it
    # lands harder than a warm one does), a warm one while she's below her
    # resting warmth by mood.forgive (it takes a while to win her back).
    if energy or warmth:
        drift._nudge(energy=0.06 * energy,
                     warmth=(0.05 * warmth * (drift._forgive() if cold else 1.0)) if warmth > 0
                     else 0.08 * warmth * drift._hurt(),
               why=("a lively exchange" if energy > 0 else "a tiring exchange" if energy < 0
                              else "a warm exchange" if warmth > 0 else "that stung a bit"))

    if feeling:
        _feel(feeling)

    _layers(rating, warmth, flirt)
    _compliment(rating, feeling)
    walkaway._count_hostility(rating, warmth)


def _layers(rating, warmth, flirt):
    """Arousal and the grudge, from one appraised exchange. flirt is field 5:
    -1 off-putting, 0, 1 suggestive, 2 sexual, 3 a finish ("done")."""
    now = time.monotonic()

    if warmth < 0:
        # Hostile: put off at once, a real dent in warmth, and if that
        # leaves her cool, a grudge (another insult restarts it).
        with _lock:
            S.arousal = max(-1.0, min(S.arousal, 0.0) - HOSTILE_PUT_OFF)
            S.intimate_until, S.scene_quiet = 0.0, 0
        drift._nudge(warmth=-HOSTILE_HIT * drift._hurt(), why="that was hostile")

        with _lock:
            cool = S.warmth < moods()["warmth"]["edges"][0]
            if cool or _grudging():
                # moods.json is hand-edited: "20m" or 1e999 here must not
                # become an endless grudge or a crash
                minutes = safe.number(_extra("grudge").get("minutes"), 20, lo=0, hi=24 * 60)
                started = not _grudging()
                S.grudge_until = time.time() + minutes * 60
                _settle()
            else:
                started = None
        if started is not None:
            logbook.info("mood", "grudge %s (%.0f min)", "started" if started else "restarted", minutes)
            drift._nudge(why="holding a grudge")
        return

    with _lock:
        before = S.arousal

        if flirt == 3:
            # A finish: most of it goes, the scene's over
            if S.arousal > 0:
                S.arousal *= RELEASE
            S.intimate_until, S.scene_quiet = 0.0, 0
            S.flirted_at = now
            why = "afterglow" if before > 0 else ""
        elif flirt < 0:
            # Off-putting: from wherever it was, below zero
            S.arousal = max(-1.0, min(S.arousal, 0.0) - OFF_PUTTING)
            S.intimate_until, S.scene_quiet = 0.0, 0
            why = "that was off-putting"
        elif S.arousal < 0:
            # Put off: ordinary messages ease it, kind ones more; only back to zero
            S.arousal = min(0.0, S.arousal + (PUT_OFF_KIND if rating >= 2 or warmth > 0 else PUT_OFF_EASE))
            why = ""
        else:
            # Affection adds a little, but only to a scene already going:
            # compliments alone don't make her aroused
            scene = flirt > 0 or S.intimate_until > now
            gain = AROUSAL_FLIRT.get(flirt, 0.0) + (AROUSAL_AFFECTION if rating >= 2 and scene else 0.0)
            if gain and not _grudging():
                S.arousal = min(1.0, S.arousal + gain * _rate() * _build())
            why = "that was a turn-on" if S.arousal > before else ""

        # The scene: held while it's intimate, over after a few ordinary messages
        if flirt in (1, 2):
            S.intimate_until, S.scene_quiet = now + INTIMATE_HOLD, 0
            S.flirted_at = now
        elif flirt == 0 and S.intimate_until:
            S.scene_quiet += 1
            if S.scene_quiet >= SCENE_MOVED:
                S.intimate_until = min(S.intimate_until, now)
        _settle()

        made_up = bool(_grudging() and (rating >= 2 or warmth > 0))
        moved = S.arousal != before
        if why:
            S.recent.append((why, time.time()))
            del S.recent[:-6]

    if flirt == 3 and before > 0:
        drift._nudge(energy=RELEASE_ENERGY)          # spent: only when there was something to spend
    if made_up:
        # Making up: an apology or clear warmth ends it here and now.
        _make_up("you made up")
    elif moved:
        show._announce()


def _make_up(why):
    """An apology landed: the grudge is over and she softens a little."""

    with _lock:
        if not S.grudge_until:
            return
        S.grudge_until = 0.0

    logbook.info("mood", "grudge over: %s", why)
    drift._nudge(warmth=0.10, why=why)


def _compliment(rating, feeling):
    """A clear compliment (moods.json "compliment": its rating and up)
    shows its emote, unless the feeling it raised already shows one."""
    spec = moods().get("compliment") or {}
    name = show._emote(spec.get("emote"))

    if not name or rating < safe.number(spec.get("rating"), 2):
        return

    if feeling and ((moods().get("feelings") or {}).get(feeling) or {}).get("emote"):
        return

    try:
        from web import livefeed

        livefeed.emit("emote", name=name)
    except Exception:
        pass


def _feel(feeling):
    """A quick feeling: on her face for a few seconds, a gesture if it has
    one, and a small push on the slow dials."""
    spec = (moods().get("feelings") or {}).get(feeling) or {}
    nudge = list(spec.get("nudge") or [0, 0]) + [0, 0]

    if nudge[0] or nudge[1]:
        drift._nudge(safe.number(nudge[0], 0), safe.number(nudge[1], 0))

    if not config.MOOD_ENABLED:
        return

    k = min(1.0, _intensity())

    if k <= 0:
        return

    try:
        from web import livefeed

        face = {f: round(safe.number(v, 0) * k, 3) for f, v in (spec.get("face") or {}).items()} \
            if getattr(config, "MOOD_FACE", True) else {}
        gesture = spec.get("gesture") if getattr(config, "MOOD_GESTURES", True) else None
        livefeed.emit("feeling", name=feeling, face=face, gesture=gesture or "",
                      emote=show._emote(spec.get("emote")), seconds=safe.number(spec.get("seconds"), 6, 0, 3600))
    except Exception:
        pass


def note_exchange(said, answer, model=None):
    """Notice what that exchange did to her. Fire and forget.

    On a worker because it is a model call and a mood must never be
    something a turn waits for.
    """

    with _lock:
        S.affection_recent *= 0.6

    if not (config.MOOD_ENABLED and config.MOOD_AFFECTION and model):
        return

    if not str(said or "").strip():
        return

    threading.Thread(target=_apply_exchange, args=(said, answer, model),
                     daemon=True).start()


def note_affection(text, model=None):
    """Older name: just your message, no answer to read."""
    note_exchange(text, "", model)


def last_feeling():
    with _lock:
        return S.last_feeling


# Spanks (the portrait, from warm up): playful, then cooling. The first
# SPANK_FREE in a burst are teasing and move nothing (touches.py keeps them
# out of the flirt reading too); every one after that takes arousal (never
# below zero) and a little warmth off, so keeping at it takes her out of the mood and, below
# warm, the spanking stops. A burst ends after SPANK_RESET quiet seconds.
# It used to be a notch down every 60 at a forgotten-one-per-10s rate, which
# no clicking reaches, while each spank read as flirting and added to her arousal.
SPANK_FREE = 3
SPANK_RESET = 30.0
SPANK_AROUSAL = -0.15
SPANK_WARMTH = -0.05


def note_spank():
    """One spank on the portrait. True once it's past the playful ones and
    cooling her off."""

    if not config.MOOD_ENABLED:
        return False

    now = time.time()

    with _lock:
        if not S.spanks["at"] or now - S.spanks["at"] > SPANK_RESET:
            S.spanks["n"] = 0.0
        S.spanks.update(n=S.spanks["n"] + 1.0, at=now)
        n = int(S.spanks["n"])
        cooling = n > SPANK_FREE
        if cooling and S.arousal > 0:
            S.arousal = max(0.0, S.arousal + SPANK_AROUSAL * min(1.0, _intensity()))

    if cooling:
        logbook.info("mood", "spank %d in a row: cooling off", n)
        drift._nudge(warmth=SPANK_WARMTH, why="too many spanks")

    return cooling


def spanking():
    """Spanks in the burst going on now (0 once it's over)."""
    with _lock:
        return int(S.spanks["n"]) if S.spanks["at"] and time.time() - S.spanks["at"] <= SPANK_RESET else 0
