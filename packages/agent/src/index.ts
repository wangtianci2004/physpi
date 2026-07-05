/**
 * @physpi/agent — pi extension entry point.
 *
 * Registers the simulation tools (sim_validate / sim_run / trace_query /
 * video_probe), the /physpi command, the attempt ledger hooks, and injects
 * the domain system-prompt appendix. The agent LOOP itself is pi's; the
 * behavior protocol lives in skills/ (docs/01 §2).
 */

import { existsSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { dirname } from "node:path";
import { fileURLToPath } from "node:url";

import { ledger, type AttemptRecord } from "./loop/attemptLedger.js";
import { repoRoot, runtimeClient } from "./runtimeClient.js";
import { simRunTool } from "./tools/simRun.js";
import { simValidateTool } from "./tools/simValidate.js";
import { traceQueryTool } from "./tools/traceQuery.js";
import { videoProbeTool } from "./tools/videoProbe.js";

const LEDGER_ENTRY = "physpi-attempt";

function systemAppendix(): string {
  const p = join(dirname(fileURLToPath(import.meta.url)), "..", "prompts", "system-appendix.md");
  try {
    return readFileSync(p, "utf-8");
  } catch {
    return "";
  }
}

// eslint-disable-next-line @typescript-eslint/no-explicit-any
export default function (pi: any) {
  // ---- tools -------------------------------------------------------------
  for (const tool of [simValidateTool, simRunTool, traceQueryTool, videoProbeTool]) {
    pi.registerTool(tool);
  }

  // ---- ledger persistence (survives /reload and resumes) ------------------
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  pi.on("session_start", async (_event: any, ctx: any) => {
    const records: AttemptRecord[] = [];
    for (const entry of ctx.sessionManager.getEntries()) {
      if (entry.type === "custom" && entry.customType === LEDGER_ENTRY && entry.data) {
        records.push(entry.data as AttemptRecord);
      }
    }
    if (records.length) ledger.restore(records);
    if (ctx.hasUI) {
      ctx.ui.setStatus(
        "physpi",
        `physpi ready · runs ${ledger.used}/${ledger.maxRuns}`,
      );
    }
  });

  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  pi.on("tool_result", async (event: any, ctx: any) => {
    if (event.toolName !== "sim_run") return;
    const last = ledger.attempts[ledger.attempts.length - 1];
    if (last && !event.isError) {
      pi.appendEntry(LEDGER_ENTRY, last);
    }
    if (ctx.hasUI) {
      ctx.ui.setStatus("physpi", `physpi · runs ${ledger.used}/${ledger.maxRuns}`);
    }
  });

  // ---- context engineering: appendix + attempt history --------------------
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  pi.on("before_agent_start", async (event: any) => {
    const appendix = systemAppendix();
    const parts: string[] = [];
    if (appendix) parts.push(appendix);
    if (ledger.used > 0) {
      parts.push(
        [
          `## PhysPi attempt ledger (this session)`,
          ...ledger.summaryLines(),
          `budget: ${ledger.used}/${ledger.maxRuns} full RUNs used, ${ledger.remaining} remaining. ` +
            `sim_validate is free — use it liberally.`,
        ].join("\n"),
      );
    }
    if (!parts.length) return;
    return { systemPrompt: `${event.systemPrompt}\n\n${parts.join("\n\n")}` };
  });

  // ---- human commands ------------------------------------------------------
  pi.registerCommand("physpi", {
    description: "PhysPi helpers: /physpi runs | budget | open <run_id>",
    // eslint-disable-next-line @typescript-eslint/no-explicit-any
    handler: async (args: string, ctx: any) => {
      const [sub, ...rest] = (args ?? "").trim().split(/\s+/);
      if (sub === "budget") {
        ctx.ui.notify(
          `RUN budget: ${ledger.used}/${ledger.maxRuns} used, ${ledger.remaining} remaining`,
          "info",
        );
        return;
      }
      if (sub === "open") {
        const runId = rest[0];
        if (!runId) {
          ctx.ui.notify("usage: /physpi open <run_id>", "warning");
          return;
        }
        const video = join(repoRoot(), "runs", runId, "video", "main.mp4");
        const report = join(repoRoot(), "runs", runId, "manifest.json");
        ctx.ui.notify(
          existsSync(video) ? `video: ${video}\nmanifest: ${report}` : `no video; manifest: ${report}`,
          "info",
        );
        return;
      }
      // default: list recent runs
      const result = await runtimeClient.invoke(["runs", "--limit", "10"], {
        timeoutMs: 30_000,
      });
      if (!result.ok) {
        ctx.ui.notify(`failed to list runs: ${result.error?.message}`, "error");
        return;
      }
      const runs = (result.runs as Array<Record<string, unknown>>) ?? [];
      const lines = runs.length
        ? runs.map(
            (r) =>
              `${r.run_id}  ${r.status}${r.label ? `  ${r.label}` : ""}${
                r.wall_time_s ? `  ${r.wall_time_s}s` : ""
              }`,
          )
        : ["(no runs yet)"];
      ctx.ui.notify(lines.join("\n"), "info");
    },
  });
}
