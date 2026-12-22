import { spawn } from "node:child_process";
import { existsSync } from "node:fs";
import { join } from "node:path";
import { createInterface } from "node:readline";
import { fileURLToPath } from "node:url";
import { traceEnabled } from "./trace.ts";

const root = fileURLToPath(new URL("../", import.meta.url));
const python = join(root, ".venv", "Scripts", "python.exe");

export function openWorker(onEvent: (event: unknown) => void, onExit: (why: string) => void, module = "backend.worker") {
	if (!existsSync(python)) throw new Error("未安装本地识别环境。请在 pi-voice 目录运行 npm run setup。");
	const child = spawn(python, ["-E", "-s", "-X", "utf8", "-u", "-m", module], { cwd: root, windowsHide: true });
	let closed = false;
	function close() {
		if (closed) return;
		closed = true;
		child.stdin.end();
		const timeout = setTimeout(() => child.kill(), 1500);
		timeout.unref();
		child.once("close", () => clearTimeout(timeout));
	}
	function fail(message: string) {
		if (closed) return;
		close();
		onExit(message);
	}
	child.once("error", e => fail(`语音进程无法启动：${e.message}`));
	child.stdin.on("error", () => fail("语音进程通信中断。"));
	child.once("close", code => fail(`语音进程已退出 (${code})。请在 pi-voice 目录运行 npm run setup 检查依赖和模型。`));
	child.stderr.resume();
	createInterface({ input: child.stdout }).on("line", line => {
		if (closed) return;
		let event: unknown;
		try { event = JSON.parse(line); }
		catch { return fail("语音进程返回无效数据。"); }
		onEvent(event);
	});
	return {
		send(command: object) {
			const timed = traceEnabled && "type" in command && command.type === "stop";
			child.stdin.write(JSON.stringify(timed ? { ...command, timing: true } : command) + "\n");
		},
		close,
	};
}
