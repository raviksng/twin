"""The coding agents Twin connects to: Claude Code, Codex and OpenCode.

For each agent: whether it is on this machine, how Twin hears about its sessions (hooks or a
plugin), how to read its chat files and the command that resumes a session. The record,
projects and briefings are the same for every agent. Imported by twin.py only, not the hook.
Standard library only.
"""
import json
import os
import re
import shutil
import sys
import time

import twin_common as tc

AGENTS = ("claude", "codex", "opencode")
LABEL = {"claude": "Claude Code", "codex": "Codex", "opencode": "OpenCode"}
HOOK_MARK = "twin_hook.py"
PLUGIN_MARK = "twin-opencode-plugin"
EVENTS = ("SessionStart", "Stop", "SessionEnd")


def label(agent):
    return LABEL.get(agent or "claude", agent)


def agent_of(rec):
    return (rec or {}).get("agent") or "claude"


def parse_list(text):
    """'claude,codex' -> ['claude', 'codex']; unknown names raise SystemExit."""
    out = []
    for n in (text or "").replace(" ", ",").split(","):
        n = n.strip().lower()
        if not n:
            continue
        n = {"claude-code": "claude", "claudecode": "claude", "open-code": "opencode"}.get(n, n)
        if n not in AGENTS:
            raise SystemExit("Unknown agent %r. Twin connects to: %s" % (n, ", ".join(AGENTS)))
        if n not in out:
            out.append(n)
    return out


# ---------------------------------------------------------------- where each agent lives


def codex_home():
    return os.environ.get("CODEX_HOME") or os.path.join(tc.home(), ".codex")


def codex_hooks_path():
    return os.path.join(codex_home(), "hooks.json")


def opencode_config_dir():
    base = os.environ.get("XDG_CONFIG_HOME") or os.path.join(tc.home(), ".config")
    return os.path.join(base, "opencode")


def opencode_plugin_path():
    return os.path.join(opencode_config_dir(), "plugins", "twin.js")


def transcripts_dir(agent):
    """Where Twin keeps chat files it writes itself (OpenCode keeps its chats in a database)."""
    return tc.state_dir("transcripts", agent)


def _apps(*names):
    return any(os.path.exists(os.path.join(root, n)) for root in ("/Applications", os.path.join(tc.home(), "Applications"))
               for n in names)


def detected(agent):
    """Is this agent installed or used on this machine?"""
    if agent == "claude":
        return bool(shutil.which("claude")) or os.path.isdir(tc.claude_dir())
    if agent == "codex":
        return bool(shutil.which("codex")) or os.path.isdir(codex_home()) or _apps("Codex.app")
    if agent == "opencode":
        return (bool(shutil.which("opencode")) or os.path.isdir(opencode_config_dir())
                or os.path.exists(os.path.join(tc.home(), ".opencode", "bin", "opencode")) or _apps("OpenCode.app"))
    return False


def resume_cmd(agent, sid):
    if agent == "codex":
        return "codex resume %s" % sid
    if agent == "opencode":
        return "opencode --session %s" % sid
    return "claude --resume %s" % sid


def hook_cmd(agent):
    cmd = '"%s" "%s"' % (sys.executable, os.path.join(tc.twin_home(), "twin_hook.py"))
    return cmd if agent == "claude" else cmd + " --agent " + agent


# ---------------------------------------------------------------- hooks files (Claude Code and Codex share a shape)


def _is_ours(entry):
    return any(HOOK_MARK in str(h.get("command", "")) for h in (entry.get("hooks") or []) if isinstance(h, dict))


def _entries(agent):
    cmd = hook_cmd(agent)
    if agent == "codex":
        # Codex cuts added context at 2,500 tokens unless told otherwise; SessionEnd allows 3 seconds at most.
        # hooks.json rejects unknown fields, so only fields Codex defines are used.
        return {
            "SessionStart": {"hooks": [{"type": "command", "command": cmd, "timeout": 10,
                                        "additionalContextLimit": 4000}]},
            "Stop": {"hooks": [{"type": "command", "command": cmd, "timeout": 10}]},
            "SessionEnd": {"hooks": [{"type": "command", "command": cmd, "timeout": 3}]},
        }
    return {
        "SessionStart": {"hooks": [{"type": "command", "command": cmd, "timeout": 10}]},
        "Stop": {"hooks": [{"type": "command", "command": cmd, "async": True, "timeout": 10}]},
        "SessionEnd": {"hooks": [{"type": "command", "command": cmd}]},
    }


def _install_info_path(agent):
    return os.path.join(tc.twin_home(), "install.json" if agent == "claude" else "install-%s.json" % agent)


