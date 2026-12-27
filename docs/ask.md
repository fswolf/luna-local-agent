# Asking a bigger model

The agent can send Claude, Grok, ChatGPT or DeepSeek a question when you tell it to. The
model writes one question, gets the answer, does what you asked with it, and tells you in
the persona's own words. The bigger model is a reference, not a replacement for the chat model.

```
"Luna, ask Claude how a heat pump works"
"ask Grok what's new in Fedora"
"ask Claude for a script that finds duplicate photos, then run it"
"ask your big brother ..."        (the default provider)
```

## What comes back

An explanation is kept under 300 words. Code has no limit: the bigger model is told to give
the whole of it, ready to run as written. A long script can take a while to write, so it's
given three minutes.

**It gets used.** When you asked for something to be done with the answer (run it, save it,
fix the file with it), the model is told to do that with its own tools before it reports back.
Writing a file or running a command still asks you, the same as ever.

**It stays in the conversation.** Up to 6,000 characters of the answer are kept in the
history, enough for a whole script, so "now make it blue" a few messages later still has
the script to work from. Other tools' results are kept at 200.

**Follow-ups are remembered.** A question carries the last two before it, with their answers,
so "ask Claude to add windows" reaches Claude with the script it's about:

| Asked from | What goes along |
|---|---|
| Your chat | the last two asked from your chat, up to 3 hours back |
| A project's work step | the last two asked from that same project, up to 24 hours back |

Only to the same provider, so Claude's answers never go to Grok, and chat and projects
don't see each other's. Code a work step attached isn't sent again: the files have probably
changed since. `/ask <question>` typed by you starts fresh every time.

## Only when you ask

A small model either never calls a tool or calls it every turn, so this one only
works on a turn where your own message says "ask Claude", "ask Grok", "ask ChatGPT", "ask DeepSeek",
"check with ..." or "ask your big brother". That message is good for one question and
one follow-up. The one exception is unprompted asking, below, which you switch on.

It never runs for a guest or a stranger, stream chat, Discord, a scheduled job or a
game, or while arousal is in a band marked lewd (the privacy rule: nothing from a private moment
goes to an outside model; the reply says so, and it works again once the mood value drops). There's
a daily limit too, 30 questions by default, for all providers together.

When an answer comes back empty, the reply says why: the model ran out of room before it
wrote anything (raise `max_tokens`), or it declined. The log has the stop reason.

## Unprompted, if you switch it on

Off by default. With `/ask auto on`, the model may call the default provider unprompted when
a script or sysadmin problem is stuck: an error it can't fix, a service that
won't start. Web search stays the first step for facts, news and docs; the bigger model
is for when something needs explaining or reasoning through, or searching didn't help.

- On your own turns, with the same limits as above (no guests, chat, jobs, games
  or while lewd), and in a project's background work steps (below).
- Only after another tool has already run that turn.
- Once per turn, and 5 a day at most (`auto_daily`), inside the daily limit.
- Every time, the whole of it shows in the chat (why, the question, the answer), and the
  reply says a question went out.

