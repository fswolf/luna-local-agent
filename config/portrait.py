"""Her portrait (models, hologram, gestures), MCP servers, the live monitor.

Part of the config package (it was one config.py); see config/__init__.py.
"""
import os

from .base import BASE_DIR, flag, setting

# The portrait window (portrait/, served by the live monitor at
# /portrait/): a VRM model that blinks, looks around, twitches its ears
# and moves its mouth with her voice. /portrait opens it.
#   "portrait": { "model": "models/luna/robot_default.vrm", "ear_bones": [],
#                 "browser": "", "size": "420x560" }
_portrait_cfg = setting("portrait", {})
# Luna's own model (portrait/models/luna/, ships with the repo) is the
# default, and the fallback when portrait.model points at something that
# isn't there. Sigewinne (Live2D) if the robot model is missing.
_LUNA_ROBOT = "models/luna/robot_default.vrm"
_SIGEWINNE = "models/sigewinne/sigewinne.model3.json"
_DEFAULT_PORTRAIT = (_LUNA_ROBOT if os.path.isfile(os.path.join(BASE_DIR, "portrait", _LUNA_ROBOT))
                     else _SIGEWINNE)
PORTRAIT_MODEL = str(_portrait_cfg.get("model") or _DEFAULT_PORTRAIT)
PORTRAIT_EAR_BONES = list(_portrait_cfg.get("ear_bones", []) or [])
PORTRAIT_BROWSER = str(_portrait_cfg.get("browser", ""))
PORTRAIT_SIZE = str(_portrait_cfg.get("size", "420x560"))
# How much of her the camera fits: "bust" (head and shoulders, the
# default) or "full" (all of her), switched from the settings pane; an open
# portrait reframes at once. "face" (a close crop) is still accepted
# here and as ?frame=face. A page with ?frame= on its URL keeps that
# framing whatever this says, so an OBS source can keep its own.
FRAMES = ("bust", "full")
# Touching her portrait (portrait/touch.json): she reacts there at once,
# and with touch_talk on she also answers out loud in one short line
# (life/touches.py), at most once every touch_talk_cooldown seconds.
# bust spring bones (VRoid's J_Sec_*_Bust): 0 = the model's own (VRoid's are
# stiff), 1 = very loose (portrait/viewer/portrait.js setJiggle)
try:
    PORTRAIT_JIGGLE = max(0.0, min(1.0, float(_portrait_cfg.get("jiggle", 0.3))))
except (TypeError, ValueError):
    PORTRAIT_JIGGLE = 0.3
PORTRAIT_TOUCH_TALK = flag(_portrait_cfg.get("touch_talk", True))
PORTRAIT_TOUCH_TALK_COOLDOWN = float(_portrait_cfg.get("touch_talk_cooldown", 12))
PORTRAIT_FRAME = str(_portrait_cfg.get("frame", "bust")).lower()
# What's behind her: "" her usual dark gradient, "none" see-through, a colour
# ("#1a1025"), a picture's file name in portrait/backgrounds/, or "seasonal" (a
# picture from portrait/backgrounds/seasonal/ by the date and time of day - the
# one thing that changes on its own). OBS (?bg=transparent) and the fans ignore it.
PORTRAIT_BACKGROUND = str(_portrait_cfg.get("background", "") or "").strip()
# Where a 3D (VRM) avatar stands: "2d" in front of the background above, or "3d"
# in the furnished room in portrait/room/ (room.glb), where the background isn't
# used. Live2D and line faces are always 2d.
PORTRAIT_SCENE = str(_portrait_cfg.get("scene", "2d") or "2d").strip().lower()
if PORTRAIT_SCENE not in ("2d", "3d"):
    PORTRAIT_SCENE = "2d"
# Her lights take on the colours of a background picture or colour
# (portrait/viewer/ambient.js): 0 her own white and pink light, 1 the room's.
try:
    PORTRAIT_MATCH_LIGHT = max(0.0, min(1.0, float(_portrait_cfg.get("match_light", 0.6))))
except (TypeError, ValueError):
    PORTRAIT_MATCH_LIGHT = 0.6
# Her shadow on the floor in the 3D room (portrait/viewer/room.js), and how dark it is.
PORTRAIT_ROOM_SHADOW = bool(_portrait_cfg.get("room_shadow", True))
try:
    PORTRAIT_ROOM_SHADOW_DARKNESS = max(0.0, min(1.0, float(_portrait_cfg.get("room_shadow_darkness", 0.35))))
except (TypeError, ValueError):
    PORTRAIT_ROOM_SHADOW_DARKNESS = 0.35
if PORTRAIT_FRAME not in FRAMES + ("face",):
    PORTRAIT_FRAME = "bust"
