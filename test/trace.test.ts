import assert from "node:assert/strict";
import { existsSync, readFileSync } from "node:fs";
import { randomUUID } from "node:crypto";
import { test } from "node:test";

test("latency files contain only allowed measurements and never draft contents", async () => {
  const run = randomUUID();
  const path = new URL(`../outputs/voice-${run}.jsonl`, import.meta.url);
  delete process.env.PI_VOICE_TRACE;
  const disabled = await import("../src/trace.ts");
  assert.equal(disabled.beginTrace(), undefined);
  process.env.PI_VOICE_TRACE = run;
  const { beginTrace } = await import(`../src/trace.ts?${run}`);
  const trace = beginTrace();
  assert.equal(existsSync(path), false);
  trace.ready();
  trace.stop();
  trace.pasted(performance.now(), { source: "mic", cold: true, audioMs: 5000, cpuMs: 10,
    poll: 0, closed: 0, loaded: 0, split: 0, decoded: 0, corrected: 0, raw: "private" });
  const next = beginTrace();
  next.ready();
  next.stop();
  next.pasted(performance.now(), { source: "private" });
  const rows = readFileSync(path, "utf8").trim().split("\n").map(line => JSON.parse(line));
  assert.equal(rows[0].status, "ok");
  assert.deepEqual(rows[1], { v: 1, status: "incomplete" });
  assert.doesNotMatch(JSON.stringify(rows), /private/);
});
