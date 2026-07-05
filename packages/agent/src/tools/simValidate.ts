/** sim_validate — static AST check + 10-step dry run. Cheap; use before every sim_run. */

import { Type } from "typebox";
import { runtimeClient } from "../runtimeClient.js";

export const simValidateTool = {
  name: "sim_validate",
  label: "Sim Validate",
  description:
    "Cheap pre-flight for a physpi_sdk simulation script: static AST whitelist check, " +
    "then a 10-step low-res dry run (no video). Returns errors with hints, or a " +
    "scene_summary (entities/cameras/dt/gravity) to verify the scene was built as intended. " +
    "ALWAYS run this before sim_run — it is free and catches most mistakes in seconds.",
  parameters: Type.Object({
    code: Type.String({
      description: "Full python source. Must call pp.run(build, duration_s=...) and pp.track() every entity.",
    }),
  }),
  async execute(_id: string, params: { code: string }) {
    const result = await runtimeClient.invoke(["validate", "-"], {
      stdin: params.code,
      timeoutMs: 300_000,
    });
    return {
      content: [{ type: "text" as const, text: JSON.stringify(result, null, 1) }],
      details: result,
      isError: !result.ok && (result as { kind?: string }).kind === "infra_error",
    };
  },
};
