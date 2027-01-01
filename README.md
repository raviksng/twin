# Twin (working name)

Twin gives every Claude Code, Codex and OpenCode session the current state of your project, even after a restart or a crash.

It keeps one record per project on your machine: a log of dated notes, a current state page and a pinned file of your own corrections. Every new session receives that record before your first prompt, and again after Claude Code compacts a long conversation. A background sweep writes each session's work back to the record. Notes from your meeting tool can join the same record (off by default).

This README is the documentation. Design notes and measurements are in [docs/DESIGN.md](docs/DESIGN.md).

Status: v0.4. I built it for my own use first. 60 automated tests pass on macOS with Python 3.9. Summaries run through a Claude subscription sign-in only (`claude auth login`), never an API key.

## Requirements

- macOS or Linux, Python 3.8 or later (macOS ships 3.9), standard library only
- At least one coding agent: Claude Code (terminal or desktop app), Codex (CLI, IDE or desktop app) or OpenCode (1.x or 2.x)
- For summaries: a `claude` command that can make a call from the background (`claude /login` once), or `"backend": "none"` for plain notes

## Get started

```bash
git clone https://github.com/raviksng/twin.git ~/Projects/twin
cd ~/Projects/twin
python3 twin.py setup
```

The same three commands set up another machine. Each machine keeps its own record.

Setup is guided and takes about a minute. It looks at your sessions (read only), lists exactly what it will change, and asks before changing anything. Then it installs, checks whether summaries can run, and offers to build your first record from sessions active in the last three days.

Then open a new Claude Code session. Twin shows one line, such as "Twin: briefed this session from the storefront record (state from Dec 03 14:58, 2 newer notes)", and the session starts with the record. There is no command to run during normal work.

Not signed in for background calls yet? Twin writes plain notes, checks again every hour, and switches to summaries by itself once a call works.

## Commands

| Command | What it does |
| --- | --- |
| `twin setup` | Guided first run: look, explain, install, build the first record. `--yes` answers yes to every question |
| `twin survey` | Read only. Sessions, projects, most sessions open at once, transcript retention, existing hooks |
| `twin install` | Copies the program to `~/.twin`, connects the agents it finds, adds the launchd job and the record folder. `--agents claude,codex,opencode`, `--kb PATH`, `--interval N`, `--no-scheduler`, `--no-git`, `--backend claude/bedrock/none` |
| `twin connect [AGENT]` | Connects another agent: `claude`, `codex` or `opencode`. With no name, every agent found on this machine |
| `twin disconnect AGENT` | Stops tracking an agent's sessions. Its notes stay in the record |
| `twin uninstall` | Removes the hooks, the plugin and the job. Keeps the record. `--purge` also deletes `~/.twin` |
| `twin sweep` | Writes notes now. `--force` does not wait for quiet sessions, `--state` refreshes every state page |
| `twin status` | Sessions with state, project, last activity, unsaved size and note count |
| `twin restore` | Sessions that died in the last seven days, with the command that resumes each. `--open tmux` or `--open terminal` |
| `twin dismiss` | Clears died sessions from the restore list. `--all` or list numbers |
| `twin adopt` | Tracks sessions opened before install (last 3 days, last 300 KB of each) |
| `twin show [folder]` | Prints the briefing a new session in that project would get |
| `twin pin "text"` | Adds a lasting correction to the project's PINNED.md |
| `twin projects` | Active projects ranked, then idle, ready to close and closed. `--closed`, `--json` |
| `twin close NAME "outcome"` | Closes a finished project with what happened. A new note on it reopens it |
| `twin reopen NAME` | Reopens a closed project by hand |
| `twin priority NAME P0/P1/P2/none` | Sets your priority. At most 5 projects can be P0 or P1 |
| `twin due NAME 2026-12-18` | Sets a deadline (`none` clears it) |
| `twin merge FROM INTO` | Two names for the same work: notes, pins and names move into INTO |
| `twin rename OLD NEW` | Renames a project. Chats that use the old name still land in it |
| `twin split [folder]` | Sorts a shared folder's notes (Downloads) into the projects they are about. One model call |
| `twin review` | The weekly review: focus, what went idle, what looks done. Saved under `reviews/` |
| `twin stats` | Model calls, failures, tokens and estimated USD per day |
| `twin doctor` | Checks hooks, the job, hook speed and one live model call |

## What Twin changes on your machine

- `~/.claude/settings.json` (Claude Code) and `~/.codex/hooks.json` (Codex): three hook entries each (SessionStart, Stop, SessionEnd), marked by `twin_hook.py`. A dated backup is made first. Existing hooks stay. Uninstall restores each file byte for byte when nothing else changed.
- `~/.config/opencode/plugins/twin.js` (OpenCode): a plugin with no dependencies. Twin never overwrites a file there that is not its own.
- `~/Library/LaunchAgents/com.twin.sweep.plist` on macOS, or a systemd user timer on Linux: a sweep every 15 minutes and at login, at low priority.
- `~/.twin/`: the program, `config.json`, the session ledger, offsets, usage and logs.
- `~/twin-kb/`: the record, a local git repository with no remote (D5).

