/** trace_query — the agent's ground-truth eye into simulation state. */

import { Type } from "typebox";
import { runtimeClient } from "../runtimeClient.js";

export const traceQueryTool = {
  name: "trace_query",
  label: "Trace Query",
  description:
    "Query a run's state trace (ground truth — trust it over your impression of the video). " +
    'Structured DSL, pass as `query`. Kinds: {"kind":"final_pose","entity":"ball"} | ' +
    '{"kind":"pose_at","entity":"ball","t":2.0} | ' +
    '{"kind":"min_distance","entity":"ball","entity_b":"cup"} (also max_distance) | ' +
    '{"kind":"contact_events","entity":"domino_*","entity_b":"domino_*"} | ' +
    '{"kind":"aggregate","metric":"max_speed"} (metrics from physics_log) | ' +
    '{"kind":"displacement","entity":"*"} | ' +
    '{"kind":"inside_region_span","entity":"ball","region":{"type":"sphere","center":[0,0,0.1],"radius":0.2}} | ' +
    '{"kind":"sql","sql":"SELECT ... FROM states"} (read-only DuckDB; tables: states, events). ' +
    "Entity names support globs. Results are capped at 50 rows — refine instead of dumping.",
  parameters: Type.Object({
    run_id: Type.String(),
    query: Type.Any({ description: "TraceQuery JSON object (see tool description for kinds)." }),
  }),
  async execute(_id: string, params: { run_id: string; query: unknown }) {
    const result = await runtimeClient.invoke(
      ["query", params.run_id, "--query", JSON.stringify(params.query)],
      { timeoutMs: 60_000 },
    );
    return {
      content: [{ type: "text" as const, text: JSON.stringify(result, null, 1) }],
      details: result,
      isError: !result.ok,
    };
  },
};
