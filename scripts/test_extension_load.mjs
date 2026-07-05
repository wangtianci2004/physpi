#!/usr/bin/env node
/**
 * Extension load self-test: loads packages/agent/src/index.ts through jiti
 * (the same loader pi uses) with a mock ExtensionAPI, and asserts the four
 * tools + command + hooks register. No model call, no pi session needed.
 *
 * Run:  node scripts/test_extension_load.mjs
 */

import { createRequire } from "node:module";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { existsSync } from "node:fs";

const root = join(dirname(fileURLToPath(import.meta.url)), "..");

// resolve pi's own module tree so typebox / pi-ai aliases match what pi provides
const req = createRequire(import.meta.url);
let piDir = null;
for (const candidate of [
  process.env.PI_HOME,
  join(process.env.HOME ?? "", ".nvm/versions/node", process.version, "lib/node_modules/@earendil-works/pi-coding-agent"),
]) {
  if (candidate && existsSync(candidate)) {
    piDir = candidate;
    break;
  }
}
if (!piDir) {
  console.error("SKIP: pi-coding-agent installation not found (set PI_HOME)");
  process.exit(0);
}
const piReq = createRequire(join(piDir, "package.json"));
const jitiPath = piReq.resolve("jiti");
const { createJiti } = await import(jitiPath);

const jiti = createJiti(import.meta.url, {
  alias: {
    typebox: piReq.resolve("typebox"),
    // pi-ai has exports-only package.json; alias the concrete entry file
    "@earendil-works/pi-ai": join(piDir, "node_modules/@earendil-works/pi-ai/dist/index.js"),
  },
});

const mod = await jiti.import(join(root, "packages/agent/src/index.ts"));
const factory = mod.default;

const tools = [];
const commands = {};
const events = {};
const mockPi = {
  registerTool: (t) => tools.push(t),
  registerCommand: (name, def) => (commands[name] = def),
  on: (event, handler) => (events[event] = handler),
  appendEntry: () => {},
  sendUserMessage: () => {},
};

factory(mockPi);

const toolNames = tools.map((t) => t.name).sort();
const expected = ["sim_run", "sim_validate", "trace_query", "video_probe"];
const missing = expected.filter((n) => !toolNames.includes(n));

let failed = false;
if (missing.length) {
  console.error(`FAIL: missing tools: ${missing.join(", ")}`);
  failed = true;
}
if (!commands.physpi) {
  console.error("FAIL: /physpi command not registered");
  failed = true;
}
for (const ev of ["session_start", "tool_result", "before_agent_start"]) {
  if (!events[ev]) {
    console.error(`FAIL: no handler for ${ev}`);
    failed = true;
  }
}
for (const t of tools) {
  if (!t.description || !t.parameters || typeof t.execute !== "function") {
    console.error(`FAIL: tool ${t.name} incomplete`);
    failed = true;
  }
}

// system appendix must inject
const res = await events.before_agent_start({ prompt: "x", systemPrompt: "BASE" });
if (!res?.systemPrompt?.includes("PhysPi")) {
  console.error("FAIL: system appendix not injected");
  failed = true;
}

if (failed) process.exit(1);
console.log(`extension load ok: tools=[${toolNames.join(", ")}], /physpi command, hooks wired`);
