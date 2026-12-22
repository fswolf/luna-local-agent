# The eval set: your own history as a test

Changing the model, loading a patch or turning a setting changes how the agent
behaves, and chatting for a while only tells you how it feels. The eval set is a test
suite made of real moments from your own history, where you already know what
"right" was. Each one is frozen, replayed against whatever is loaded now, and scored,
so two runs differ only by what you changed.

It answers questions like "is the 27B worth it over the 21B on my work?" or "did
the gesture patch break tool calling?" with numbers, item by item.

## What's in it

| Kind | Where it comes from | What scores 1 |
|------|--------------------|---------------|
| **Tool call** | A turn of yours that called a tool, and the tool worked | The first call names the right tool with the same values for every argument it had then. The right tool with other values is a half. Extra arguments don't count against it |
| **Routing** | The same tool items, without the chat model | Tool routing would offer that tool's group for the message on its own ([Tool calling](tools.md)) |
| **Recall** | A turn that looked a fact up with `recall_facts`, or one you add | The retriever picks the fact with room for only 3 facts. Picked with room for 10, what `recall_facts` shows, is a half |
| **Gestures** | A gesture example from the training set's held-back side | Its reply has the same gestures as yours. Both with none is a 1; otherwise the overlap of the two sets. Where in the reply they go isn't scored yet |
| **Habit** | A `/fix` correction from the held-back side | A softer score: the new reply is closer in meaning to your version than to the one you corrected (the embedding model judges) |

Nothing is run during a replay. A tool call is read and scored, so "turn off the
office light" never touches your house. Gesture and habit items come only from the
tenth of examples that training always holds back ([Patches](patches.md)), so a patch
can't have learned the answer.

Each item is frozen when it's added: the messages exactly as the model saw them,
the tools it was offered and what was right. A score from March means the same thing
in June.

## Building it

- **Proposed.** `/eval propose`, or **Look for more** on the Eval page, goes
  through the thought log and the examples for candidates: tool turns that worked
  (not flagged, no tool failed), recall that found the right fact, and held-back
  examples. They wait on the page; **Add** the ones where the answer shown really is
  right, **Drop** the rest (a dropped one isn't proposed again). Nothing goes in on its
  own: a wrong item is a wrong answer key.
- **From a turn.** In the thought viewer, a turn that called a tool has **add to
  eval** beside its star.
- **By hand.** `/eval recall where's my NAS? = the NAS is at 192.168.0.40` adds a
  question and the remembered fact that answers it (part of the fact is enough).
- **When something breaks.** A turn that went wrong in real use, once you've seen
  what it should have done, is the best item there is: it keeps that mistake from
  coming back unnoticed.

A turn can only become a tool item while its prompt is still kept: the thought log
keeps the newest 300 turns' prompts, and only from a model server that reports token
probabilities. Proposing now and then catches them in time.

## Running it

Load what you want to score (a model, a patch at some strength), then:

```
/eval run 21B q4            in the app: scores in the background and says when it's done
/eval compare               the last two runs side by side
```

or **Run** on the Eval page's Runs tab, or from the terminal:

```
python3 -m training.evaluate run --label "21B q4"
python3 -m training.evaluate run --only tool,routing
python3 -m training.evaluate compare
python3 -m training.evaluate list
```

Running from the app is better: every tool is registered there, plugins included.
From the terminal, an item whose tool comes from a plugin that isn't running is
skipped. Each item is asked at temperature 0 with a fixed seed, with the same
thinking budget as a real turn's first round. A run shares the model server with the
chat, so start one while you're not talking to it.

A run's scorecard is saved in `agent/eval/results/`: each kind's score, how many
were skipped, and every item's score and what the model did. Compare shows each kind
before and after, and lists the items that got worse with what was said both times,
so a regression is something to read, not just a number:

```
qwen3.5-9b (2026-12-22 21:10)  ->  21B q4 (2026-12-22 22:40)
  tool       82% ->   91%  (+9)
  routing    88% ->   88%  (+0)
  recall     70% ->   70%  (+0)
  gesture    61% ->   74%  (+13)
Worse on 2:
  tool: dim the bedroom lamp  (home_control({"entity": "bedroom lamp", "brightness": 30}) -> home_control({"entity": "bedroom lamp", "brightness": "30%"}))
  ...
```

Skipped isn't failed: an item whose tool isn't available, whose fact was forgotten
since, or that needs a server that's down is counted as skipped, never as a 0. With
10 facts or fewer, recall items are skipped too: every fact is sent with every turn,
so there's nothing to pick.

## The Eval page

`/eval` shows the counts and the page's address (127.0.0.1:8792/eval/). Three tabs:

- **The set:** every item, with what counts as right. **Remove** takes one out.
- **Proposed:** candidates waiting for you.
- **Runs:** Run (with a name for it), the last two compared, and every run so far.

## Where it's kept

`agent/eval/`: `items.jsonl` the set, `proposed.jsonl` what's waiting,
`results/` the scorecards. The items hold real conversations, so they never leave
your machine and never go into git.

## What's next

- Project steps: a past background step replayed in a throwaway copy of its folder at
  that commit, boxed in like background work, scored by its check and a second look.
- Training finishing with a run of its own: the new patch at strength 0 and at 1.
- Gestures scored on where they land in the reply, not only which ones.
