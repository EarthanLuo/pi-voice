import { join } from "node:path";
import { type ExtensionAPI, type ExtensionContext, getAgentDir } from "@earendil-works/pi-coding-agent";
import { matchesKey } from "@earendil-works/pi-tui";
import { loadConfig, type Shortcut } from "./src/config.ts";
import { createController } from "./src/controller.ts";
import { showTranscript } from "./src/last.ts";
import { addRule, settings } from "./src/settings.ts";
import { vocabulary } from "./src/vocabulary.ts";
import { openWorker } from "./src/worker.ts";

export default function voice(pi: ExtensionAPI) {
	registerVoice(pi, openWorker);
}

export function registerVoice(pi: ExtensionAPI, open: Parameters<typeof createController>[1]) {
	const file = join(getAgentDir(), "voice.json");
	let key: Shortcut;
	try { key = loadConfig(file).config.shortcut; }
	catch { key = "f8"; }
	let controller: ReturnType<typeof createController> | undefined;
	let unsubscribe: (() => void) | undefined;

	pi.on("session_start", (_, ctx) => {
		if (ctx.mode !== "tui") return;
		const ui = ctx.ui;
		controller = createController({
			show: line => ui.setWidget("pi-voice", line ? [ui.theme.fg("accent", line)] : undefined),
			paste: text => ui.pasteToEditor(text),
			error: message => ui.notify(message, "error"),
		}, open, key);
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
		if (controller.busy) return controller.toggle([]);
		let config;
		try { config = loadConfig(file).config; }
		catch {
			ctx.ui.notify("无法读取 voice.json，本次使用默认设置且跳过术语提示。", "warning");
			return controller.toggle([]);
		}
		controller.toggle(vocabulary(config, ctx.cwd, ctx.ui.getEditorText()), config);
	}

	async function panel(ctx: ExtensionContext, lastOnly: boolean) {
		const active = controller;
		if (!active || ctx.mode !== "tui") return;
		if (active.busy) return ctx.ui.notify("请先结束听写，或按 Esc 取消。", "warning");
		const showLast = () => showTranscript(ctx.ui, active.last, () => addRule(ctx.ui, file), active.forget);
		try {
			if (lastOnly) await showLast();
			else await settings(ctx.ui, file, ctx.cwd, key, showLast);
		} catch (error) {
			ctx.ui.notify(error instanceof Error ? error.message : "无法打开语音设置。", "error");
		}
	}

	pi.registerShortcut(key, { description: "开始或结束离线听写", handler: toggle });
	pi.registerCommand("voice", {
		description: `开始或结束离线听写（${key.toUpperCase()}），Esc 取消`,
		handler: async (_, ctx) => toggle(ctx),
	});
	pi.registerCommand("voice-settings", {
		description: "管理个人和项目术语、纠错规则及录音设置",
		handler: (_, ctx) => panel(ctx, false),
	});
	pi.registerCommand("voice-last", {
		description: "对照最近一次听写的原文、最终文字和纠错记录",
		handler: (_, ctx) => panel(ctx, true),
	});
}
