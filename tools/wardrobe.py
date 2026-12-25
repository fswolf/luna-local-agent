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


@tool(
    "change_outfit",
    "Change what you have on in your portrait when the user asks: put on one of your underwear sets "
    "by name, or get dressed again. Only the sets listed in your situation exist; there are no others.",
    {
        "wear": {
            "type": "string",
            "description": "The name of an underwear set to put on (like 'blue'), or 'dressed' to put "
                           "your clothes back on.",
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
        if got.get("wearing") in ("", "dressed", "none"):
            return "You're already dressed."
        clothes.dress_up()
        return "Done: your clothes are back on."

    if not sets or len(sets) < 2:
        return ("This model has no underwear sets to change between. Tell the user; don't pretend you "
                "changed.")

    # "the blue set", "blue one", "Blue": the set named in what was asked
    spoken = " " + " ".join(want.replace("-", " ").replace("_", " ").split()) + " "
    name = next((s for s in sets if s == want), None) or next(
        (s for s in sets if " " + " ".join(s.replace("-", " ").replace("_", " ").split()) + " " in spoken), None)
    if not name:
        return (f"There's no {wear!r} set. Your sets: {', '.join(sets)}. Ask which one they mean, "
                "or pick from these; don't pretend you changed.")

    if _tame():
        return ("Not while tame mode is on (streaming): underwear stays off the table. Tell the user "
                "you'll change later.")

    if name == on and not [p for p in got.get("off") or [] if clothes._under(p)]:
        return f"You already have the {name} set on."

    clothes.wear_set(name, put_on=True)
    seen = got.get("wearing") in ("underwear", "bare", "partly")
    return (f"Done: you're in the {name} set now" + (", and it shows." if seen else
            ". Your clothes are on over it, so it doesn't show unless they come off."))
