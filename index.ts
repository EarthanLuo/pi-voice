import { join } from "node:path";
import { type ExtensionAPI, type ExtensionContext, getAgentDir } from "@earendil-works/pi-coding-agent";
import { matchesKey } from "@earendil-works/pi-tui";
import { createController } from "./src/controller.ts";
import { vocabulary } from "./src/vocabulary.ts";
import { openWorker } from "./src/worker.ts";

export default function voice(pi: ExtensionAPI) {
	registerVoice(pi, openWorker);
}

export function registerVoice(pi: ExtensionAPI, open: Parameters<typeof createController>[1]) {
	let controller: ReturnType<typeof createController> | undefined;
	let unsubscribe: (() => void) | undefined;

	pi.on("session_start", (_, ctx) => {
		if (ctx.mode !== "tui") return;
		const ui = ctx.ui;
		controller = createController({
			show: line => ui.setWidget("pi-voice", line ? [ui.theme.fg("accent", line)] : undefined),
			paste: text => ui.pasteToEditor(text),
			error: message => ui.notify(message, "error"),
		}, open);
		unsubscribe = ui.onTerminalInput(data => {
			if (matchesKey(data, "escape") && controller?.cancel()) return { consume: true };
		});
	});
	pi.on("session_shutdown", () => {
		unsubscribe?.();
		controller?.dispose();
		controller = undefined;
	});
	pi.on("input", event => {
		if (event.source === "interactive") controller?.cancel();
	});

	function toggle(ctx: ExtensionContext) {
		if (!controller || ctx.mode !== "tui") return;
		let terms: string[] = [];
		try {
			terms = vocabulary(join(getAgentDir(), "voice.json"), ctx.cwd, ctx.ui.getEditorText());
		} catch {
			ctx.ui.notify("无法读取 voice.json，本次跳过术语提示。请检查文件和词表格式。", "warning");
		}
		controller.toggle(terms);
	}
	pi.registerShortcut("f8", { description: "开始或结束离线听写", handler: toggle });
	pi.registerCommand("voice", {
		description: "开始或结束离线听写（F8），Esc 取消",
		handler: async (_, ctx) => toggle(ctx),
	});
}
