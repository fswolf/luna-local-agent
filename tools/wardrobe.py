"""What she has on, changed when you ask (life/clothes.py). Before this the
only ways were her own free time and /outfit set: asked to put on the blue
set, she said yes and nothing happened, since there was nothing to call.
Taking clothes off still goes the way it always has (portrait.clothes:
gestures, tags or keywords).

Whole outfits (outfits.json "outfits": a nightgown) go the same way as the
sets: by name, and back into her everyday clothes with "dressed". The page
reports which there are; the first is the everyday one."""
from . import tool


def _now():
    from life import clothes

    got = clothes.known()
    return got.get("set") or "", list(got.get("sets") or []), got


def _outfits(got):
    """The whole outfits the model has, the everyday one first ([] for one)."""
    names = list(got.get("outfits") or [])
    return names if len(names) > 1 else []


def _has_clothes():
    """A portrait model whose outfit can change: underwear sets to pick from,
    outfits to change into, or separate pieces that come off and go back on."""
    try:
        on, sets, got = _now()
        return len(sets) > 1 or bool(got.get("pieces")) or bool(_outfits(got))
    except Exception:
        return False


def _tame():
    from life import clothes

    return clothes._tame()


def _and(items):
    items = list(items)
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + " and " + items[-1]


def _spaced(text):
    """ words with single spaces, padded: "night-sky" and "Night sky" meet """
    return " " + " ".join(str(text).lower().replace("-", " ").replace("_", " ").split()) + " "


def _pick(want, sets):
    """The set named in what was asked: "the blue set", "Blue", "night sky
    one". Whole words only, and the longest name wins, so "light blue"
    isn't taken for "blue"."""
    if want in sets:
        return want
    spoken = _spaced(want)
    named = [s for s in sets if _spaced(s) in spoken]
    return max(named, key=len) if named else None


@tool(
    "change_outfit",
    "Change what you have on in your portrait when the user asks: change into one of your outfits (like "
    "a nightgown) or put on one of your underwear sets, by name, or get dressed in your everyday clothes "
    "again. When they ask you to put one on, call it with that name straight away: a name you don't have "
    "answers with the list, so there's no need to look first. It never takes anything off: when they ask you "
    "to take something off, that happens by itself, so just answer.",
    {
        "wear": {
            "type": "string",
            "description": "The name of an outfit or underwear set to put on (like 'nightgown' or 'blue'), "
                           "'dressed' to put your everyday clothes back on, or 'list' for what you have.",
        },
    },
    required=("wear",),
    available=_has_clothes,
    # Never a second pass for it: the portrait already changed her from his words,
    # and sent back, she wrote her whole reply out again and both were kept (2026-12-25)
    follow=False,
)
def _change_outfit(wear):
    from life import clothes

    want = str(wear or "").strip().lower()
    on, sets, got = _now()
    outfits = _outfits(got)
    everyday = outfits[0] if outfits else ""
    in_outfit = got.get("outfit") or everyday

    if want in ("dressed", "clothes", "your clothes", "dress") or (everyday and want == everyday):
        if got.get("wearing") == "none":
            return "This model's clothes don't come off, so there's nothing to put back on."
        if outfits and in_outfit != everyday:
            clothes.wear_outfit(everyday)
            return f"Done: you're back in your everyday clothes (out of your {in_outfit})."
        if got.get("wearing") in ("", "dressed"):
            return "You're already dressed."
        clothes.dress_up()
        return "Done: your clothes are back on."

    have = outfits[1:] + (sets if len(sets) > 1 else [])

    def listing():
        parts = []
        if outfits:
            parts.append(f"Your outfits: {', '.join(outfits)} (you have your {in_outfit} on).")
        if len(sets) > 1:
            parts.append(f"Your underwear sets: {', '.join(sets)}." + (f" You have the {on} set on." if on else ""))
        return " ".join(parts)

    if not have:
        return ("This model has no outfits or underwear sets to change between. Tell the user; don't pretend "
                "you changed.")

    if want in ("", "list", "sets", "which", "outfits"):
        # a list changes nothing: asked for the nightgown, she looked first, got this and
        # said she'd put it on without ever calling again (2026-12-25)
        return (listing() + " Nothing has changed yet. If they asked you to put one of these on, call "
                "change_outfit again now with its name. Don't say you changed until it says Done.")

    name = _pick(want, have)
    if not name:
        # The names are whoever made them (ocean, sakura), not what you'd call
        # them: "the blue set" is ocean, "your nightie" the nightgown. The model picks the close one.
        return (f"There's nothing called {wear!r}. {listing()} If one of these clearly fits what they asked "
                "for (a colour or a feel: ocean for blue, cherry for red; nightgown for a nightie), call "
                "change_outfit again with that one now. Only if none fits, or two fit equally, ask which they "
                "mean. Don't say you changed until it says Done.")

    if name in outfits:
        if _tame() and name in (got.get("not_tame") or []):
            return (f"Not while tame mode is on (streaming): your {name} stays off camera. Tell the user "
                    "you'll change later.")
        if name == in_outfit:
            if got.get("wearing") in ("", "dressed"):
                # on: maybe from before, maybe the portrait just changed her from his own words
                # (portrait.js wearFromYou). Either way it's on now; "already" had her say she hadn't changed
                return f"Done: your {name} is on."
            # In it, with something off. Not put back on here: asked to take the nightgown
            # off, the page took it off and she called this with "nightgown", which put it
            # straight back on (2026-12-25). Putting it back on when he asks happens on the
            # page from his words, like taking it off does.
            off = [p for p in got.get("off") or [] if not clothes._under(p)] or list(got.get("off") or [])
            return (f"Nothing changed. You're in your {name} outfit, and your {_and(off) if off else name} "
                    "is off right now. This tool doesn't take clothes off or put them back on: that happens "
                    "by itself when they ask. Just answer them.")
        clothes.wear_outfit(name)
        return f"Done: you're changing into your {name}."

    if _tame():
        return ("Not while tame mode is on (streaming): underwear stays off the table. Tell the user "
                "you'll change later.")

    off_under = [p for p in got.get("off") or [] if clothes._under(p)]
    if name == on and not off_under:
        return f"Done: you have the {name} set on."
    if name == on:
        # the set she's in, with some of it off: the same as the nightgown above. Asked to take
        # the bra off, a call with the set's name mustn't put it back on; asked to put it back
        # on, the page does that from his words (portrait.js wearFromYou)
        return (f"Nothing changed. You have the {name} set, and your {_and(off_under)} "
                f"{'is' if len(off_under) == 1 else 'are'} off right now. This tool doesn't take clothes off "
                "or put them back on: that happens by itself when they ask. Just answer them.")

    clothes.wear_set(name, put_on=True)
    wearing = got.get("wearing")
    if wearing in ("underwear", "bare"):
        return f"Done: you're in the {name} set now, and it shows."
    if wearing == "partly":
        return f"Done: you're in the {name} set now; whether it shows depends on what's still on over it."
    return f"Done: you're in the {name} set now. Your clothes are on over it, so it doesn't show unless they come off."
