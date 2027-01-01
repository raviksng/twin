#!/usr/bin/env python3
"""Stand-in for the claude command line in tests. Records every call; behavior set by FAKE_CLAUDE_MODE."""
import json
import os
import sys
import time

args = sys.argv[1:]
if "--version" in args:
    print("2.1.334 (Claude Code)")
    sys.exit(0)
if args[:2] == ["auth", "status"]:
    method = os.environ.get("FAKE_AUTH_METHOD", "claude.ai")
    print(json.dumps({"loggedIn": method != "none", "authMethod": method, "subscriptionType": "max"}))
    sys.exit(0)
stdin = sys.stdin.read()
log = os.environ.get("FAKE_CLAUDE_LOG")
if log:
    with open(log, "a") as f:
        f.write(json.dumps({"args": args, "stdin": stdin, "internal": os.environ.get("TWIN_INTERNAL"),
                            "api_key": os.environ.get("ANTHROPIC_API_KEY"), "base_url": os.environ.get("ANTHROPIC_BASE_URL"),
                            "cwd": os.getcwd()}) + "\n")
mode = os.environ.get("FAKE_CLAUDE_MODE", "ok")
system = args[args.index("--system-prompt") + 1] if "--system-prompt" in args else ""


def out(result, is_error=False):
    print(json.dumps({"type": "result", "subtype": "success", "is_error": is_error, "result": result,
                      "usage": {"input_tokens": len(stdin) // 4, "output_tokens": 60}, "total_cost_usd": 0.0012}))
    sys.exit(0)


if mode == "error":
    out("Invalid API key. Please run /login", True)
if mode == "overloaded":
    out("Overloaded", True)
if mode == "limit":
    out("Claude AI usage limit reached. Your limit will reset at 5pm.", True)
if mode == "garbled":
    print("this is not json")
    sys.exit(0)
if mode == "sleep":
    time.sleep(5)
if mode == "fail_bare" and "--bare" in args:
    out("Not logged in", True)
if mode == "nothing":
    out("NOTHING")
TOPICS = (("night reader", "Night Reader"), ("dark mode", "Night Reader"), ("jharokha", "Jharokha"),
          ("photo frame", "Jharokha"))


def topic(text):
    if os.environ.get("FAKE_PROJECT"):
        return os.environ["FAKE_PROJECT"]
    low = text.lower()
    for word, name in TOPICS:
        if word in low:
            return name
    return "none"


if "Reply with JSON only" in system:
    import re
    notes = re.findall(r'<note n="(\d+)">(.*?)</note>', stdin, re.S)
    out(json.dumps({n: topic(t) for n, t in notes}))
if "current state page" in system:
    waiting = os.environ.get("FAKE_WAITING", "None")
    life = os.environ.get("FAKE_LIFECYCLE", "active")
    out("## Goal\nShip the thing\n\n## Status\n- going well\n\n## Decisions\n- plan B\n\n"
        "## Waiting on you\n%s\n\n## To settle\n- tax per region (12-01) vs per store (12-03)\n\n## Lifecycle\n%s" % (waiting, life))
body = "- **Did:** worked on the parser\n- **Decided:** use plan B"
if "Project: <name>" in system:
    body = "Project: %s\n%s" % (topic(stdin), body)
out(body)
