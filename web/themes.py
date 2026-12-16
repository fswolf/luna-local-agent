"""The web pages' colour themes (ui.theme). Every page's colours are mixes of
these tokens (--t-bg, --t-text, ...; the pages carry the purple ones as their
defaults), so a theme is just these eleven values. web/head.js puts the
chosen one on every page.

bg      the page            deep    darker than the page (light: a shade under it)
text    body text           hi      the brightest text, headings (light: near black)
accent  links, highlights   accent2 strong buttons and bars
pink    the second accent   ok / warn / bad / info   status colours
"""
THEMES = {
    "purple":   {"label": "Purple (Luna)", "bg": "#0e0a16", "deep": "#000000", "text": "#e6dcff", "hi": "#ffffff",
                 "accent": "#c49dff", "accent2": "#7c5cc4", "pink": "#ff8fd0", "ok": "#7fe0a8", "warn": "#ffcf7a",
                 "bad": "#ff8a8a", "info": "#7fcfcf"},
    "midnight": {"label": "Midnight blue", "bg": "#0a0f1c", "deep": "#000000", "text": "#dbe5f7", "hi": "#ffffff",
                 "accent": "#8fb4ff", "accent2": "#4f6fc4", "pink": "#7fd8ff", "ok": "#7fe0b8", "warn": "#ffd27a",
                 "bad": "#ff8a8a", "info": "#7fcfe0"},
    "forest":   {"label": "Forest", "bg": "#0a120d", "deep": "#000000", "text": "#dcecdf", "hi": "#ffffff",
                 "accent": "#8fd6a0", "accent2": "#4f9466", "pink": "#e5c37a", "ok": "#9fe68f", "warn": "#ffd27a",
                 "bad": "#ff8f80", "info": "#7fcfc0"},
    "ember":    {"label": "Ember", "bg": "#150c09", "deep": "#000000", "text": "#f4e2d6", "hi": "#ffffff",
                 "accent": "#ffab70", "accent2": "#c4663a", "pink": "#ff7b8f", "ok": "#9fe0a0", "warn": "#ffd27a",
                 "bad": "#ff7a6a", "info": "#8fcfd0"},
    "mono":     {"label": "Mono", "bg": "#0e0e10", "deep": "#000000", "text": "#e4e4e8", "hi": "#ffffff",
                 "accent": "#b9b9c4", "accent2": "#6c6c78", "pink": "#d8d8e0", "ok": "#9fdcb0", "warn": "#e8cf8a",
                 "bad": "#f09a9a", "info": "#9fcfd8"},
    "light":    {"label": "Light", "bg": "#f7f4fb", "deep": "#d9d1e6", "text": "#2b2238", "hi": "#0d0817",
                 "accent": "#7446d0", "accent2": "#b49be8", "pink": "#c2367f", "ok": "#1d8a52", "warn": "#9a6400",
                 "bad": "#c23838", "info": "#1e7f86"},
}
DEFAULT = "purple"
TOKENS = ("bg", "deep", "text", "hi", "accent", "accent2", "pink", "ok", "warn", "bad", "info")


def current():
    import config

    name = str(getattr(config, "UI_THEME", DEFAULT) or DEFAULT).strip().lower()
    return name if name in THEMES else DEFAULT
