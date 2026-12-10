# Terminology

Luna is a persistent-state agent harness. This page fixes the words used
for its parts. Code comments, settings text, docs, the wiki, the site and
the README all follow it, whoever writes them, people or agents.

## Terms

| Term | Means | Lives in |
|---|---|---|
| **Luna** | The name of the software. Use it the way you would use the name of any program: "install Luna", "Luna runs on Linux". | The repo |
| **the harness** | The program itself: it takes input, builds the prompt, calls the model, runs tools, stores state and sends output. | `main.py` and everything it loads |
| **the model** | The LLM behind the configured endpoint (LM Studio or any OpenAI-compatible server). It returns text and tool calls. Nothing else in the system generates text. | Outside the repo |
| **the agent** | The harness, the model and the persona running together. Use it when describing behaviour the user sees: "the agent answers", "the agent calls a tool". | |
| **the persona** | The name, personality, tone, traits and rules the user writes. It is text placed in the system prompt. The user owns it; code never hard-codes any part of it. | `agent/agent.json` |
| **the user** | The person in the `user` block of `agent/agent.json`. In user-facing docs, "you". | `agent/agent.json` |
| **people** | Other people the harness can identify (voice prints, faces, chat names). | `docs/people.md` |
| **turn** | One input, the model calls and tool calls it causes, and the output. | |
| **state** | Everything stored between turns: memory, mood, skills, projects, people, schedules. | `agent/*.db`, `agent/*.json` |
| **memory** | The stored facts, episode notes and pages, and the step that selects them for the prompt. | `agent/notebook.db` |
| **mood** | A stored value that selects prompt lines and portrait face weights. It is a variable, not an emotion. | `agent/moods.json` |
| **portrait** | A renderer (3D, Live2D or line face) driven by the harness's event stream. | `portrait/` |
| **the avatar** | The character model the portrait draws. Body parts and movements belong to it: "the avatar's hand", "the avatar waves". | `portrait/models/` |
| **station** | A remote input/output device (phone, tablet, satellite) that relays audio and text to the harness. | `web/station.py` |
| **reminder, alarm, task, job** | Scheduled turns or messages. See [Scheduling](scheduling.md). | |

The default persona is also named Luna. When text is about the software,
write "Luna" or "the harness". When it is about the persona's behaviour,
write "the persona" or "the agent", never the persona's name, because the
user can change it.

## Rules

- **Pronouns.** The harness, the agent, the model and the avatar are "it".
  Persona pronouns belong only inside persona text (`agent.json`, example
  personas) and in quoted lines the agent says.
- **No mental-state verbs for software.** Not "thinks", "wants", "feels",
  "notices", "decides", "knows", "remembers", "likes" or "is allowed".
  Say what the code does: "the prompt includes", "the harness stores",
  "the watcher checks", "the model is asked", "the tool is disabled for".
- **Describe the mechanism.** What triggers it, what data it uses, what it
  outputs.
- **Settings say what changes.** Each setting's text states what is
  different when the value changes, in those terms.
- **Plain and literal.** No figures of speech for parts of the system.

## Examples

| Instead of | Write |
|---|---|
| Every turn, before she answers, Luna works out who said it. | Every turn, the harness identifies the speaker before calling the model. |
| Who she is (settings section) | Personality |
| her memory | the memory store |
| She notices the disk is nearly full and offers to help. | A watcher checks disk usage every 10 minutes; above the limit, an offer line is added to the next prompt. |
| Scheduled jobs: nobody, she's starting the turn herself. | Scheduled jobs: no speaker; the scheduler starts the turn. |
| what she's allowed to do | which tools are enabled for that person |
| her mood changes | the mood value changes |