def add_hooks_file(agent, path, name):
    """Add Twin's three hooks to a JSON hooks file. False if they were already there."""
    raw = tc.read_text(path, None)
    if raw is None or not raw.strip():
        data, raw = {}, None
    else:
        try:
            data = json.loads(raw)
        except ValueError:
            raise SystemExit("%s is not valid JSON; left untouched: %s" % (name, path))
        if not isinstance(data, dict):
            raise SystemExit("%s is not a JSON object; left untouched" % name)
    hooks = data.get("hooks") if isinstance(data.get("hooks"), dict) else None
    if hooks and all(any(_is_ours(e) for e in hooks.get(ev, []) if isinstance(e, dict)) for ev in EVENTS):
        return False  # already installed
    if raw is not None:
        shutil.copy2(path, path + ".twin-backup-" + time.strftime("%Y%m%d-%H%M%S"))
    info = {"had_file": raw is not None, "had_hooks": hooks is not None,
            "had_events": sorted(hooks.keys()) if hooks else [], "original": raw}
    tc.write_json(_install_info_path(agent), info)
    if hooks is None:
        hooks = {}
        data["hooks"] = hooks
    for ev, entry in _entries(agent).items():
        lst = hooks.setdefault(ev, [])
        lst[:] = [e for e in lst if not (isinstance(e, dict) and _is_ours(e))]
        lst.append(entry)
    tc.atomic_write(path, json.dumps(data, indent=2) + "\n")
    return True


def remove_hooks_file(agent, path, name):
    raw = tc.read_text(path, None)
    if raw is None:
        return False
    try:
        data = json.loads(raw)
    except ValueError:
        print("%s is not valid JSON; left untouched" % name)
        return False
    hooks = data.get("hooks") if isinstance(data, dict) else None
    if not isinstance(hooks, dict):
        return False
    info = tc.read_json(_install_info_path(agent), {}) or {}
    changed = False
    for ev in list(hooks):
        lst = hooks[ev]
        if not isinstance(lst, list):
            continue
        keep = [e for e in lst if not (isinstance(e, dict) and _is_ours(e))]
        if len(keep) != len(lst):
            changed = True
            hooks[ev] = keep
            if not keep and ev not in info.get("had_events", []):
                del hooks[ev]
    if not hooks and not info.get("had_hooks", True):
        del data["hooks"]
    if not changed:
        return False
    original = info.get("original")
    if original is not None:
        try:
            if json.loads(original) == data:
                tc.atomic_write(path, original)  # byte for byte as before
                return True
        except ValueError:
            pass
    if not data and not info.get("had_file", True):
        os.remove(path)
        return True
    tc.atomic_write(path, json.dumps(data, indent=2) + "\n")
    return True


def hooks_present(path):
    try:
        hooks = (json.loads(tc.read_text(path, "{}")) or {}).get("hooks", {})
    except (ValueError, AttributeError):
        hooks = {}
    if not isinstance(hooks, dict):
        return []
    return [ev for ev in EVENTS if any(_is_ours(e) for e in hooks.get(ev, []) if isinstance(e, dict))]


# ---------------------------------------------------------------- connect, disconnect, check


def settings_path():
    return os.path.join(tc.claude_dir(), "settings.json")


def config_path(agent):
    if agent == "claude":
        return settings_path()
    if agent == "codex":
        return codex_hooks_path()
    return opencode_plugin_path()


def connect(agent):
    """Returns (changed, message). Raises SystemExit on a file Twin will not touch."""
    if agent == "claude":
        changed = add_hooks_file("claude", settings_path(), "settings.json")
        return changed, "hooks %s %s" % ("added to" if changed else "already in", _tilde(settings_path()))
    if agent == "codex":
        tc.ensure_dir(codex_home())
        changed = add_hooks_file("codex", codex_hooks_path(), "hooks.json")
        return changed, "hooks %s %s" % ("added to" if changed else "already in", _tilde(codex_hooks_path()))
    if agent == "opencode":
        path = opencode_plugin_path()
        text = opencode_plugin()
        if tc.read_text(path, None) == text:
            return False, "plugin already at %s" % _tilde(path)
        old = tc.read_text(path, None)
        if old is not None and PLUGIN_MARK not in old:
            raise SystemExit("%s exists and is not Twin's; left untouched" % path)
        tc.ensure_dir(os.path.dirname(path))
        tc.ensure_dir(transcripts_dir("opencode"))
        tc.atomic_write(path, text)
        return True, "plugin written to %s" % _tilde(path)
    raise SystemExit("Unknown agent %r" % agent)


