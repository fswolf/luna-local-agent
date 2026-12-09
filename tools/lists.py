"""Lists (life/lists.py): shopping, to-do, and any other the user names."""
from . import tool

_LIST = {"type": "string", "description": "Which list: shopping (the default), to-do, or any name the user "
                                          "gives ('camping', 'christmas')."}
_ITEMS = {"type": "array", "items": {"type": "string"},
          "description": "One entry per item, in the user's words: ['milk', 'eggs', 'dish soap']."}


@tool(
    "list_add",
    "Put things on one of the user's lists: shopping, to-do, or any other they name. Use it for "
    "'add X to the list', 'we're out of X', 'put X on my to-do list'.",
    {"items": _ITEMS, "list": _LIST},
    required=("items",),
)
def _list_add(items, list="shopping"):  # noqa: A002 - the user's word for it
    from life import lists

    things = [items] if isinstance(items, str) else list_of(items)
    try:
        added, there = lists.add(list, things)
    except ValueError as e:
        return str(e)
    which = lists.name(list)
    out = []
    if added:
        out.append(f"Added to the {which} list: " + ", ".join(added) + ".")
    if there:
        out.append("Already on it: " + ", ".join(there) + ".")
    return " ".join(out) or "Nothing to add."


@tool(
    "list_show",
    "Read one of the user's lists (shopping, to-do, or another), or which lists there are. Use it for "
    "'what's on the list', 'what do I need', 'what's on my to-do list'.",
    {"list": {"type": "string", "description": "Which list. Leave out to hear every list and how long it is."}},
)
def _list_show(list=None):  # noqa: A002
    from life import lists

    return lists.describe(list)


@tool(
    "list_change",
    "Change items on one of the user's lists: tick them off ('got the milk', 'done: call the dentist'), "
    "untick one ticked by mistake, remove one put on by mistake, or clear the list.",
    {"action": {"type": "string", "enum": ["done", "undo", "remove", "clear"],
                "description": "done: ticked off. undo: back on. remove: gone for good. clear: everything ticked "
                               "off goes (with everything=true, the whole list)."},
     "items": _ITEMS, "list": _LIST,
     "everything": {"type": "boolean", "description": "clear only: the whole list, not just ticked items."}},
    required=("action",),
)
def _list_change(action, items=None, list="shopping", everything=False):  # noqa: A002
    from life import lists

    which = lists.name(list)
    things = [items] if isinstance(items, str) else list_of(items)
    try:
        if action == "clear":
            n = lists.clear(which, ticked_only=not everything)
            return f"Cleared {n} item{'s' if n != 1 else ''} from the {which} list."
        if not things:
            return "Which items?"
        if action in ("done", "undo"):
            changed, missing = lists.tick(which, things, undo=action == "undo")
            verb = "Ticked off" if action == "done" else "Back on the list"
        elif action == "remove":
            changed, missing = lists.remove(which, things)
            verb = "Removed"
        else:
            return f"No such action: {action}."
    except ValueError as e:
        return str(e)
    out = [f"{verb}: " + ", ".join(changed) + "."] if changed else []
    if missing:
        out.append(f"Not on the {which} list: " + ", ".join(missing) + ".")
    return " ".join(out)


def list_of(items):
    if not items:
        return []
    return [str(i) for i in items if str(i).strip()]
