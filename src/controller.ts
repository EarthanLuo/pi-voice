import { parseConfig, type Shortcut, type VoiceConfig } from "./config.ts";
import { beginTrace } from "./trace.ts";

type Options = Pick<VoiceConfig, "rules" | "normalizeFunctionKeys" | "maxSeconds">;
export const changeKinds = { function: "功能键", term: "内置术语", direct: "直接替换", context: "条件替换" };
type Change = { from: string; to: string; kind: keyof typeof changeKinds };
export type Transcript = { raw: string; text: string; changes: Change[] };

type UI = {
  show(line: string | undefined): void;
  paste(text: string): void;
  error(message: string): void;
};
type Command = ({ type: "start"; id: number; hotwords: string[] } & Options) | { type: "stop"; id: number };
type Pipe = { send(cmd: Command): void; close(): void };
type Open = (onEvent: (event: unknown) => void, onExit: (why: string) => void) => Pipe;
type Active = { trace: ReturnType<typeof beginTrace>; phase: "starting" | "recording" | "stopping" | "decoding"; id: number; maxSeconds: number; idleSeconds: number };
type State = { phase: "idle" | "disposed" } | Active;

function clean(text: string): string {
  return text.replace(/[\t\r\n]+/g, " ").replace(/\p{Cc}/gu, "").trim();
}

function isChange(value: unknown): value is Change {
  return !!value && typeof value === "object" &&
    "from" in value && typeof value.from === "string" &&
    "to" in value && typeof value.to === "string" &&
    "kind" in value && typeof value.kind === "string" && Object.hasOwn(changeKinds, value.kind);
}

function detail(label: string, message: string): string {
  const text = clean(message);
  return text ? `${label}：${text}` : label;
}

export function createController(ui: UI, open: Open, shortcut: Shortcut = "f8") {
  const key = shortcut.toUpperCase();
  let last: Transcript | undefined;
  let state: State = { phase: "idle" };
  let worker: Pipe | undefined;
  let timer: ReturnType<typeof setTimeout> | undefined;
  let nextId = 0;

  function arm(ms: number, action: () => void) {
    clearTimeout(timer);
    timer = setTimeout(() => {
      timer = undefined;
      action();
    }, ms);
    timer.unref();
  }

  function disconnect(phase: "idle" | "disposed" = "idle") {
    clearTimeout(timer);
    timer = undefined;
    state = { phase };
    const old = worker;
    worker = undefined;
    old?.close();
  }

  function fail(message: string) {
    if ("id" in state) state.trace?.failed();
    disconnect();
    ui.show(undefined);
    ui.error(message);
  }

  function finish(job: Active) {
    state = { phase: "idle" };
    if (job.idleSeconds === 0) disconnect();
    else arm(job.idleSeconds * 1000, disconnect);
    ui.show(undefined);
  }

  function decoding(job: Active) {
    state = { ...job, phase: "decoding" };
    arm(180_000, () => fail("语音转写超时"));
    ui.show("正在转写 · Esc 取消");
  }

  function meter(seconds: number, level: number) {
    const elapsed = `${Math.floor(seconds / 60)}:${String(Math.floor(seconds % 60)).padStart(2, "0")}`;
    const bar = "▰".repeat(Math.round(Math.sqrt(level) * 8)).padEnd(8, "·");
    ui.show(`录音中 ${elapsed}  ${bar}  ${key} 结束 · Esc 取消`);
  }

  function onEvent(event: unknown) {
    const job = state;
    if (!("id" in job) || !event || typeof event !== "object" || Array.isArray(event)) return;
    if (!("id" in event) || event.id !== job.id || !("type" in event)) return;
    switch (event.type) {
      case "recording":
        if (job.phase === "starting") {
          job.trace?.ready();
          state = { ...job, phase: "recording" };
          arm((job.maxSeconds + 5) * 1000, () => fail("录音设备未能自动停止，请重试"));
          meter(0, 0);
        } else if (job.phase === "stopping") {
          decoding(job);
        }
        break;
      case "level":
        if (job.phase === "recording" && "seconds" in event && "level" in event &&
            typeof event.seconds === "number" && event.seconds >= 0 && event.seconds <= job.maxSeconds &&
            typeof event.level === "number" && event.level >= 0 && event.level <= 1) meter(event.seconds, event.level);
        break;
      case "decoding":
        if (job.phase !== "decoding") decoding(job);
        break;
      case "result": {
        const received = performance.now();
        if (!("text" in event) || typeof event.text !== "string") break;
        finish(job);
        const text = clean(event.text);
        if (!text) {
          job.trace?.failed();
          return ui.error("未识别到语音");
        }
        const raw = "raw" in event && typeof event.raw === "string" ? clean(event.raw) : text;
        const changes = "changes" in event && Array.isArray(event.changes) ? event.changes.filter(isChange) : [];
        last = { raw, text, changes: changes.map(({ from, to, kind }) => ({ from: clean(from), to: clean(to), kind })) };
        ui.paste(text);
        job.trace?.pasted(received, "timing" in event ? event.timing : undefined);
        break;
      }
      case "error":
        if (!("message" in event) || typeof event.message !== "string") break;
        finish(job);
        job.trace?.failed();
        ui.error(detail("语音听写失败", event.message));
        break;
    }
  }

  function connect() {
    const connection: Pipe = open(event => {
      if (worker === connection) onEvent(event);
    }, why => {
      if (worker !== connection) return;
      if ("id" in state) fail(detail("语音进程已退出", why));
      else disconnect();
    });
    worker = connection;
    return connection;
  }

  function send(cmd: Command) {
    try {
      (worker ?? connect()).send(cmd);
    } catch (error) {
      const reason = error instanceof Error ? error.message : "";
      fail(detail(worker ? "无法发送语音指令" : "无法启动语音进程", reason));
    }
  }

  return {
    get busy() { return "id" in state; },
    get last() { return last; },
    forget() { last = undefined; },
    toggle(hotwords: string[], config: VoiceConfig = parseConfig({})) {
      const job = state;
      if (job.phase === "disposed" || job.phase === "decoding" || job.phase === "stopping") return;
      if ("id" in job) {
        job.trace?.stop();
        if (job.phase === "starting") {
          state = { ...job, phase: "stopping" };
          ui.show("正在停止录音 · Esc 取消");
        } else {
          decoding(job);
        }
        send({ type: "stop", id: job.id });
        return;
      }

      const id = ++nextId;
      const { rules, normalizeFunctionKeys, maxSeconds, idleSeconds } = config;
      state = { phase: "starting", id, maxSeconds, idleSeconds, trace: beginTrace() };
      arm(30_000, () => fail("语音录制启动超时"));
      ui.show(`准备录音 · ${key} 停止 · Esc 取消`);
      send({ type: "start", id, hotwords, rules, normalizeFunctionKeys, maxSeconds });
    },
    cancel(): boolean {
      if (!("id" in state)) return false;
      state.trace?.cancelled();
      disconnect();
      ui.show(undefined);
      return true;
    },
    dispose() {
      if (state.phase === "disposed") return;
      const active = "id" in state ? state : undefined;
      active?.trace?.cancelled();
      last = undefined;
      disconnect("disposed");
      if (active) ui.show(undefined);
    },
  };
}