def disconnect(agent):
    if agent == "claude":
        return remove_hooks_file("claude", settings_path(), "settings.json")
    if agent == "codex":
        return remove_hooks_file("codex", codex_hooks_path(), "hooks.json")
    if agent == "opencode":
        path = opencode_plugin_path()
        if PLUGIN_MARK in (tc.read_text(path, "") or ""):
            os.remove(path)
            return True
    return False


def connected(agent):
    if agent == "opencode":
        return PLUGIN_MARK in (tc.read_text(opencode_plugin_path(), "") or "")
    return len(hooks_present(config_path(agent))) == 3


def after_connect_note(agent):
    """What the person must do in the agent itself, if anything."""
    if agent == "codex":
        return ("Codex runs new hooks only after you trust them: in Codex, type /hooks "
                "(or open Settings, Hooks) and trust Twin's three hooks.")
    if agent == "opencode":
        return "Restart OpenCode so it loads the plugin."
    return ""


def _tilde(path):
    h = tc.home()
    return "~" + path[len(h):] if path == h or path.startswith(h + "/") else path


# ---------------------------------------------------------------- finding past sessions (adopt and survey)


def codex_rollouts():
    return glob_rollouts(os.path.join(codex_home(), "sessions"))


def glob_rollouts(root):
    out = []
    for dirpath, _dirs, files in os.walk(root):
        for n in files:
            if n.startswith("rollout-") and n.endswith(".jsonl"):
                out.append(os.path.join(dirpath, n))
    return out


_UUID = re.compile(r"([0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})\.jsonl$")


def codex_meta(path):
    """(session_id, cwd, source) from a Codex rollout's first line."""
    sid = cwd = source = ""
    try:
        with open(path, "rb") as f:
            for i, line in enumerate(f):
                if i > 20:
                    break
                try:
                    d = json.loads(line)
                except ValueError:
                    continue
                p = d.get("payload") if isinstance(d, dict) else None
                if d.get("type") == "session_meta" and isinstance(p, dict):
                    sid = str(p.get("id") or "")
                    cwd = p.get("cwd") or ""
                    src = p.get("source")
                    source = src if isinstance(src, str) else (json.dumps(src) if src else "")
                    break
    except OSError:
        pass
    if not sid:
        m = _UUID.search(path)
        sid = m.group(1) if m else ""
    return sid, cwd, source


def codex_thread_name(sid):
    """The name Codex shows for a thread: session_index.jsonl, newest entry wins."""
    path = os.path.join(codex_home(), "session_index.jsonl")
    name = ""
    try:
        size = os.path.getsize(path)
        with open(path, "rb") as f:
            f.seek(max(0, size - 1048576))
            for line in f:
                if sid.encode() not in line:
                    continue
                try:
                    d = json.loads(line)
                except ValueError:
                    continue
                if isinstance(d, dict) and d.get("id") == sid and d.get("thread_name"):
                    name = str(d["thread_name"])
    except OSError:
        pass
    return name


# ---------------------------------------------------------------- OpenCode plugin

