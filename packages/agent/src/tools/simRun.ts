/** sim_run — full simulation + render. Budget-gated by the attempt ledger. */

import { mkdtempSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { randomUUID } from "node:crypto";
import { ledger } from "../loop/attemptLedger.js";
import { runtimeClient } from "../runtimeClient.js";
import { simRunInputSchema } from "../generated/toolSchemas.js";

export const simRunTool = {
  name: "sim_run",
  label: "Sim Run",
  description:
    "Run the full simulation and render video (minutes). Produces a run_id with " +
    "video + state trace + manifest under runs/. Counts against the RUN budget " +
    "(check remaining budget in the result). Use quality='draft' for intermediate " +
    "iterations, 'final' only for the deliverable. After every sim_run you MUST " +
    "inspect: video_probe at least 3 frames AND trace_query key states.",
  parameters: simRunInputSchema,
  async execute(
    _id: string,
    params: {
      code: string;
      duration_s: number;
      seed?: number;
      render?: { width?: number; height?: number; fps?: number; quality?: "draft" | "final" };
      label?: string;
      run_id?: string;
    },
  ) {
    if (ledger.remaining <= 0) {
      const out = {
        ok: false,
        error: {
          code: "BUDGET_EXHAUSTED",
          message: `RUN budget exhausted (${ledger.used}/${ledger.maxRuns}).`,
          hint:
            "Stop iterating. Deliver the best run so far with an honest gap statement " +
            "(see self-evaluation skill delivery protocol).",
        },
      };
      return {
        content: [{ type: "text" as const, text: JSON.stringify(out, null, 1) }],
        details: out,
        isError: true,
      };
    }

    const job = {
      schema_version: "0.1",
      job_id: randomUUID(),
      kind: "code",
      code: params.code,
      duration_s: params.duration_s,
      ...(params.seed !== undefined ? { seed: params.seed } : {}),
      render: { width: 1280, height: 720, fps: 30, quality: "final", ...(params.render ?? {}) },
      ...(params.label ? { label: params.label } : {}),
      ...(params.run_id ? { run_id: params.run_id } : {}),
    };
    const dir = mkdtempSync(join(tmpdir(), "physpi-job-"));
    const jobPath = join(dir, "job.json");
    writeFileSync(jobPath, JSON.stringify(job));

    const wallBudgetMs = 15 * 60_000;
    const result = await runtimeClient.invoke(["exec", jobPath], { timeoutMs: wallBudgetMs });

    if (result.ok && (result as { run_id?: string }).run_id) {
      const summary = (result as { summary?: Record<string, unknown> }).summary ?? {};
      ledger.record({
        label: params.label,
        runId: (result as { run_id?: string }).run_id,
        status: String(summary.status ?? "unknown"),
        wallTimeS: Number(summary.wall_time_s ?? 0),
        warnings: (summary.warnings as string[]) ?? [],
      });
    }
    const payload = {
      ...result,
      budget: { runs_used: ledger.used, runs_remaining: ledger.remaining },
    };
    return {
      content: [{ type: "text" as const, text: JSON.stringify(payload, null, 1) }],
      details: payload,
      isError: !result.ok,
    };
  },
};