# Live2D only: which expression is which (portrait/add_live2d.py fills it
# in), and which parameters are the ears if their names don't say so.
# The hologram look (portrait/viewer/hologram.js): off unless "enabled": true, or
# ?holo=1 on the portrait URL. tint, mix (0 = her own colours, 1 = all
# tint), intensity, glitch (how often it tears), base (the projector glow).
#   "hologram": { "enabled": true, "tint": "#c37bff", "mix": 0.8 }
PORTRAIT_HOLOGRAM = dict(_portrait_cfg.get("hologram", {}) or {})
PORTRAIT_HOLOGRAM_ENABLED = flag(PORTRAIT_HOLOGRAM.get("enabled", False))
# Light strips (portrait/viewer/lights.js): the LED paint on a robot model
# glows and reacts. Needs a lights/ folder beside the model (portrait/lights.py
# makes it). Off unless "enabled": true. color: "" follows her mood, "own"
# is the paint's colour, or a #hex. private: light the chest and groin
# (never on a tame stream either way). style: neon or plain.
#   "lights": { "enabled": true, "color": "", "brightness": 1.0 }
PORTRAIT_LIGHTS = dict(_portrait_cfg.get("lights", {}) or {})
PORTRAIT_LIGHTS_ENABLED = flag(PORTRAIT_LIGHTS.get("enabled", False))
PORTRAIT_LIGHTS_COLOR = str(PORTRAIT_LIGHTS.get("color", "") or "").strip()
PORTRAIT_LIGHTS_BRIGHTNESS = max(0.0, min(2.0, float(PORTRAIT_LIGHTS.get("brightness", 1.0))))
PORTRAIT_LIGHTS_VOICE = flag(PORTRAIT_LIGHTS.get("voice", True))
PORTRAIT_LIGHTS_PRIVATE = flag(PORTRAIT_LIGHTS.get("private", True))
PORTRAIT_LIGHTS_STYLE = "plain" if str(PORTRAIT_LIGHTS.get("style", "neon")).lower() == "plain" else "neon"
# Gestures on a 3D model (life/gestures.py, portrait/viewer/gestures.js). How her
# replies set them off: "keywords" (the default: actions she writes
# anyway, *hugs* or (waves hello), nothing added to her prompt), "tags"
# (her prompt offers a few [tags] to write), "meaning" (the embedding
# model), "off". Keywords is the default because anything in her prompt
# about her body changes how a small model talks. chat_gestures: viewers' !hug, hi, lol. meaning_margin: how far
# a gesture must beat an ordinary reply in meaning mode.
PORTRAIT_GESTURES = str(_portrait_cfg.get("gestures", "keywords"))
PORTRAIT_CHAT_GESTURES = flag(_portrait_cfg.get("chat_gestures", True))
PORTRAIT_MEANING_MARGIN = float(_portrait_cfg.get("meaning_margin", 0.04))
# How the conversation changes her clothes on a model whose clothes come
# off (life/clothes.py): "model" (the default: her own choice, with her
# change_outfit tool), "both" (that, and plain words: yours and her written
# actions), "tags" (the tool and [tags] she writes), "gestures" (follows the
# setting above: tags -> tags, off -> off, else model), "off".
PORTRAIT_CLOTHES = str(_portrait_cfg.get("clothes", "model"))
if PORTRAIT_CLOTHES.lower() == "keywords":      # what "model" was called; the settings pages show it by its name now
    PORTRAIT_CLOTHES = _portrait_cfg["clothes"] = "model"
