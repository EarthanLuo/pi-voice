import type { ExtensionAPI } from "@earendil-works/pi-coding-agent";
import { registerVoice } from "../index.ts";
import { openWorker } from "../src/worker.ts";

export default function replay(pi: ExtensionAPI) {
	registerVoice(pi, (event, exit) => openWorker(event, exit, "test.replay"));
	pi.on("session_start", (_, ctx) => ctx.ui.notify("REPLAY_READY", "info"));
	let count = 0;
	pi.registerShortcut("f9", {
		handler: ctx => ctx.ui.notify(`DRAFT${++count}[${ctx.ui.getEditorText()}]`, "info"),
	});
}
