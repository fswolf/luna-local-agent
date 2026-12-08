# Scheduling: reminders, alarms, tasks and jobs

Luna has four ways to do something later. They sound alike and work very
differently, so this page puts them side by side. The short version:

- **Reminder:** she **tells you** something at a time. "Remind me at 5 to call the vet."
- **Alarm:** she **wakes you**, loud, until you answer. "Wake me at 7."
- **Task:** she **does something herself** at a time, with all her usual tools and your day in front of her. "Every day at 5, check my email from Lumen and answer it."
- **Job:** she **runs a check or a script of yours** on a timer, in a fresh turn with a short, safe tool list. "Every Sunday at 4am, run backups-to-nas.sh and tell me how it went."

## Side by side

| | Reminder | Alarm | Task | Job |
|---|---|---|---|---|
| What happens | She says it | She says it, then a tone, again and again | She does the work, then says what she did | She runs it, reads the result, tells you what matters |
| Who acts | You | You | Luna | Luna (or your script) |
| Her tools | None | None | All her usual ones | Only `plugins.cron.job_tools`: time, system health, web search, reading files, writing files |
| Your day in front of her | Yes | Yes | Yes | No: a fresh turn, knowing only the job's own words |
| Runs a script of yours | No | No | Only by asking you first, like any command | Yes, the exact one you approved |
| Asks you first | No | No | Whatever her tools ask anyway (a shell command, a file outside her folders) | Once, when you set it up; never again |
| Missed while Luna was closed | Said when she starts | Said if under 10 minutes late, else skipped | Done when she starts | Skipped |
| Kept in | `reminders/reminders.json` | `reminders/reminders.json` | `reminders/reminders.json` | `agent/cron.json` |
| List them | `/reminders` | `/alarms` (or `/reminders`) | `/reminders` (marked "task:") | `/cron` |
| Remove one | `/cancel N` | `/cancel N` | `/cancel N` | "cancel the nuc-update job" |
| Her tool | `set_reminder` | `set_alarm` | `set_task` | `schedule_job` |

All four only happen while Luna is running.

A **calendar event** is a fifth thing and isn't run by Luna at all: it's
an entry in your Google, CalDAV or calcurse calendar, added with
`calendar_change` ("put the dentist in my calendar for Friday at 3"),
that your phone and any other calendar app show. Luna reads it for the
day's plan and can offer a reminder before it ([Calendar](calendar.md)).

## Which one do I want?

1. **Do you just want to be told?** A **reminder**. To be woken: an **alarm**.
2. **Do you want her to do the work?**
   - It needs her normal tools (email, your files, the web, Home Assistant,
     music) or the day's conversation: a **task**.
   - It's a fixed check or a script of yours, the same every time, and it
     should be safe to run at 4am with nobody watching: a **job**.

Two real examples:

- **Checking and answering email is a task.** Jobs don't get the email tools,
  and a reply reads better with the day in front of her.
- **Updating a server is a job.** The script does the risky part the same way
  every time, you approved that exact script once, and she only reads what it
  printed.

## Asking for each

Say what you want, in plain words. The word you use picks the kind:

| You say | She makes |
|---|---|
| "**Remind me** every day at 5 to check my email" | a reminder: at 5 she **tells you** to check it |
| "**Every day at 5, check** my email from Lumen and answer it" | a task: at 5 she **checks and answers** |
| "**Wake me** at 7" | an alarm |
| "**Once a month, on the 1st at 4am, run** nuc-update.sh and tell me what it upgraded" | a job, with the script approved in a popup |

If she makes the wrong kind (a reminder where you wanted the work done),
`/reminders` shows it without "task:" in front. Fix it in one go:

> *"Cancel the 5pm email reminder and set it as a task instead: every day at 5pm, check emails from Lumen, reply to new ones, mark them read."*

Jobs take a cron line for the time. Her tool turns "the 1st of every month at
4am" into `0 4 1 * *` itself; if she struggles, say it outright:
*"use schedule_job, schedule 0 4 1 * *, script nuc-update.sh"*.

## Checking what's set

```
/reminders      reminders, alarms and tasks, numbered, with countdowns
/alarms         just the alarms (same numbers as /reminders)
/cancel 3       remove number 3
/when ...       how a time phrase is read, without setting anything
/cron           jobs, when each last ran, and each script's state
```

Or ask her: *"what reminders do I have?"*, *"what jobs do I have?"*.

## More on each

- [Reminders and alarms](reminders.md): the time phrases she understands,
  repeats, snooze, alarm volume and tones.
- [Scheduled jobs](jobs.md): approving a job, scripts, which tools a job gets,
  and a walkthrough copying backups to a NAS.
- [Sysadmin](sysadmin.md#helper-scripts): ready-made scripts for jobs (health,
  backups, CVEs, updates, website checks).
