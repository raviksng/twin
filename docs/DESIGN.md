# Design notes for the build

The full spec (a PRFAQ with a high-level and a low-level design, the LLD) is not published. This file records where the build differs from that low-level design and what was measured.

## Where v0.2 differs from the LLD

| Area | LLD | This build |
| --- | --- | --- |
| Masking | At the model call (defect 1: titles leaked) | When a line is read. Titles, notes, headings and the briefing see masked text only |
| PINNED.md | Designed | Built. `twin pin`, always first in the briefing, never rewritten, passed to the state refresh |
| Conflicts | The newer date wins | The state page has a "To settle" section; the state prompt keeps both claims there |
| Sessions covered | Terminal only | Terminal and the desktop app. Both write to `~/.claude/projects` and run hooks |
| Briefing | Start and resume | Also after compaction (SessionStart `source=compact`) |
| Briefing frame | `<project-memory>` | Same, plus any `project-memory` tag inside a note is removed so a note cannot close the frame |
| Meeting source | Designed | Built, off by default (D7). Keyword rules map a file to a project; unmatched files go to `inbox` |
| Survey | None | `twin survey`, read only, counts by message timestamps |
| Adopt | By file date | By the last message's timestamp. File dates on the test Mac had been rewritten by a copy |
| Not signed in | Treated like any model failure: plain notes after 24 hours | A login error writes plain notes at once and is retried once an hour; summaries switch on by themselves after sign in |
| First run | `twin install` | `twin setup`: read only look, a list of every change, consent, install, a first record from the last 3 days |
| What the person sees | Nothing | SessionStart returns a `systemMessage`: "Twin: briefed this session from the X record (...)". `show_status: false` turns it off |
| New project | State refreshed at the first note | The 24 hours start at the first note, so a new project gets a state page after 5 notes or 24 hours |
| Project (v0.3) | A folder | A piece of work. Shared folders (home, Downloads, Desktop, Documents) file each note under the work it is about, named by the note's model call; without a model, by a project name in the chat title |
| Lifecycle (v0.3) | None | Open or closed in PROJECT.json; active or idle from the last note (7 days). Idle is never deleted. Closing writes an outcome note; a new note reopens |
| Priority (v0.3) | None | P0, P1 or P2 set by the person; ranking then uses deadlines, blocking, waiting items, recency from the state page. At most 5 focus projects |
| Briefing in a shared folder (v0.3) | The folder's record | Every active project ranked, with goal, status, what waits on the person, next step and the path to its full record |
| Weekly review (v0.3) | None | Shown once a week in the first chat from Monday 6:00; `twin review` prints and saves it |
| Agents (v0.4) | Claude Code only | Claude Code and Codex through hooks (same payload and output shape); OpenCode through a plugin that saves the chat in Claude Code's line shape, so one reader serves both. `twin_agents.py` holds what differs per agent |
| LOG.md (v0.3) | Never rewritten | Still append only, except `merge` and `split`, which the person runs; the record's git history keeps the old files |

## Measured on 3 December 2026 (MacBook, macOS, Python 3.9.6, Claude Code 2.1.334)

| Measure | Result |
| --- | --- |
| Test suite | 60 tests, 60 pass (v0.4) |
| Hook, median of 21 Stop calls | 43.9 ms, of which about 43.6 ms is Python starting. The LLD's 22 ms was Linux |
| 30 MB transcript | Read in 0.04 s; one chunk is 34,854 characters, under 50,000 |
| Real transcripts, last 300 KB of each of 14 | Kept text is 1.7% of raw bytes |
| End to end in a sandbox on real transcripts, plain notes | 12 notes and 3 state pages in 0.18 s |
| Live model call | Claude Code 2.1.334 accepted every flag in both modes and answered "Not logged in". Twin reported it and wrote no error text |

## Open findings

- Automated runs cannot be told apart by entry point. A `claude -p` run started inside a session inherits `CLAUDE_CODE_ENTRYPOINT` from it, so its transcript says `claude-desktop`. Twin's own calls are still excluded by folder and `TWIN_INTERNAL`.
- The background job needs its own login. The desktop app signs in its own sessions; neither `claude` binary on the test Mac could make a call from outside it.
- The PATH `claude` on the test Mac is 1.0.72 and lacks `--bare` and `--tools`. Twin picks the newest binary it finds, here the desktop app's bundled 2.1.334.
- Marker times are whole seconds, so a note written in the same second as a state refresh counts as folded.
- A note's time is when the sweep wrote it, not when the work happened, so "last worked on" can trail by up to 45 minutes.
- Topic names come from a small model. Near duplicates ("Night Reader", "Night Reader extension") are caught by prefix and similarity; anything else is fixed with `twin merge`.
- Session start loads the projects module (about 12 ms on the test Mac). Stop and SessionEnd do not.
- Fixed in v0.4: the uninstall test stopped the real background job on the test Mac, because `launchctl bootout` named the job, not the test's home folder. Twin now stops a job only when its own plist is in the home folder it runs with.
- v0.4 Codex and OpenCode support is built from their source code (openai/codex main, December 2026; anomalyco/opencode v1.19.6 and v2.4.5) and tested against stand-ins. Neither agent was installed on the build Mac, so it has not yet run against a real Codex or OpenCode chat.
- Codex skips hooks the person has not trusted. Twin does not write trust entries itself; the person approves them in `/hooks`.
- Codex's `systemMessage` shows as a warning in Codex's interface, so Twin's status line looks like a warning there. `"show_status": false` turns it off.
- The OpenCode plugin exports one object with both `server` (OpenCode 1) and `setup` (OpenCode 2). OpenCode 2 accepting the extra `server` key relies on its schema ignoring unknown keys, checked in its source but not in a running OpenCode.