**In a project's work steps.** A background step may ask too: up to three
questions a step, a question and two follow-ups, and the follow-ups carry
the earlier questions and answers so the bigger model sees one conversation.
A later step's first question carries the project's last two (above).
A step's conversation counts once toward `auto_daily`; every question counts
toward `daily_cap`. Each answer comes back with a reminder to check it
against the files before acting on it. A work step can also give `code`,
the file and lines the bigger model should see (`assets/js/game.js:380-430`,
several comma-separated): the real lines are read from the project's folder
and sent with the question, up to 200 lines a file and about 6,000
characters in all, so the code it sees is the code that's there, not the
model's memory of it. Only a work step attaches code; in your own
conversation only the question goes, as before. The Asks view and the chat
show which lines were sent. Asking sits next to a web search as
the two ways out when a step gets stuck (see
[projects](projects.md#background-work)), offered equally and never ordered:
whether to is the model's call. The work log says each time a stuck step was
offered them, or why the ask wasn't there (plugin off, `/ask auto` off, no
key, the daily limit used). What it asked, why and the answer are kept with that step, on the
Projects page's Logs tab, which also lists every question asked, from chat
or a work step, under **Asks**.

`/ask auto off` puts it back to only when you ask.

## Every question, written down

Each question that goes out shows in the chat once it's answered, all of it:

```
Luna asked Claude (claude-haiku-5-5, 4.1s) - you asked for it
  why: the user wants two cron jobs not to overlap
  asked: How do I stop two cron jobs overlapping?
  answer: Wrap each in flock with the same lock file...
```

The tool asks the model for a reason with every question (`why`), so one
asked on its own says what it was stuck on. A question that makes no sense
is there to see, with the answer that came back. When earlier questions went with it, it
says so: `sent along: the last 2 asked before it, and the answers`.

The turn keeps it too. In the [thought viewer](reasoning.md#reading-it), a turn that asked has
a part called **Asked a bigger model** with who, why, the question and the whole answer.
`/thoughts asked` prints the same in the terminal for the last turn that asked, and
`/thoughts asked 2` the one before it.

All of them are kept in `agent/asks.jsonl` (the last 500): when, the
provider and model, who asked (you asked for it, on its own, or `/ask` by
you), why, the question, the whole answer or the error, how long it took,
and where from (your chat, a job, a project). `/ask log` shows the last 10,
`/ask log 30` more.

## What leaves your machine

The question the model writes, and the last couple it asked that same provider with the
answers it gave ([above](#what-comes-back)). A work step can attach lines of code. Not the
prompt, the memory store, the known people or the conversation. The prompt tells the model to leave personal details out of it, and every
question that went out is in `agent/asks.jsonl` and was shown in the chat.

The answer is treated as outside content, like a web page. A turn that calls a tool
never becomes a patch example, so a bigger model's words never end up in a patch.

## Setting it up

1. Get an API key from the provider:
   - Claude: [platform.claude.com](https://platform.claude.com). A Claude Max plan
     includes monthly API credits once a Console organization is linked (claude.ai,
     Settings > Billing).
   - Grok: [console.x.ai](https://console.x.ai)
   - ChatGPT: [platform.openai.com](https://platform.openai.com)
   - DeepSeek: [platform.deepseek.com](https://platform.deepseek.com)
2. Put the keys in `~/.config/ai-voice/ask.json`, never in `config.json` (it's in
   the repo):

   ```json
   {"claude": "sk-ant-...", "grok": "xai-...", "openai": "sk-...", "deepseek": "sk-..."}
   ```

   Or set `ANTHROPIC_API_KEY`, `XAI_API_KEY` or `OPENAI_API_KEY` instead. One key is
   enough.
3. `/ask on` (saved, so it's on next launch too), or space on "ask plugin" in the tools
   pane (Tab twice), under Ask a bigger model. "Unprompted" is the row below it, with
   what its prompt line costs in context. Every setting below is also in the settings
   pane (Tab three times), under Ask a bigger model (Claude, Grok, ChatGPT, DeepSeek).

## Commands

```
/ask on | off               start or stop it
/ask                        default provider, model, keys found, questions used today
/ask <question>             ask directly; the answer is shown, the chat model isn't involved
/ask with grok <question>   the same, another provider
/ask use grok               change the default provider (claude, grok, openai, deepseek)
/ask auto on | off          allow unprompted questions when stuck (saved)
/ask log [n]                the last n questions sent (10): why, what, the answer
/thoughts asked [n]         what the last turn that asked sent, and the whole answer
```

## Settings

`config.json`, under `plugins.ask`:

| Setting | Default | |
|---|---|---|
| `provider` | `claude` | who "your big brother" is |
| `models` | `{}` | per provider: a box for each on the settings page (blank uses the default below), or `{"claude": "claude-opus-5-5"}` in config.json |
| `daily_cap` | `30` | questions a day, all providers together |
| `auto` | `false` | allow unprompted questions when stuck (`/ask auto on`) |
| `auto_daily` | `5` | unprompted questions allowed a day |
| `max_tokens` | `8192` | Claude's room to think and answer. Claude thinks by default and the thinking counts toward this, so a low limit can leave no room for the answer itself, or cut a script off. The others get no limit |

A `config.json` made from an older `config.example.json` may still say `"max_tokens": 600`
here. That's too low for anything worth asking: set it to 8192.

Default models: `claude-haiku-5-5`, `grok-4.7`, `gpt-5.4-mini` and `deepseek-flash`
(DeepSeek's other model is `deepseek-v4-pro`: `{"deepseek": "deepseek-v4-pro"}` in
`models`). A question costs a fraction of a cent on Haiku or DeepSeek, a little more on
the others; a whole script, or a follow-up that carries earlier answers, costs more than a
one-line question. DeepSeek's servers are in China; what's sent is the same as for the others.
