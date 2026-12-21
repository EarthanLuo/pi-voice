import assert from "node:assert/strict";
import { test, type TestContext } from "node:test";
import { createController } from "../src/controller.ts";
import { parseConfig } from "../src/config.ts";

type Cmd = { type: string; id: number; hotwords?: string[] };

function setup(t: TestContext) {
  t.mock.timers.enable({ apis: ["setTimeout"] });
  const lines: (string | undefined)[] = [];
  const pasted: string[] = [];
  const errors: string[] = [];
  const workers: {
    event: (event: unknown) => void;
    exit: (why: string) => void;
    sent: Cmd[];
    closes: number;
  }[] = [];
  const faults: { open?: boolean; send?: string } = {};
  const controller = createController({
    show(line) { lines.push(line); },
    paste(text) { pasted.push(text); },
    error(message) { errors.push(message); },
  }, (event, exit) => {
    if (faults.open) throw new Error("open failed");
    const worker = { event, exit, sent: [] as Cmd[], closes: 0 };
    workers.push(worker);
    return {
      send(cmd) {
        worker.sent.push(cmd);
        if (cmd.type === faults.send) throw new Error("send failed");
      },
      close() {
        worker.closes++;
        exit("关闭");
      },
    };
  });
  t.after(() => controller.dispose());
  return { controller, workers, faults, lines, pasted, errors, tick: (ms: number) => t.mock.timers.tick(ms) };
}

test("F8 starts lazily, shows recording progress, stops, and pastes a result once", t => {
  const { controller, workers, lines, pasted, errors } = setup(t);
  assert.equal(workers.length, 0);
  assert.equal(controller.cancel(), false);
  const hotwords = ["派", "Pi"];
  controller.toggle(hotwords);
  const worker = workers[0];
  const { id } = worker.sent[0];
  assert.ok(Number.isInteger(id));
  assert.deepEqual(worker.sent, [{ type: "start", id, hotwords, rules: [], normalizeFunctionKeys: true, maxSeconds: 120 }]);
  assert.match(lines.at(-1)!, /准备录音.*F8.*Esc/);
  worker.event({ type: "recording", id });
  worker.event({ type: "level", id, seconds: 4.2, level: 0.65 });
  assert.match(lines.at(-1)!, /录音中 0:04.*▰.*F8.*Esc/);

  controller.toggle([]);
  worker.event({ type: "decoding", id });
  assert.match(lines.at(-1)!, /转写.*Esc/);
  controller.toggle([]);
  assert.deepEqual(worker.sent.slice(1), [{ type: "stop", id }]);
  assert.deepEqual(pasted, []);
  const result = { type: "result", id, text: " 你好\r\n世界\x00\x07\x1b\x7f\x9b " };
  worker.event(result);
  worker.event(result);
  assert.deepEqual(pasted, ["你好 世界"]);
  assert.deepEqual(errors, []);
  assert.equal(lines.at(-1), undefined);
  assert.equal(controller.cancel(), false);
  assert.equal(worker.closes, 0);
});

test("per-job settings and last successful transcript are isolated from cancellation and disposal", t => {
  const { controller, workers, pasted } = setup(t);
  const rules = [{ from: "测试", to: "Test", when: [] }];
  assert.equal(controller.last, undefined);
  controller.toggle(["Pi"], parseConfig({ rules, normalizeFunctionKeys: false, maxSeconds: 15, idleSeconds: 0 }));
  const first = workers[0];
  assert.deepEqual(first.sent[0], { type: "start", id: 1, hotwords: ["Pi"], rules, normalizeFunctionKeys: false, maxSeconds: 15 });
  const changes = [{ from: "测试", to: "Test", kind: "direct" }];
  const result = { raw: "测试", text: "Test", changes };
  first.event({ type: "result", id: 1, ...result });
  assert.equal(first.closes, 1);
  assert.deepEqual(controller.last, result);
  controller.toggle([]);
  controller.cancel();
  workers[1].event({ type: "result", id: 2, text: "stale" });
  assert.deepEqual(controller.last, result);
  controller.forget();
  assert.equal(controller.last, undefined);
  controller.toggle([]);
  workers[2].event({ type: "result", id: 3, text: "你好", raw: "\u001b你好" });
  assert.deepEqual(controller.last, { text: "你好", raw: "你好", changes: [] });
  assert.deepEqual(pasted, ["Test", "你好"]);
  controller.dispose();
  assert.equal(controller.last, undefined);
});

