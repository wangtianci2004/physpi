#!/usr/bin/env node
/**
 * Launch pi with context files restricted to THIS project root.
 *
 * pi's context discovery walks every ancestor directory up to `/` and has no
 * CLI/settings switch for "current directory only" (verified against pi
 * 0.80.3 and upstream main: dist/core/resource-loader.js
 * loadProjectContextFiles). The SDK-level `agentsFilesOverride` hook is not
 * reachable from the `pi` binary, so this launcher patches the loader's
 * `getAgentsFiles()` — the single accessor both the [Context] startup banner
 * (modes/interactive/interactive-mode.js) and the system-prompt builder
 * (core/agent-session.js) go through — to drop entries outside the project
 * root, then hands off to pi's own CLI entry unchanged.
 *
 * ESM module caching guarantees pi's cli.js sees the patched class. If a pi
 * update breaks this, scripts/pi.sh's flag-based fallback still works:
 *   pi -nc --append-system-prompt AGENTS.md
 */
import { accessSync, constants, realpathSync } from "node:fs";
import { delimiter, dirname, join, resolve } from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";

const projectRoot = resolve(dirname(fileURLToPath(import.meta.url)), "..");

// Locate the `pi` binary on the PATH we were launched with — this is the same
// shell environment where `pi` already works, so no login-subshell dance (which
// can reset PATH under conda/nvm and lose `pi`).
function findPiBin() {
  const exts = process.platform === "win32" ? [".cmd", ".exe", ""] : [""];
  for (const dir of (process.env.PATH || "").split(delimiter)) {
    if (!dir) continue;
    for (const ext of exts) {
      const candidate = join(dir, `pi${ext}`);
      try {
        accessSync(candidate, constants.X_OK);
        return candidate;
      } catch {
        /* keep scanning */
      }
    }
  }
  return null;
}

const piBin = findPiBin();
if (!piBin) {
  console.error("pi-local: `pi` not found on PATH");
  process.exit(1);
}
const pkgRoot = resolve(dirname(realpathSync(piBin)), ".."); // <pkg>/dist/cli.js -> <pkg>

const { DefaultResourceLoader } = await import(
  pathToFileURL(join(pkgRoot, "dist/core/resource-loader.js"))
);
const origGetAgentsFiles = DefaultResourceLoader.prototype.getAgentsFiles;
DefaultResourceLoader.prototype.getAgentsFiles = function () {
  const { agentsFiles } = origGetAgentsFiles.call(this);
  return { agentsFiles: agentsFiles.filter((f) => dirname(resolve(f.path)) === projectRoot) };
};

await import(pathToFileURL(join(pkgRoot, "dist/cli.js"))); // runs main(process.argv.slice(2))
