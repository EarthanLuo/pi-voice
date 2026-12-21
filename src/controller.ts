type UI = {
  show(line: string | undefined): void;
  paste(text: string): void;
  error(message: string): void;
};
type Command = { type: "start"; id: number; hotwords: string[] } | { type: "stop"; id: number };
type Pipe = { send(cmd: Command): void; close(): void };
type Open = (onEvent: (event: unknown) => void, onExit: (why: string) => void) => Pipe;
type Active = { phase: "starting" | "recording" | "stopping" | "decoding"; id: number };
type State = { phase: "idle" | "disposed" } | Active;

function clean(text: string): string {
  return text.replace(/[\t\r\n]+/g, " ").replace(/\p{Cc}/gu, "").trim();
}

function detail(label: string, message: string): string {
  const text = clean(message);
  return text ? `${label}：${text}` : label;
}

export function createController(ui: UI, open: Open) {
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
    disconnect();
    ui.show(undefined);
    ui.error(message);
  }

  function finish() {
    state = { phase: "idle" };
    arm(120_000, disconnect);
    ui.show(undefined);
  }

  function decoding(id: number) {
    state = { phase: "decoding", id };
    arm(180_000, () => fail("语音转写超时"));
    ui.show("正在转写 · Esc 取消");
  }

  function meter(seconds: number, level: number) {
    const elapsed = `${Math.floor(seconds / 60)}:${String(Math.floor(seconds % 60)).padStart(2, "0")}`;
    const bar = "▰".repeat(Math.round(Math.sqrt(level) * 8)).padEnd(8, "·");
    ui.show(`录音中 ${elapsed}  ${bar}  F8 结束 · Esc 取消`);
  }

  function onEvent(event: unknown) {
    const job = state;
    if (!("id" in job) || !event || typeof event !== "object" || Array.isArray(event)) return;
    if (!("id" in event) || event.id !== job.id || !("type" in event)) return;
    const id = job.id;
    switch (event.type) {
      case "recording":
        if (job.phase === "starting") {
          state = { phase: "recording", id };
          arm(125_000, () => fail("录音设备未能自动停止，请重试"));
          meter(0, 0);
        } else if (job.phase === "stopping") {
          decoding(id);
        }
        break;
      case "level":
        if (job.phase === "recording" && "seconds" in event && "level" in event &&
            typeof event.seconds === "number" && event.seconds >= 0 && event.seconds <= 120 &&
            typeof event.level === "number" && event.level >= 0 && event.level <= 1) meter(event.seconds, event.level);
        break;
      case "decoding":
        if (job.phase !== "decoding") decoding(id);
        break;
      case "result":
        if (!("text" in event) || typeof event.text !== "string") break;
        finish();
        const transcript = clean(event.text);
        if (transcript) ui.paste(transcript);
        else ui.error("未识别到语音");
        break;
      case "error":
        if (!("message" in event) || typeof event.message !== "string") break;
        finish();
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
    toggle(hotwords: string[]) {
      const job = state;
      if (job.phase === "disposed" || job.phase === "decoding" || job.phase === "stopping") return;
      if ("id" in job) {
        if (job.phase === "starting") {
          state = { phase: "stopping", id: job.id };
          ui.show("正在停止录音 · Esc 取消");
        } else {
          decoding(job.id);
        }
        send({ type: "stop", id: job.id });
        return;
      }

      const id = ++nextId;
      state = { phase: "starting", id };
      arm(30_000, () => fail("语音录制启动超时"));
      ui.show("准备录音 · F8 停止 · Esc 取消");
      send({ type: "start", id, hotwords });
    },
    cancel(): boolean {
      if (!("id" in state)) return false;
      disconnect();
      ui.show(undefined);
      return true;
    },
    dispose() {
      if (state.phase === "disposed") return;
      const busy = "id" in state;
      disconnect("disposed");
      if (busy) ui.show(undefined);
    },
  };
}