# tags mode: how many gesture names she's offered at once (fitting her mood)
PORTRAIT_GESTURES_OFFERED = int(_portrait_cfg.get("gestures_offered", 8))
# Little sounds with her gestures (portrait/sounds/, yours - not in git): a
# gesture file names one, sound: 'touch-self'. No file there, no sound.
# sound_volume 0-1.
PORTRAIT_SOUNDS = flag(_portrait_cfg.get("sounds", True))
# Her morning coffee (life/coffee.py): once a day, between from and to (hours,
# 24h clock), the first time you're around she picks up her mug, takes a
# sip every few minutes, and puts it down after `minutes`. Each sip wakes
# her up a little (energy, 0 for none).
#   "coffee": { "enabled": true, "from": 5, "to": 11, "minutes": 40, "sip_minutes": 4, "wake": 0.03 }
_coffee_cfg = dict(_portrait_cfg.get("coffee", {}) or {})
PORTRAIT_COFFEE = flag(_coffee_cfg.get("enabled", True))
PORTRAIT_COFFEE_FROM = int(_coffee_cfg.get("from", 5))
PORTRAIT_COFFEE_TO = int(_coffee_cfg.get("to", 11))
PORTRAIT_COFFEE_MINUTES = float(_coffee_cfg.get("minutes", 40))
PORTRAIT_COFFEE_SIP_MINUTES = float(_coffee_cfg.get("sip_minutes", 4))
PORTRAIT_COFFEE_WAKE = float(_coffee_cfg.get("wake", 0.03))
# She reads a book (life/reading.py) when nobody has talked to her for `after`
# minutes, turning a page now and then, and puts it down when you're back
# (or after `minutes`).
#   "reading": { "enabled": true, "after": 10, "minutes": 60 }
_reading_cfg = dict(_portrait_cfg.get("reading", {}) or {})
PORTRAIT_READING = flag(_reading_cfg.get("enabled", True))
PORTRAIT_READING_AFTER = max(1.0, float(_reading_cfg.get("after", 10)))
PORTRAIT_READING_MINUTES = max(1.0, float(_reading_cfg.get("minutes", 60)))
# Late at night (from `from` to `to` o'clock), when nobody has talked to her
# for `after` minutes, she pulls her blanket round her and dozes off
# (life/dozing.py) until you're back, or for `minutes` at most.
#   "dozing": { "enabled": true, "from": 22, "to": 6, "after": 20, "minutes": 90 }
_dozing_cfg = dict(_portrait_cfg.get("dozing", {}) or {})
PORTRAIT_DOZING = flag(_dozing_cfg.get("enabled", True))
PORTRAIT_DOZING_FROM = int(_dozing_cfg.get("from", 22))
PORTRAIT_DOZING_TO = int(_dozing_cfg.get("to", 6))
PORTRAIT_DOZING_AFTER = max(1.0, float(_dozing_cfg.get("after", 20)))
PORTRAIT_DOZING_MINUTES = max(1.0, float(_dozing_cfg.get("minutes", 90)))
# Sticky notes (life/stickynotes.py): she writes a reminder down when she sets
# it and holds the note up when it comes due.
PORTRAIT_STICKY_NOTES = flag(_portrait_cfg.get("sticky_notes", True))
# Her plushie (life/plushie.py): when her mood has been one of `moods` for
# `after` seconds she hugs Mochi, her moon-cat plush, and sets him down once
# she feels better (or after `minutes`).
#   "plushie": { "enabled": true, "moods": ["sad", "hurt", "sulky"], "after": 60, "minutes": 30 }
_plushie_cfg = dict(_portrait_cfg.get("plushie", {}) or {})
PORTRAIT_PLUSHIE = flag(_plushie_cfg.get("enabled", True))
PORTRAIT_PLUSHIE_MOODS = [str(m) for m in (_plushie_cfg.get("moods") or ["sad", "hurt", "sulky"])]
PORTRAIT_PLUSHIE_AFTER = max(0.0, float(_plushie_cfg.get("after", 60)))
PORTRAIT_PLUSHIE_MINUTES = max(1.0, float(_plushie_cfg.get("minutes", 30)))
PORTRAIT_SOUND_VOLUME = max(0.0, min(1.0, float(_portrait_cfg.get("sound_volume", 0.8))))
# Hologram fans (web/holofan.py, docs/fans.md). An HDMI fan just shows
# /portrait/?fan=1. A WiFi fan run by the Holoscope app (P56, PD42...) gets
# her live with cast on: Luna listens on TCP 6666 and announces herself on
# UDP 8988. framing "full" or "bust"; scale/x/y move her in the circle;
# rotation (degrees) and mirror for how the fan hangs; fps 8-25; ip: the
# fan's address once it's on your router (it finds Luna either way); gain:
# the brightness lift for dark pictures (per model, 1 = off).
#   "fan": { "cast": true, "framing": "full", "fps": 15 }
PORTRAIT_FAN = dict(_portrait_cfg.get("fan", {}) or {})
PORTRAIT_FAN_CAST = flag(PORTRAIT_FAN.get("cast", False))
PORTRAIT_LIVE2D = dict(_portrait_cfg.get("live2d", {}) or {})
if not PORTRAIT_LIVE2D and PORTRAIT_MODEL == _SIGEWINNE:
    # Its three expressions, so moods show on her face out of the box.
    PORTRAIT_LIVE2D = {"expressions": {"sad": "tears", "flustered": "x_eyes", "confused": "spiral_eyes"}}

# MCP servers whose tools she can use (core/mcpclient.py). Read at startup.
#   "mcp": { "enabled": true, "servers": { "obs": {"command": "...", "args": [...]} } }
_mcp_cfg = setting("mcp", {})
MCP_ENABLED = flag(_mcp_cfg.get("enabled", True))
MCP_SERVERS = dict(_mcp_cfg.get("servers", {}) or {})

# The live monitor (web/livefeed.py): a page served by the assistant on
# 127.0.0.1, showing each turn as it happens. Read at startup.
#   "monitor": { "enabled": true, "port": 8792 }
_monitor_cfg = setting("monitor", {})
MONITOR_ENABLED = flag(_monitor_cfg.get("enabled", True))
MONITOR_PORT = int(_monitor_cfg.get("port", 8792))
MONITOR_TRAY = flag(_monitor_cfg.get("tray", True))       # web UI: her icon in the system tray (app/tray.py)