OPENCODE_PLUGIN = r'''// twin-opencode-plugin @@VERSION@@
// Twin gives each OpenCode chat the current record of its project and saves what the chat did.
// Written by `twin connect opencode`, removed by `twin disconnect opencode`. It never fails a chat:
// every error is swallowed. Works with OpenCode 1 (`server`) and OpenCode 2 (`setup`).
import { execFile } from "node:child_process"
import fs from "node:fs"
import path from "node:path"

const PYTHON = @@PYTHON@@
const HOOK = @@HOOK@@
const DIR = @@DIR@@
const ID = /^[A-Za-z0-9_\-]{1,128}$/
const briefed = new Map()  // session -> the record text added to its system prompt
const starting = new Map() // session -> the start in progress
const nextSource = new Map() // session -> "compact" after a compaction
const seen = new Map()     // session -> message ids already saved
const titles = new Map()   // session -> title saved
const live = new Map()     // session -> { directory, title } from OpenCode's events
const lastFlush = new Map()

function runHook(payload) {
  return new Promise((resolve) => {
    try {
      const child = execFile(PYTHON, [HOOK, "--agent", "opencode"], { timeout: 10000, maxBuffer: 4 << 20 },
        (err, stdout) => {
          if (err || !stdout || !stdout.trim()) return resolve(null)
          try { resolve(JSON.parse(stdout)) } catch { resolve(null) }
        })
      child.on("error", () => resolve(null))
      child.stdin.on("error", () => {})
      child.stdin.end(JSON.stringify(payload))
    } catch { resolve(null) }
  })
}

const file = (sid) => path.join(DIR, sid + ".jsonl")

async function start(sid, directory, toast) {
  const source = nextSource.get(sid) || (fs.existsSync(file(sid)) ? "resume" : "startup")
  nextSource.delete(sid)
  const out = await runHook({ hook_event_name: "SessionStart", session_id: sid, cwd: directory,
                              transcript_path: file(sid), source })
  const text = (out && out.hookSpecificOutput && out.hookSpecificOutput.additionalContext) || ""
  briefed.set(sid, text)
  if (out && out.systemMessage && toast) { try { await toast(out.systemMessage) } catch {} }
  return text
}

function briefing(sid, directory, toast) {
  if (!ID.test(sid)) return Promise.resolve("")
  if (briefed.has(sid)) return Promise.resolve(briefed.get(sid))
  if (!starting.has(sid)) {
    starting.set(sid, start(sid, directory, toast).catch(() => "").finally(() => starting.delete(sid)))
  }
  return starting.get(sid)
}

function compacted(sid) {
  briefed.delete(sid)
  nextSource.set(sid, "compact")
}

// ---- saving the conversation, in the same line shape as a Claude Code transcript

const iso = (ms) => new Date(typeof ms === "number" && ms > 0 ? ms : Date.now()).toISOString()
const PATCH = /^\*\*\* (?:Update|Add|Delete) File: (.+?)\s*$/gm

function toolUse(name, input) {
  const n = String(name || "tool").toLowerCase()
  const i = input && typeof input === "object" ? input : {}
  const target = i.filePath || i.file_path || i.path
  if ((n === "edit" || n === "write" || n === "multiedit") && target) {
    return [{ type: "tool_use", name: "Edit", input: { file_path: String(target) } }]
  }
  if (n === "patch" || n === "apply_patch") {
    const text = String(i.patchText || i.patch || i.input || "")
    const files = [...text.matchAll(PATCH)].map((m) => m[1])
    if (files.length) return files.map((f) => ({ type: "tool_use", name: "Edit", input: { file_path: f } }))
  }
  if ((n === "bash" || n === "shell") && (i.command || i.cmd)) {
    return [{ type: "tool_use", name: "Bash", input: { command: String(i.command || i.cmd) } }]
  }
  return [{ type: "tool_use", name: n, input: {} }]
}

// OpenCode 1: [{ info: { id, role, time }, parts: [...] }]
function fromV1(list) {
  const out = []
  for (const m of list || []) {
    const info = (m && m.info) || {}
    const parts = (m && m.parts) || []
    if (!info.id) continue
    if (info.role === "user") {
      const content = parts.filter((p) => p && p.type === "text" && !p.synthetic && !p.ignored && p.text)
        .map((p) => ({ type: "text", text: p.text }))
      if (content.length) out.push({ id: info.id, role: "user", at: info.time && info.time.created, content })
    } else if (info.role === "assistant") {
      if (!(info.time && info.time.completed)) continue // still writing: saved next time
      const content = []
      for (const p of parts) {
        if (p && p.type === "text" && p.text && !p.synthetic) content.push({ type: "text", text: p.text })
        else if (p && p.type === "tool") content.push(...toolUse(p.tool, p.state && p.state.input))
      }
      out.push({ id: info.id, role: "assistant", at: info.time.completed, content })
    }
  }
  return out
}

// OpenCode 2: [{ type: "user", id, time, text } | { type: "assistant", id, time, content: [...] } | ...]
function fromV2(list) {
  const out = []
  for (const m of list || []) {
    if (!m || !m.id) continue
    if (m.type === "user" && m.text) {
      out.push({ id: m.id, role: "user", at: m.time && m.time.created, content: [{ type: "text", text: m.text }] })
    } else if (m.type === "assistant") {
      if (!(m.time && m.time.completed)) continue
      const content = []
      for (const c of m.content || []) {
        if (c && c.type === "text" && c.text) content.push({ type: "text", text: c.text })
        else if (c && c.type === "tool") content.push(...toolUse(c.name, c.state && c.state.input))
      }
      out.push({ id: m.id, role: "assistant", at: m.time.completed, content })
    }
  }
  return out
}

function known(sid) {
  if (seen.has(sid)) return seen.get(sid)
  const ids = new Set()
  try {
    for (const line of fs.readFileSync(file(sid), "utf8").split("\n")) {
      if (!line) continue
      try {
        const d = JSON.parse(line)
        if (d.uuid) ids.add(d.uuid)
        if (d.type === "custom-title") titles.set(sid, d.customTitle)
      } catch {}
    }
  } catch {}
  seen.set(sid, ids)
  return ids
}

function save(sid, directory, messages, title) {
  const ids = known(sid)
  const lines = []
  if (title && !/^new session/i.test(title) && titles.get(sid) !== title) {
    lines.push({ type: "custom-title", customTitle: title })
    titles.set(sid, title)
  }
  for (const m of messages) {
    if (ids.has(m.id) || !m.content.length) continue
    lines.push({ type: m.role, uuid: m.id, sessionId: sid, timestamp: iso(m.at), cwd: directory,
                 message: { role: m.role, content: m.content } })
  }
  if (!lines.length) return false
  fs.mkdirSync(DIR, { recursive: true, mode: 0o700 })
  fs.appendFileSync(file(sid), lines.map((l) => JSON.stringify(l)).join("\n") + "\n", { mode: 0o600 })
  for (const l of lines) if (l.uuid) ids.add(l.uuid)
  return true
}

async function flush(sid, directory, messages, title) {
  if (!ID.test(sid)) return
  const now = Date.now()
  if (now - (lastFlush.get(sid) || 0) < 2000) return
  lastFlush.set(sid, now)
  if (!briefed.has(sid) && !fs.existsSync(file(sid))) await briefing(sid, directory, null) // start before stop
  save(sid, directory, messages, title)
  await runHook({ hook_event_name: "Stop", session_id: sid, cwd: directory, transcript_path: file(sid) })
}

// ---- OpenCode 1

async function server(ctx) {
  const home = (ctx && ctx.directory) || process.cwd()
  const toast = async (message) => {
    const tui = ctx && ctx.client && ctx.client.tui
    if (tui && tui.showToast) await tui.showToast({ body: { message, variant: "info", duration: 6000 } })
  }
  const where = (sid) => (live.get(sid) || {}).directory || home
  return {
    "experimental.chat.system.transform": async (input, output) => {
      try {
        const sid = input && input.sessionID
        if (!sid || !output || !Array.isArray(output.system)) return
        const text = await briefing(sid, where(sid), toast)
        if (text) output.system.push(text)
      } catch {}
    },
    event: async ({ event }) => {
      try {
        const p = (event && event.properties) || {}
        const sid = p.sessionID || (p.info && p.info.id)
        if (!sid) return
        if (p.info && p.info.directory) live.set(sid, { ...(live.get(sid) || {}), directory: p.info.directory })
        if (p.info && p.info.title) live.set(sid, { ...(live.get(sid) || {}), title: p.info.title })
        const idle = event.type === "session.idle" || (event.type === "session.status" && p.status && p.status.type === "idle")
        if (idle) {
          const res = await ctx.client.session.messages({ path: { id: sid } })
          const list = Array.isArray(res) ? res : res && res.data
          await flush(sid, where(sid), fromV1(list), (live.get(sid) || {}).title)
        } else if (event.type === "session.compacted") {
          compacted(sid)
        } else if (event.type === "session.deleted") {
          await runHook({ hook_event_name: "SessionEnd", session_id: sid, cwd: where(sid), reason: "deleted" })
        }
      } catch {}
    },
  }
}

// ---- OpenCode 2

async function setup(ctx) {
  const home = (ctx && ctx.location && ctx.location.directory) || process.cwd()
  const session = ctx && ctx.session
  if (!session || !session.hook) return
  try {
    await session.hook("context", async (ev) => {
      try {
        const sid = ev && ev.sessionID
        if (!sid || !Array.isArray(ev.system)) return
        const text = await briefing(sid, home, null)
        if (text) ev.system.push({ type: "text", text })
      } catch {}
    })
  } catch {}
  try {
    await session.hook("compaction", (ev) => { try { if (ev && ev.sessionID) compacted(ev.sessionID) } catch {} })
  } catch {}
  try {
    await session.hook("experimental.idle", (ev) => {
      try {
        const sid = ev && ev.sessionID
        if (!sid) return
        setTimeout(async () => {
          try {
            const list = await session.context({ sessionID: sid })
            let title, directory = home
            try {
              const info = await session.get({ sessionID: sid })
              title = info && info.title
              directory = (info && info.location && info.location.directory) || home
            } catch {}
            await flush(sid, directory, fromV2(Array.isArray(list) ? list : list && list.data), title)
          } catch {}
        }, 0)
      } catch {}
    })
  } catch {}
}

export default { id: "twin", server, setup }
'''


def opencode_plugin():
    return OPENCODE_PLUGIN.replace("@@PYTHON@@", json.dumps(sys.executable)).replace(
        "@@HOOK@@", json.dumps(os.path.join(tc.twin_home(), "twin_hook.py"))).replace(
        "@@DIR@@", json.dumps(transcripts_dir("opencode"))).replace("@@VERSION@@", tc.VERSION)
