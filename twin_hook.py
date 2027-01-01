#!/usr/bin/env python3
"""Twin's hook for Claude Code, Codex and OpenCode: SessionStart, Stop and SessionEnd.

No model call, no network. Every error is logged and the hook exits 0 with no output,
so it can never break a session.
"""
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import twin_common as tc  # noqa: E402


def _entrypoint(payload):
    ep = os.environ.get("CLAUDE_CODE_ENTRYPOINT")
    if ep:
        return ep
    # Fall back to the transcript's own field, from its first lines only.
    path = payload.get("transcript_path") or ""
    try:
        with open(path, "rb") as f:
            head = f.read(65536)
        for line in head.splitlines():
            try:
                d = json.loads(line)
            except ValueError:
                continue
            if isinstance(d, dict) and d.get("entrypoint"):
                return d["entrypoint"]
    except OSError:
        pass
    return ""


def _note_count(text):
    # Notes in a resume briefing each start with their "### date | title | id" heading.
    return sum(1 for line in (text or "").splitlines() if line.startswith("### "))


def _is_headless(ep):
    return ep.startswith("sdk")


def _maybe_start_sweep(cfg, min_gap_s):
    if os.environ.get("TWIN_NO_AUTOSWEEP"):
        return False
    stamp = tc.state_dir("last_sweep_start")
    last = 0
    for p in (stamp, tc.state_dir("last_sweep")):
        try:
            last = max(last, os.path.getmtime(p))
        except OSError:
            pass
    if time.time() - last < min_gap_s:
        return False
    tc.ensure_dir(os.path.dirname(stamp))
    with open(stamp, "w") as f:
        f.write(str(int(time.time())))
    import subprocess
    script = os.path.join(os.path.dirname(os.path.abspath(__file__)), "twin.py")
    tc.ensure_dir(os.path.dirname(tc.log_path("sweep.log")))
    with open(tc.log_path("sweep.log"), "a") as out:
        subprocess.Popen([sys.executable, script, "sweep", "--from-hook"],
                         stdin=subprocess.DEVNULL, stdout=out, stderr=out,
                         start_new_session=True, close_fds=True)
    return True


AGENTS = ("claude", "codex", "opencode")


def _agent(argv):
    """Which agent called: `twin_hook.py --agent codex`. Claude Code passes no argument."""
    if "--agent" in argv:
        i = argv.index("--agent")
        if i + 1 < len(argv) and argv[i + 1] in AGENTS:
            return argv[i + 1]
    return "claude"


def handle(payload, agent="claude"):
    if os.environ.get("TWIN_INTERNAL"):
        return None
    event = payload.get("hook_event_name") or ""
    sid = payload.get("session_id")
    if not tc.valid_sid(sid):
        return None
    cfg = tc.load_config()
    cwd = payload.get("cwd") or os.getcwd()
    if os.path.abspath(cwd).startswith(os.path.abspath(tc.twin_home())):
        return None  # Twin's own summary runs
    now = int(time.time())
    rec = tc.load_session(sid)

    if event == "SessionStart":
        ep = _entrypoint(payload) if agent == "claude" else agent
        if _is_headless(ep) and not cfg.get("include_headless"):
            return None
        source = payload.get("source") or "startup"
        if source == "fork":
            source = "startup"  # Codex: a forked thread starts like a new chat
        prev_active = (rec or {}).get("last_active", 0)
        pid, pid_start = tc.find_agent_process(agent)
        import twin_projects as tp  # only session start needs it; Stop stays fast
        catch = tp.is_catchall(cwd, cfg)
        rec = dict(rec or {})
        rec.update({
            "session_id": sid,
            "agent": agent,
            "transcript_path": payload.get("transcript_path") or rec.get("transcript_path", ""),
            "cwd": cwd,
            "project": tc.project_for(cwd, cfg),
            "catchall": catch,
            "status": "open",
            "pid": pid,
            "pid_start": pid_start,
            "boot": tc.boot_id(),
            "entrypoint": ep,
            "started_at": rec.get("started_at") or now,
            "last_active": now,
            "ended_at": None,
            "end_reason": None,
        })
        tc.save_session(rec)
        _maybe_start_sweep(cfg, int(cfg.get("sweep_min_interval_min", 10)) * 60)
        if not cfg.get("inject", True):
            return None
        # In a shared folder such as Downloads, the session's project is the work its notes were
        # filed under (written by the sweep), not the folder.
        topic = (tc.read_json(tc.state_dir("distilled", sid + ".json"), {}) or {}).get("topic") if catch else None
        resume = source == "resume" and prev_active
        mode = "resume" if resume else ("compact" if source == "compact" else ("startup" if source == "startup" else "clear"))
        if resume:
            project = topic or rec["project"]
            text = tc.build_briefing(cfg, project, "resume", since=prev_active, exclude_sid=sid)
            line = tc.status_line(cfg, project, mode, bool(text), _note_count(text))
        elif catch and not (mode == "compact" and topic):
            text, line = tp.portfolio(cfg, rec["project"], mode, cwd=cwd)
        else:
            text, line = tp.project_briefing(cfg, topic or rec["project"], mode)
        if source == "startup" and tp.review_due(cfg):
            rv = tp.review(cfg)
            if rv["open"]:
                text = (text + "\n\n" if text else "") + (
                    "<twin-weekly-review>\nTwin's weekly project review is due. %s\nIf the person asks for it, "
                    "run `%s review` and walk them through setting priorities and closing finished work.\n"
                    "</twin-weekly-review>" % (rv["summary"], tp.twin_cmd()))
                if cfg.get("show_status", True):
                    line = (line + "\n" if line else "") + "Twin weekly review: %s Ask Claude for the Twin weekly review." % rv["summary"]
                tp.mark_review_shown()
        out = {}
        if text:
            out["hookSpecificOutput"] = {"hookEventName": "SessionStart", "additionalContext": text}
        if line:
            out["systemMessage"] = line
        return out or None

    if rec is None:
        return None  # not tracked (started before install, or headless)

    if event == "Stop":
        if now - int(rec.get("last_active") or 0) < 60 and rec.get("status") == "open":
            return None
        rec["last_active"] = now
        rec["status"] = "open"
        tc.save_session(rec)
        _maybe_start_sweep(cfg, int(cfg.get("sweep_min_interval_min", 10)) * 60)
        return None

    if event == "SessionEnd":
        rec["status"] = "closed"
        rec["ended_at"] = now
        rec["last_active"] = now
        rec["end_reason"] = payload.get("reason") or "exit"
        tc.save_session(rec)
        _maybe_start_sweep(cfg, 20)
        return None
    return None


def main():
    try:
        raw = sys.stdin.read()
        payload = json.loads(raw) if raw.strip() else {}
        if not isinstance(payload, dict):
            return 0
        out = handle(payload, _agent(sys.argv[1:]))
        if out:
            sys.stdout.write(json.dumps(out))
    except Exception as e:  # never break a session
        tc.log("hook.log", "error: %r" % (e,))
    return 0


if __name__ == "__main__":
    sys.exit(main())