test("F8 during startup sends one stop, and delayed recording cannot restore the meter", t => {
  const { controller, workers, lines, pasted, errors } = setup(t);
  controller.toggle([]);
  const worker = workers[0];
  const { id } = worker.sent[0];
  controller.toggle([]);
  controller.toggle([]);
  assert.match(lines.at(-1)!, /停止.*Esc/);
  worker.event({ type: "recording", id });
  worker.event({ type: "level", id, seconds: 1, level: 0.5 });
  assert.match(lines.at(-1)!, /转写.*Esc/);
  assert.deepEqual(worker.sent.slice(1), [{ type: "stop", id }]);
  worker.event({ type: "result", id, text: "提前停止" });
  assert.deepEqual(pasted, ["提前停止"]);
  assert.deepEqual(errors, []);
});

test("Escape closes the active worker and ignores its events and exit after replacement", t => {
  const { controller, workers, lines, pasted, errors, tick } = setup(t);
  controller.toggle([]);
  const old = workers[0];
  const { id } = old.sent[0];
  old.event({ type: "decoding", id });
  assert.equal(controller.cancel(), true);
  assert.equal(controller.cancel(), false);
  assert.equal(old.closes, 1);
  assert.equal(lines.at(-1), undefined);

  controller.toggle([]);
  const current = workers[1];
  const next = current.sent[0].id;
  assert.notEqual(next, id);
  old.event({ type: "result", id: next, text: "旧管道" });
  old.exit("旧管道退出");
  assert.equal(current.closes, 0);
  assert.match(lines.at(-1)!, /准备录音/);
  current.event({ type: "result", id: next, text: "当前管道" });
  tick(300_000);
  assert.deepEqual(pasted, ["当前管道"]);
  assert.deepEqual(errors, []);
  assert.equal(old.closes, 1);
});

test("keeps a warm worker through jobs, then releases it after 120 seconds idle", t => {
  const { controller, workers, errors, pasted, tick } = setup(t);
  controller.toggle([]);
  const worker = workers[0];
  const { id } = worker.sent[0];
  worker.event({ type: "result", id, text: "第一段" });
  tick(119_999);
  assert.equal(worker.closes, 0);
  controller.toggle(["第二段"]);
  assert.equal(workers.length, 1);
  const next = worker.sent[1].id;
  assert.notEqual(next, id);
  worker.event({ type: "result", id, text: "重复的第一段" });
  tick(1);
  assert.equal(worker.closes, 0);
  worker.event({ type: "result", id: next, text: "第二段" });
  tick(119_999);
  assert.equal(worker.closes, 0);
  tick(1);
  assert.equal(worker.closes, 1);
  controller.toggle([]);
  assert.equal(workers.length, 2);
  assert.deepEqual(pasted, ["第一段", "第二段"]);
  assert.deepEqual(errors, []);
});

test("unrecognized, malformed, and out-of-phase events do not affect a valid job", t => {
  const { controller, workers, lines, pasted, errors } = setup(t);
  controller.toggle([]);
  const worker = workers[0];
  const { id } = worker.sent[0];
  const starting = lines.length;
  for (const event of [null, "recording", [], {}, { type: "surprise", id },
    { type: "recording", id: String(id) }, { type: "result", id, text: 123 },
    { type: "error", id }, { type: "level", id, seconds: 1, level: 1 }]) worker.event(event);
  assert.equal(lines.length, starting);
  worker.event({ type: "recording", id });
  worker.event({ type: "level", id, seconds: 2, level: 0.3 });
  const line = lines.at(-1);
  worker.event({ type: "recording", id });
  for (const [seconds, level] of [[Infinity, 1], [-1, 0.5], [2, 1.1], [2, -0.1], [2, NaN]]) {
    worker.event({ type: "level", id, seconds, level });
  }
  assert.equal(lines.at(-1), line);
  worker.event({ type: "result", id, text: " \t\x01\x9b " });
  assert.equal(lines.at(-1), undefined);
  assert.deepEqual(pasted, []);
  assert.deepEqual(errors, ["未识别到语音"]);
});

