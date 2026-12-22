import { appendFileSync, mkdirSync } from "node:fs";
import { fileURLToPath } from "node:url";

const root = new URL("../outputs/", import.meta.url);
const run = process.env.PI_VOICE_TRACE;
const file = run && /^[a-zA-Z0-9_-]{1,48}$/.test(run)
  ? fileURLToPath(new URL(`voice-${run}.jsonl`, root)) : undefined;

export const traceEnabled = file !== undefined;

export function beginTrace() {
  if (!file) return;
  const path = file;
  const started = performance.now();
  let ready: number | undefined;
  let stopped: number | undefined;
  function write(data: object) {
    try {
      mkdirSync(root, { recursive: true });
      appendFileSync(path, JSON.stringify({ v: 1, ...data }) + "\n", { mode: 0o600 });
    } catch {
      process.emitWarning("pi-voice: cannot write latency trace");
    }
  }
  return {
    ready() { ready = performance.now(); },
    stop() { stopped = performance.now(); },
    failed() { write({ status: "failed" }); },
    cancelled() { write({ status: "cancelled" }); },
    pasted(received: number, timing: unknown) {
      const pasted = performance.now();
      if (stopped === undefined) return write({ status: "automatic" });
      if (ready === undefined || stopped < ready) return write({ status: "early" });
      // Never serialize an event or an arbitrary worker object, even in diagnostics.
      if (!timing || typeof timing !== "object" || !("source" in timing) ||
          (timing.source !== "mic" && timing.source !== "replay") ||
          !("cold" in timing) || typeof timing.cold !== "boolean") return write({ status: "incomplete" });
      const fields: Record<string, number> = {};
      for (const key of ["audioMs", "cpuMs", "poll", "closed", "loaded", "split", "decoded", "corrected"]) {
        const value: unknown = Object.getOwnPropertyDescriptor(timing, key)?.value;
        if (typeof value !== "number" || !Number.isFinite(value) || value < 0) return write({ status: "incomplete" });
        fields[key] = value;
      }
      write({ status: "ok", source: timing.source, cold: timing.cold, ...fields,
        startup: ready - started, received: received - stopped, pasted: pasted - stopped });
    },
  };
}
