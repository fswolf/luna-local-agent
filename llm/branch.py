"""Branch a reply from a token she was unsure of: what she'd have said if
she'd taken the runner-up there instead.

The thought log keeps, for every token she picked with less than 90%,
the few she nearly picked (llm/streaming.py _note_tokens), and the prompt
that run of tokens answered (thought_requests). A branch sends that same
prompt back with her reply up to the token as the start of an answer, the
runner-up in its place, and lets the model carry on: llama-server takes a
last assistant message as the start of the reply to continue.

The point is the question the game.js stall kept asking: was a tool call
ever on the table where she wrote "*bites her lip as I grab my tools~*"?
A close runner-up and she nearly did it; nowhere in the list and it was
decided before that point. Nothing here touches the conversation, her
history or the examples: it's a look, not a turn.

llama-server only: LM Studio reports no token probabilities, so there's
nothing to branch from. Replies only, not her thinking - continuing inside
an open think block isn't something the server does.
"""
import requests

import config
from config import LLM_HEADERS, LM_URL

MAX_TOKENS = 400        # enough to see where it goes; a branch isn't a whole turn


class BranchError(ValueError):
    """A branch that can't be made, said in words for the page."""


def branch(row_id, run, index, alt):
    """{"before", "token", "said", "alt", "instead"}: her reply up to the
    token, the token she picked and the rest of what she said, then the
    runner-up and where it went."""
    from mind import thoughtlog

    from .prompts import sampling_for

    if getattr(config, "LLM_BACKEND", "") != "llama":
        raise BranchError("branching needs llama-server: LM Studio doesn't report the tokens she nearly picked")
    runs = thoughtlog.tokens_for(row_id)
    asked = thoughtlog.requests_for(row_id)
    if not 0 <= run < len(runs):
        raise BranchError("that turn has no such round")
    request = asked[run] if run < len(asked) else None
    if not request:
        raise BranchError(f"this turn's prompt wasn't kept: only the newest {thoughtlog.REQUESTS_KEPT} "
                          "turns keep it, from the day branching was added")
    tokens = runs[run]
    if not 0 <= index < len(tokens) or tokens[index][1] != "a":
        raise BranchError("that isn't a token of her reply")
    text, _part, _lp, alts = tokens[index]
    if alt not in [a for a, _p in alts]:
        raise BranchError("that isn't one of the tokens she nearly picked there")

    before = "".join(t[0] for t in tokens[:index] if t[1] == "a")
    payload = {"model": request.get("model", ""), "stream": False, "max_tokens": MAX_TOKENS,
               "messages": list(request.get("messages") or []) + [{"role": "assistant", "content": before + alt}],
               # a reply being continued: her thinking is done. (llama-server
               # refuses to continue a reply with thinking on.)
               "chat_template_kwargs": {"enable_thinking": False}}
    payload.update(sampling_for(payload["model"]))
    try:
        response = requests.post(LM_URL, headers=LLM_HEADERS, json=payload, timeout=(10, 300))
        data = response.json()
    except requests.exceptions.RequestException as e:
        raise BranchError(f"couldn't reach llama-server: {e}") from e
    except ValueError:
        raise BranchError(f"llama-server answered HTTP {response.status_code}, not JSON") from None
    if not isinstance(data, dict) or not data.get("choices"):
        detail = data.get("error", data) if isinstance(data, dict) else data
        raise BranchError(f"llama-server: {str(detail)[:300]}")
    more = str((data["choices"][0].get("message") or {}).get("content") or "")
    if more.startswith(before + alt):            # a server that sends the start back too
        more = more[len(before + alt):]
    return {"before": before, "token": text, "said": "".join(t[0] for t in tokens[index:] if t[1] == "a"),
            "alt": alt, "instead": alt + more}
