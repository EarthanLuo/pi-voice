import { projectName, type VoiceConfig } from "./config.ts";

export function vocabulary(config: VoiceConfig, cwd: string, draft: string): string[] {
	const name = projectName(config, cwd);
	const project = Object.hasOwn(config.projects, name) ? config.projects[name] : [];
	const recent = draft.slice(-500).match(/\b[A-Za-z][A-Za-z0-9_-]{1,23}\b/g) ?? [];
	const result: string[] = [];
	let remaining = 120;
	for (const term of new Set([...project, ...recent.slice(-5).reverse(), ...config.hotwords])) {
		const size = Buffer.byteLength(term) + 1;
		if (size > remaining) continue;
		result.push(term);
		remaining -= size;
	}
	return result;
}