## The record

```
~/twin-kb/projects/<project>/LOG.md      dated notes, oldest first, never rewritten
~/twin-kb/projects/<project>/STATE.md    current state, rewritten by the sweep; conflicts go under "To settle"
~/twin-kb/projects/<project>/PINNED.md   your corrections, always included, never rewritten
~/twin-kb/projects/<project>/PROJECT.json name, open or closed, priority, due date, other names
~/twin-kb/reviews/<year>-W<week>.md      weekly reviews you ran
```

Outside shared folders, a project is named by the first of: `project_map` in config.json, a `.twin-project` file in the folder or a parent, the git repository name (worktrees use the main repository), the folder name. A name merged or renamed into another project follows it.

## Projects

A project is a piece of work, not a folder. In a repository or a project folder, the folder names it. In a shared folder (your home folder, Downloads, Desktop and Documents, set by `catchall_folders`), Twin asks the model which piece of work each chat was about and files the note there, reusing an existing name when one fits. A chat that opens in a shared folder is briefed with every active project, ranked.

| State | Meaning |
| --- | --- |
| Active | Worked on in the last 7 days (`idle_days`) |
| Idle | No work for 7 days. It leaves the active list; nothing is deleted |
| Closed | You closed it with an outcome. It leaves lists and briefings; a new note on it reopens it |

Twin suggests closing a project that has been idle 21 days (`close_suggest_days`) or whose state page says it looks done. It never closes one by itself.

Ranking, in this order: your priority (P0, P1, P2), a deadline in the next 14 days (`due_soon_days`), someone blocked on you, the number of items waiting on you, the most recent work. Priority is yours to set; the rest comes from the state page, which now has "Waiting on you" and "Lifecycle" sections. At most 5 projects can be P0 or P1 at once (`wip_limit`); a sixth asks which one moves to P2.

The weekly review shows once, in the first chat on or after Monday 6:00 (`review_day`, `review_hour`; `weekly_review: false` turns it off). Ask Claude for it, or run `twin review`.

You can say any of this in a chat, such as "close Night Reader, shipped v1.2" or "Twin and the context layer are the same project". The briefing tells Claude which command to run.

## Agents

| | Claude Code | Codex | OpenCode |
| --- | --- | --- | --- |
| How Twin hears about a chat | Hooks | Hooks | Plugin |
| Chat starts with the record | Yes | Yes | Yes, in the system prompt of every request |
| After compaction | Briefed again | Briefed again | Briefed again |
| Where the chat is read from | Claude Code's transcript | Codex's rollout file | A copy the plugin saves at `~/.twin/state/transcripts/opencode` |
| One-time step in the agent | None | Trust Twin's hooks: `/hooks`, or Settings, Hooks | Restart OpenCode |
| Resume after a crash (`twin restore`) | `claude --resume ID` | `codex resume ID` | `opencode --session ID` |

All agents share one record: a Codex chat and a Claude Code chat in the same project read and write the same notes. Summaries are written through your Claude subscription, whichever agent did the work, under the same monthly cap. A machine without a signed-in `claude` gets plain notes.

Limits:
- Codex compresses rollouts older than 7 days (`.jsonl.zst`). Twin reads only uncompressed ones, so `twin adopt` and the sweep skip chats Twin never saw before that.
- `codex exec` runs are not tracked, like headless Claude Code runs.
- The OpenCode plugin saves user text, replies, and which files were edited and which commands ran. It saves no tool output, file contents or reasoning. OpenCode 1 reports a finished chat only when it is deleted; Twin otherwise treats a chat as done after 10 quiet minutes.
- OpenCode 2's idle hook is marked experimental by OpenCode and may change.

## Data rules

- Only the conversation is read: your prompts, the agent's replies and a one line trace of tools used. Tool output, file contents, thinking and images are dropped.
- Every piece of text is masked for secrets when it is read, before any other use, session titles included.
- Summaries go to the model service Claude Code already uses. Nothing else leaves the machine. The record has no remote.
- The meeting source is off until D7 (policy check) is settled: `"meetings_enabled": true` plus `meeting_dirs` and `meeting_rules`.
- This repository holds code only. Session text, notes and records never enter it. The pre-commit check enforces that.

## Development

```bash
git config core.hooksPath .githooks     # once per clone: turns on the pre-commit check
python3 -m unittest discover -s tests -v
```

Tests use a stand-in for the `claude` command (`tests/fake_claude.py`) and a temporary home folder. One test parses up to five real transcripts on the machine, read only. Codex tests use rollout lines in the format of Codex's source (December 2026). OpenCode tests load the real plugin in Node (`tests/opencode_harness.mjs`) against stand-ins for OpenCode 1 and 2; they are skipped without `node`.
