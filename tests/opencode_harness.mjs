// Loads Twin's OpenCode plugin the way OpenCode 1 and OpenCode 2 do, with stand-ins for OpenCode itself.
// Usage: node opencode_harness.mjs <plugin.mjs> <version 1|2> <cwd> <session id>
import { pathToFileURL } from "node:url"

const [pluginPath, version, cwd, sid] = process.argv.slice(2)
const plugin = (await import(pathToFileURL(pluginPath).href)).default
const result = { id: plugin.id, system: [], toasts: [] }
const t0 = Date.parse(new Date().toISOString().slice(0, 10) + "T13:05:00Z")
const sleep = (ms) => new Promise((r) => setTimeout(r, ms))

if (version === "1") {
  const messages = [
    { info: { id: "msg_1", role: "user", time: { created: t0 } },
      parts: [{ type: "text", text: "Please move the tax check ahead of the request." },
              { type: "text", text: "SYNTHETIC SHOULD NOT APPEAR", synthetic: true }] },
    { info: { id: "msg_2", role: "assistant", time: { created: t0 + 1000, completed: t0 + 60000 } },
      parts: [{ type: "reasoning", text: "PRIVATE THOUGHTS" },
              { type: "tool", tool: "edit", state: { status: "completed", input: { filePath: cwd + "/checkout/tax.py" }, output: "TOOL OUTPUT SHOULD NOT APPEAR" } },
              { type: "tool", tool: "bash", state: { status: "completed", input: { command: "pytest -q" }, output: "TOOL OUTPUT SHOULD NOT APPEAR" } },
              { type: "text", text: "Moved the tax check. Tax applies per region because finance reports by region." }] },
    { info: { id: "msg_3", role: "assistant", time: { created: t0 + 70000 } }, parts: [{ type: "text", text: "STILL WRITING" }] },
  ]
  const ctx = {
    directory: cwd,
    client: {
      session: { messages: async ({ path }) => ({ data: path.id === sid ? messages : [] }) },
      tui: { showToast: async ({ body }) => { result.toasts.push(body.message) } },
    },
  }
  const hooks = await plugin.server(ctx)
  const output = { system: ["base prompt"] }
  await hooks["experimental.chat.system.transform"]({ sessionID: sid }, output)
  await hooks["experimental.chat.system.transform"]({ sessionID: sid }, { system: [] }) // second request: no second start
  result.system = output.system
  await hooks.event({ event: { type: "session.updated", properties: { sessionID: sid, info: { id: sid, directory: cwd, title: "Tax check order" } } } })
  await hooks.event({ event: { type: "session.status", properties: { sessionID: sid, status: { type: "idle" } } } })
  await hooks.event({ event: { type: "session.idle", properties: { sessionID: sid } } }) // the same idle twice: saved once
} else {
  const registered = {}
  const list = [
    { type: "user", id: "m1", time: { created: t0 }, text: "Please move the tax check ahead of the request." },
    { type: "assistant", id: "m2", time: { created: t0 + 1000, completed: t0 + 60000 }, content: [
      { type: "reasoning", text: "PRIVATE THOUGHTS" },
      { type: "tool", id: "t1", name: "apply_patch", state: { status: "completed", input: { patchText: "*** Begin Patch\n*** Update File: " + cwd + "/checkout/tax.py\n@@\n-a\n+b\n*** End Patch" }, content: [{ type: "text", text: "TOOL OUTPUT SHOULD NOT APPEAR" }] } },
      { type: "text", text: "Moved the tax check. Tax applies per region because finance reports by region." }] },
    { type: "compaction", id: "m3" },
  ]
  const ctx = {
    location: { directory: cwd },
    session: {
      hook: async (name, fn) => { registered[name] = fn; return { dispose: async () => {} } },
      context: async ({ sessionID }) => (sessionID === sid ? list : []),
      get: async ({ sessionID }) => ({ id: sessionID, title: "Tax check order", location: { directory: cwd } }),
    },
  }
  await plugin.setup(ctx)
  result.hooks = Object.keys(registered).sort()
  const ev = { sessionID: sid, system: [{ type: "text", text: "base prompt" }] }
  await registered.context(ev)
  result.system = ev.system.map((p) => p.text)
  await registered["experimental.idle"]({ sessionID: sid, background: [] })
  await sleep(1500)
  registered.compaction({ sessionID: sid })
  const after = { sessionID: sid, system: [] }
  await registered.context(after)
  result.afterCompaction = after.system.length
}
console.log(JSON.stringify(result))
