/**
 * attemptLedger — budget accounting + context injection (docs/01 §3.9, §6).
 *
 * Not an agent loop: pi owns the loop. This just remembers what was tried,
 * enforces the RUN budget, and injects a one-line-per-attempt summary so the
 * model still knows its own history after compaction.
 */

import { appendFileSync, mkdirSync } from "node:fs";
import { join } from "node:path";
import { repoRoot } from "../runtimeClient.js";

export interface AttemptRecord {
  attempt: number;
  label?: string;
  runId?: string;
  status?: string;
  wallTimeS?: number;
  warnings?: string[];
  at: string;
}

const MAX_RUNS_DEFAULT = 5;

export class AttemptLedger {
  attempts: AttemptRecord[] = [];

  get maxRuns(): number {
    const env = Number(process.env.PHYSPI_MAX_RUNS);
    return Number.isFinite(env) && env > 0 ? env : MAX_RUNS_DEFAULT;
  }

  get used(): number {
    return this.attempts.length;
  }

  get remaining(): number {
    return Math.max(0, this.maxRuns - this.used);
  }

  record(rec: Omit<AttemptRecord, "attempt" | "at">): AttemptRecord {
    const full: AttemptRecord = {
      ...rec,
      attempt: this.used + 1,
      at: new Date().toISOString(),
    };
    this.attempts.push(full);
    try {
      const dir = join(repoRoot(), "runs");
      mkdirSync(dir, { recursive: true });
      appendFileSync(join(dir, "_ledger.jsonl"), JSON.stringify(full) + "\n");
    } catch {
      /* ledger file is best-effort; in-memory state is authoritative */
    }
    return full;
  }

  /** one line per attempt, injected into context after compaction-prone turns */
  summaryLines(): string[] {
    return this.attempts.map((a) => {
      const bits = [
        `attempt#${a.attempt}`,
        a.label ? `label=${a.label}` : null,
        a.runId ? `run=${a.runId}` : null,
        a.status ? `status=${a.status}` : null,
        a.warnings?.length ? `warnings=${a.warnings.length}` : null,
      ].filter(Boolean);
      return bits.join(" ");
    });
  }

  restore(records: AttemptRecord[]): void {
    this.attempts = [...records].sort((a, b) => a.attempt - b.attempt);
  }
}

export const ledger = new AttemptLedger();
