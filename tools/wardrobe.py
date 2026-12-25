"""What she has on, changed when you ask (life/clothes.py). Before this the
only ways were her own free time and /outfit set: asked to put on the blue
set, she said yes and nothing happened, since there was nothing to call.
Taking clothes off still goes the way it always has (portrait.clothes:
gestures, tags or keywords)."""
from . import tool


def _now():
    from life import clothes

    got = clothes.known()
    return got.get("set") or "", list(got.get("sets") or []), got


def _has_clothes():
    """A portrait model whose outfit can change: underwear sets to pick from,
    or separate pieces that come off and go back on."""
    try:
        on, sets, got = _now()
        return len(sets) > 1 or bool(got.get("pieces"))
    except Exception:
        return False


def _tame():
    from life import clothes

    return clothes._tame()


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
    "Change what you have on in your portrait when the user asks: put on one of your underwear sets "
    "by name, or get dressed again. Not sure which sets you have? Call it with wear 'list'; a name "
    "that isn't one of them answers with the list too.",
    {
        "wear": {
            "type": "string",
            "description": "The name of an underwear set to put on (like 'blue'), 'dressed' to put "
                           "your clothes back on, or 'list' for the sets you have.",
        },
    },
    required=("wear",),
    available=_has_clothes,
    plans=r"\b(put on|change into|switch to|slip into|wear)\b.{0,30}\b(set|underwear|outfit|clothes|bra|panties)\b",
)
def _change_outfit(wear):
    from life import clothes

    want = str(wear or "").strip().lower()
    on, sets, got = _now()

    if want in ("dressed", "clothes", "your clothes", "dress"):
        if got.get("wearing") == "none":
            return "This model's clothes don't come off, so there's nothing to put back on."
        if got.get("wearing") in ("", "dressed"):
            return "You're already dressed."
        clothes.dress_up()
        return "Done: your clothes are back on."

    if not sets or len(sets) < 2:
        return ("This model has no underwear sets to change between. Tell the user; don't pretend you "
                "changed.")

    if want in ("", "list", "sets", "which"):
        return f"Your underwear sets: {', '.join(sets)}." + (f" You have the {on} set on." if on else "")

    name = _pick(want, sets)
    if not name:
        # The names are whoever made the sets' (ocean, sakura), not what you'd
        # call them: "the blue set" is ocean. The model picks the close one.
        return (f"There's no set called {wear!r}. Your sets: {', '.join(sets)}. If one of these clearly fits "
                "what they asked for (a colour or a feel: ocean for blue, cherry for red), call change_outfit "
                "again with that one now. Only if none fits, or two fit equally, ask which they mean. Don't "
                "say you changed until it says Done.")

    if _tame():
        return ("Not while tame mode is on (streaming): underwear stays off the table. Tell the user "
                "you'll change later.")

    if name == on and not [p for p in got.get("off") or [] if clothes._under(p)]:
        return f"You already have the {name} set on."

    clothes.wear_set(name, put_on=True)
    wearing = got.get("wearing")
    if wearing in ("underwear", "bare"):
        return f"Done: you're in the {name} set now, and it shows."
    if wearing == "partly":
        return f"Done: you're in the {name} set now; whether it shows depends on what's still on over it."
    return f"Done: you're in the {name} set now. Your clothes are on over it, so it doesn't show unless they come off."
