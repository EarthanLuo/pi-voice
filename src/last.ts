import { copyToClipboard, type ExtensionContext } from "@earendil-works/pi-coding-agent";
import { matchesKey, truncateToWidth, wrapTextWithAnsi } from "@earendil-works/pi-tui";
import { changeKinds, type Transcript } from "./controller.ts";

export async function showTranscript(ui: ExtensionContext["ui"], last: Transcript | undefined, addRule: () => Promise<void>, forget: () => void) {
	if (!last) {
		ui.notify("本会话暂无听写结果。完成一次听写后再查看。", "info");
		return;
	}
	const action = await ui.custom<"add" | "copy" | "forget" | undefined>((tui, theme, kb, done) => {
		let offset = 0;
		let page = 1;
		let limit = 0;
		return {
			capturesViewportInput: true,
			invalidate() {},
			render(width) {
				const w = Math.max(1, width);
				const heading = (text: string) => truncateToWidth(theme.fg("accent", theme.bold(text)), w);
				const body = [
					heading("原始识别"), ...wrapTextWithAnsi(last.raw, w), "",
					heading("最终输出"), ...wrapTextWithAnsi(last.text, w), "",
					heading(`本次纠错 · ${last.changes.length} 处`),
					...last.changes.flatMap(c => wrapTextWithAnsi(`${c.from} → ${c.to}    ${changeKinds[c.kind]}`, w)),
				];
				const hints = wrapTextWithAnsi("A 添加规则   C 复制原文   X 清除   ↑↓ 滚动   Esc 返回", w);
				page = Math.max(1, tui.terminal.rows - hints.length - 9);
				limit = Math.max(0, body.length - page);
				offset = Math.min(offset, limit);
				const progress = limit ? `  ${offset + 1}–${offset + page}/${body.length}` : "";
				return [heading(`最近一次听写${progress} · 仅当前会话`), "", ...body.slice(offset, offset + page), "",
					...hints.map(line => theme.fg("muted", line))];
			},
			handleInput(data) {
				if (kb.matches(data, "tui.select.cancel") || kb.matches(data, "tui.select.confirm")) return done(undefined);
				if (matchesKey(data, "a")) return done("add");
				if (matchesKey(data, "c")) return done("copy");
				if (matchesKey(data, "x")) return done("forget");
				if (kb.matches(data, "tui.select.up")) offset--;
				else if (kb.matches(data, "tui.select.down")) offset++;
				else if (matchesKey(data, "pageUp")) offset -= page;
				else if (matchesKey(data, "pageDown")) offset += page;
				else return;
				offset = Math.max(0, Math.min(limit, offset));
				tui.requestRender();
			},
		};
	});
	if (action === "add") await addRule();
	if (action === "copy") {
		await copyToClipboard(last.raw);
		ui.notify("已复制识别原文。", "info");
	}
	if (action === "forget" && await ui.confirm("清除最近一次听写？", "只清除插件内存中的对照，不修改草稿和已发送的消息。")) forget();
}