test("reports open, start, stop, worker, and exit errors without getting stuck", t => {
  const { controller, workers, lines, faults, errors, pasted } = setup(t);
  faults.open = true;
  controller.toggle([]);
  assert.match(errors.at(-1)!, /无法启动/);
  faults.open = false;

  faults.send = "start";
  controller.toggle([]);
  assert.match(errors.at(-1)!, /无法发送/);
  assert.equal(workers[0].closes, 1);
  faults.send = "stop";
  controller.toggle([]);
  controller.toggle([]);
  assert.match(errors.at(-1)!, /无法发送/);
  assert.equal(workers[1].closes, 1);
  assert.equal(errors.length, 3);
  faults.send = undefined;

  controller.toggle([]);
  const worker = workers[2];
  const { id } = worker.sent[0];
  worker.event({ type: "error", id, message: "无法录音" });
  worker.event({ type: "error", id, message: "重复错误" });
  assert.match(errors.at(-1)!, /听写失败.*无法录音/);
  assert.equal(errors.length, 4);
  assert.equal(lines.at(-1), undefined);
  controller.toggle([]);
  assert.equal(workers.length, 3);
  worker.exit("设备断开");
  assert.match(errors.at(-1)!, /退出.*设备断开/);
  assert.equal(errors.length, 5);
  assert.equal(worker.closes, 1);
  assert.equal(lines.at(-1), undefined);
  assert.deepEqual(pasted, []);
  assert.equal(controller.cancel(), false);
});

test("hung startup closes at 30 seconds even if stop was requested", t => {
  const { controller, workers, lines, errors, pasted, tick } = setup(t);
  controller.toggle([]);
  const worker = workers[0];
  tick(29_999);
  controller.toggle([]);
  assert.equal(worker.closes, 0);
  tick(1);
  assert.match(errors.at(-1)!, /启动超时/);
  assert.equal(worker.closes, 1);
  assert.equal(lines.at(-1), undefined);
  worker.event({ type: "result", id: worker.sent[0].id, text: "超时结果" });
  assert.deepEqual(pasted, []);
  assert.equal(controller.cancel(), false);
});

test("a stalled recording device is disconnected if auto-stop fails", t => {
  const { controller, workers, lines, errors, tick } = setup(t);
  controller.toggle([]);
  const worker = workers[0];
  const { id } = worker.sent[0];
  worker.event({ type: "recording", id });
  tick(119_999);
  worker.event({ type: "recording", id });
  assert.match(lines.at(-1)!, /录音/);
  tick(5_001);
  assert.match(errors.at(-1)!, /未能自动停止/);
  assert.equal(worker.closes, 1);
});

test("a stalled decoder is disconnected", t => {
  const { controller, workers, lines, errors, tick } = setup(t);
  controller.toggle([]);
  const worker = workers[0];
  worker.event({ type: "decoding", id: worker.sent[0].id });
  tick(180_000);
  assert.match(errors.at(-1)!, /转写超时/);
  assert.equal(worker.closes, 1);
  assert.equal(lines.at(-1), undefined);
});

test("worker auto-stop can enter decoding before the recording deadline", t => {
  const { controller, workers, lines, errors, pasted, tick } = setup(t);
  controller.toggle([]);
  const worker = workers[0];
  const { id } = worker.sent[0];
  worker.event({ type: "recording", id });
  tick(119_000);
  worker.event({ type: "decoding", id });
  assert.match(lines.at(-1)!, /转写/);
  tick(2_000);
  worker.event({ type: "result", id, text: "自动停止" });
  assert.deepEqual(pasted, ["自动停止"]);
  assert.equal(worker.sent.length, 1);
  assert.deepEqual(errors, []);
});

test("disposal is permanent and clears active UI", t => {
  const { controller, workers, lines, errors, pasted, tick } = setup(t);
  controller.toggle([]);
  const active = workers[0];
  const { id } = active.sent[0];
  controller.dispose();
  controller.dispose();
  active.event({ type: "result", id, text: "关机后" });
  active.exit("关机");
  controller.toggle([]);
  assert.equal(controller.cancel(), false);
  assert.equal(workers.length, 1);
  assert.equal(lines.at(-1), undefined);
  tick(300_000);
  assert.equal(active.closes, 1);
  assert.deepEqual(pasted, []);
  assert.deepEqual(errors, []);
});

test("disposal also closes an idle warm pipe immediately", t => {
  const { controller, workers, pasted, errors, tick } = setup(t);
  controller.toggle([]);
  const worker = workers[0];
  worker.event({ type: "result", id: worker.sent[0].id, text: "关机前" });
  controller.dispose();
  assert.equal(worker.closes, 1);
  tick(300_000);
  assert.equal(worker.closes, 1);
  assert.deepEqual(pasted, ["关机前"]);
  assert.deepEqual(errors, []);
});
