/** video_probe — extract frames so the agent actually LOOKS at its render. */

import { readFileSync } from "node:fs";
import { Type } from "typebox";
import { StringEnum } from "@earendil-works/pi-ai";
import { runtimeClient } from "../runtimeClient.js";

interface FrameRef {
  t: number;
  path: string;
}

export const videoProbeTool = {
  name: "video_probe",
  label: "Video Probe",
  description:
    "Extract frames from a run's video and return them as images. Mandatory after every " +
    "sim_run: probe at least 3 frames — composition/exposure/framing problems are invisible " +
    "in the trace. strategy 'uniform' spreads frames over the video; 'keyevents' samples " +
    "where trace events cluster; or pass explicit at_seconds.",
  parameters: Type.Object({
    run_id: Type.String(),
    at_seconds: Type.Optional(Type.Array(Type.Number(), { maxItems: 8 })),
    strategy: Type.Optional(StringEnum(["uniform", "keyevents"] as const)),
    count: Type.Optional(Type.Integer({ minimum: 1, maximum: 8 })),
  }),
  async execute(
    _id: string,
    params: { run_id: string; at_seconds?: number[]; strategy?: string; count?: number },
  ) {
    const args = ["probe", params.run_id];
    if (params.at_seconds?.length) args.push("--at", params.at_seconds.join(","));
    if (params.strategy) args.push("--strategy", params.strategy);
    if (params.count) args.push("--count", String(params.count));

    const result = await runtimeClient.invoke(args, { timeoutMs: 120_000 });
    if (!result.ok) {
      return {
        content: [{ type: "text" as const, text: JSON.stringify(result, null, 1) }],
        details: result,
        isError: true,
      };
    }
    const frames = (result.frames as FrameRef[]) ?? [];
    const content: Array<
      { type: "text"; text: string } | { type: "image"; data: string; mimeType: string }
    > = [
      {
        type: "text",
        text: `frames at t = ${frames.map((f) => f.t.toFixed(2)).join(", ")} s (video timeline)`,
      },
    ];
    for (const f of frames) {
      try {
        content.push({
          type: "image",
          data: readFileSync(f.path).toString("base64"),
          mimeType: "image/png",
        });
      } catch (e) {
        content.push({ type: "text", text: `frame t=${f.t}: failed to read ${f.path}: ${e}` });
      }
    }
    return { content, details: { frames } };
  },
};
