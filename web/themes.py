"""The web pages' colour themes (ui.theme). Every page's colours are mixes of
these tokens (--t-bg, --t-text, ...; the pages carry the purple ones as their
defaults), so a theme is just these eleven values. web/head.js puts the
chosen one on every page.

bg      the page            deep    darker than the page (light: white, so status
                                    tints and wells come out pale, not muddy)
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
    "light":    {"label": "Light", "bg": "#f4f0f9", "deep": "#ffffff", "text": "#2b2238", "hi": "#0d0817",
                 "accent": "#7446d0", "accent2": "#b49be8", "pink": "#c2367f", "ok": "#1d8a52", "warn": "#9a6400",
                 "bad": "#c23838", "info": "#1e7f86"},
}
# Colours the purple pages use that no mix of the tokens hits exactly: the
# pages carry each as itself (--t-c-<hex>), so purple stays exactly as it was,
# and every other theme gets the nearest mix of its own tokens instead.
APPROX = {
    "0a0612": "color-mix(in srgb,var(--t-deep) 24%,var(--t-bg))",
    "14081c": "color-mix(in srgb,var(--t-accent2) 3%,var(--t-bg))",
    "15122a": "color-mix(in srgb,var(--t-accent2) 10%,var(--t-bg))",
    "16202a": "color-mix(in srgb,var(--t-info) 10%,var(--t-bg))",
    "1b1829": "color-mix(in srgb,var(--t-accent) 8%,var(--t-bg))",
    "1c1430": "color-mix(in srgb,var(--t-accent2) 14%,var(--t-bg))",
    "201c33": "color-mix(in srgb,var(--t-accent) 12%,var(--t-bg))",
    "2a1f12": "color-mix(in srgb,var(--t-warn) 16%,var(--t-deep))",
    "2a2040": "color-mix(in srgb,var(--t-accent2) 25%,var(--t-bg))",
    "2a2416": "color-mix(in srgb,var(--t-warn) 17%,var(--t-deep))",
    "2b4050": "color-mix(in srgb,var(--t-info) 29%,var(--t-bg))",
    "2c2140": "color-mix(in srgb,var(--t-accent) 17%,var(--t-bg))",
    "2c2640": "color-mix(in srgb,var(--t-accent) 18%,var(--t-bg))",
    "2d2548": "color-mix(in srgb,var(--t-accent2) 29%,var(--t-bg))",
    "2f5555": "color-mix(in srgb,var(--t-info) 40%,var(--t-deep))",
    "2f5a46": "color-mix(in srgb,var(--t-ok) 40%,var(--t-deep))",
    "322a4a": "color-mix(in srgb,var(--t-accent) 21%,var(--t-bg))",
    "3a1f26": "color-mix(in srgb,var(--t-bad) 17%,var(--t-bg))",
    "3a2357": "color-mix(in srgb,var(--t-accent2) 37%,var(--t-bg))",
    "3a2d55": "color-mix(in srgb,var(--t-accent) 26%,var(--t-bg))",
    "3a3060": "color-mix(in srgb,var(--t-accent2) 42%,var(--t-bg))",
    "3e2f60": "color-mix(in srgb,var(--t-accent2) 43%,var(--t-bg))",
    "3f6b6b": "color-mix(in srgb,var(--t-info) 51%,var(--t-deep))",
    "3f7a5a": "color-mix(in srgb,var(--t-ok) 53%,var(--t-deep))",
    "4a3a78": "color-mix(in srgb,var(--t-accent2) 56%,var(--t-bg))",
    "4a3f63": "color-mix(in srgb,var(--t-accent) 34%,var(--t-bg))",
    "5a2a35": "color-mix(in srgb,var(--t-bad) 30%,var(--t-bg))",
    "5a2a40": "color-mix(in srgb,var(--t-bad) 31%,var(--t-bg))",
    "5a4422": "color-mix(in srgb,var(--t-warn) 34%,var(--t-deep))",
    "5a4785": "color-mix(in srgb,var(--t-accent2) 67%,var(--t-bg))",
    "5a4a1a": "color-mix(in srgb,var(--t-warn) 34%,var(--t-deep))",
    "5a4a22": "color-mix(in srgb,var(--t-warn) 35%,var(--t-deep))",
    "5d5180": "color-mix(in srgb,var(--t-accent) 45%,var(--t-bg))",
    "5d5378": "color-mix(in srgb,var(--t-accent) 44%,var(--t-bg))",
    "6a2a35": "color-mix(in srgb,var(--t-bad) 39%,var(--t-deep))",
    "6a5a2a": "color-mix(in srgb,var(--t-warn) 41%,var(--t-deep))",
    "6b6290": "color-mix(in srgb,var(--t-accent) 53%,var(--t-bg))",
    "7be0a8": "color-mix(in srgb,var(--t-ok) 99%,var(--t-bg))",
    "7d71a0": "color-mix(in srgb,var(--t-accent) 62%,var(--t-bg))",
    "7f8fb8": "color-mix(in srgb,var(--t-text) 62%,var(--t-bg))",
    "8880a8": "color-mix(in srgb,var(--t-text) 59%,var(--t-bg))",
    "8a6a3a": "color-mix(in srgb,var(--t-warn) 52%,var(--t-deep))",
    "8a7a3a": "color-mix(in srgb,var(--t-warn) 55%,var(--t-deep))",
    "8a80a5": "color-mix(in srgb,var(--t-text) 59%,var(--t-bg))",
    "8fc7ff": "color-mix(in srgb,var(--t-info) 71%,var(--t-text))",
    "9a8dbb": "color-mix(in srgb,var(--t-text) 66%,var(--t-bg))",
    "9f93c4": "color-mix(in srgb,var(--t-text) 69%,var(--t-bg))",
    "a49bc0": "color-mix(in srgb,var(--t-text) 71%,var(--t-bg))",
    "a8d8b8": "color-mix(in srgb,var(--t-ok) 69%,var(--t-text))",
    "b3a8d1": "color-mix(in srgb,var(--t-text) 77%,var(--t-bg))",
    "b48aff": "color-mix(in srgb,var(--t-accent) 95%,var(--t-bg))",
    "b9aee0": "color-mix(in srgb,var(--t-accent2) 51%,var(--t-hi))",
    "d8d2e8": "color-mix(in srgb,var(--t-text) 93%,var(--t-bg))",
    "d9b8ff": "color-mix(in srgb,var(--t-accent) 70%,var(--t-hi))",
    "d9d4ec": "color-mix(in srgb,var(--t-accent2) 28%,var(--t-hi))",
    "e06c8a": "color-mix(in srgb,var(--t-bad) 87%,var(--t-bg))",
    "e0b06c": "color-mix(in srgb,var(--t-warn) 86%,var(--t-bg))",
    "e0c070": "color-mix(in srgb,var(--t-warn) 89%,var(--t-bg))",
    "e57ab8": "color-mix(in srgb,var(--t-pink) 88%,var(--t-bg))",
    "e8b8c8": "color-mix(in srgb,var(--t-bad) 45%,var(--t-text))",
    "e8c35a": "color-mix(in srgb,var(--t-warn) 90%,var(--t-bg))",
    "e8dca8": "color-mix(in srgb,var(--t-warn) 63%,var(--t-text))",
    "e9d9a6": "color-mix(in srgb,var(--t-warn) 65%,var(--t-text))",
    "ece6fa": "color-mix(in srgb,var(--t-accent2) 15%,var(--t-hi))",
    "f0d9a8": "color-mix(in srgb,var(--t-warn) 64%,var(--t-text))",
    "ff5fb0": "color-mix(in srgb,var(--t-pink) 89%,var(--t-bg))",
    "ff87d7": "var(--t-pink)",
    "ff8fa3": "color-mix(in srgb,var(--t-bad) 84%,var(--t-text))",
    "ffc2cd": "color-mix(in srgb,var(--t-bad) 47%,var(--t-hi))",
    "ffcf6b": "color-mix(in srgb,var(--t-warn) 99%,var(--t-bg))",
    "ffe9a0": "color-mix(in srgb,var(--t-warn) 68%,var(--t-hi))",
}
DEFAULT = "purple"
TOKENS = ("bg", "deep", "text", "hi", "accent", "accent2", "pink", "ok", "warn", "bad", "info")


def current():
    import config

    name = str(getattr(config, "UI_THEME", DEFAULT) or DEFAULT).strip().lower()
    return name if name in THEMES else DEFAULT
