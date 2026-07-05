/**
 * RuntimeClient — transport abstraction over the simulation runtime (ADR-003).
 *
 * v0: SubprocessTransport shelling out to `physpi-runtime` (file-is-API).
 * v1 (M4): HttpTransport with identical semantics; tools never change.
 */

import { execFile } from "node:child_process";
import { existsSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

export interface ToolError {
  code: string;
  message: string;
  hint?: string;
}

export interface RuntimeResult {
  ok: boolean;
  [key: string]: unknown;
  error?: ToolError;
}

/** repo root = packages/agent/src/../../.. */
export function repoRoot(): string {
  return join(dirname(fileURLToPath(import.meta.url)), "..", "..", "..");
}

function runtimeCommand(): { cmd: string; baseArgs: string[] } {
  const override = process.env.PHYSPI_RUNTIME_CMD;
  if (override) {
    const parts = override.split(/\s+/);
    return { cmd: parts[0], baseArgs: parts.slice(1) };
  }
  const venvBin = join(repoRoot(), ".venv", "bin", "physpi-runtime");
  if (existsSync(venvBin)) {
    return { cmd: venvBin, baseArgs: [] };
  }
  return { cmd: "uv", baseArgs: ["run", "--project", repoRoot(), "physpi-runtime"] };
}

export interface RuntimeClient {
  invoke(args: string[], opts?: { stdin?: string; timeoutMs?: number }): Promise<RuntimeResult>;
}

export class SubprocessRuntimeClient implements RuntimeClient {
  async invoke(
    args: string[],
    opts: { stdin?: string; timeoutMs?: number } = {},
  ): Promise<RuntimeResult> {
    const { cmd, baseArgs } = runtimeCommand();
    const timeoutMs = opts.timeoutMs ?? 300_000;

    return new Promise((resolve) => {
      const child = execFile(
        cmd,
        [...baseArgs, ...args],
        {
          cwd: repoRoot(),
          timeout: timeoutMs,
          maxBuffer: 32 * 1024 * 1024,
          env: { ...process.env },
        },
        (err, stdout, stderr) => {
          const parsed = lastJsonLine(stdout);
          if (parsed) {
            resolve(parsed as RuntimeResult);
            return;
          }
          // no JSON at all -> infrastructure-level failure (agent should not "fix" this)
          resolve({
            ok: false,
            error: {
              code: err && (err as NodeJS.ErrnoException).killed ? "RUNTIME_TIMEOUT" : "RUNTIME_UNAVAILABLE",
              message:
                err?.message?.slice(0, 400) ??
                "physpi-runtime produced no JSON result",
              hint:
                "platform problem, not a physics problem — do NOT patch the sim code for this. " +
                "Check that `uv sync` completed and `physpi-runtime` runs, then retry. " +
                (stderr ? `stderr tail: ${stderr.slice(-400)}` : ""),
            },
          });
        },
      );
      if (opts.stdin !== undefined && child.stdin) {
        child.stdin.write(opts.stdin);
        child.stdin.end();
      }
    });
  }
}

function lastJsonLine(stdout: string): unknown | null {
  const lines = stdout.trim().split("\n").reverse();
  for (const line of lines) {
    const t = line.trim();
    if (!t.startsWith("{")) continue;
    try {
      return JSON.parse(t);
    } catch {
      /* keep scanning */
    }
  }
  return null;
}

export const runtimeClient: RuntimeClient = new SubprocessRuntimeClient();
