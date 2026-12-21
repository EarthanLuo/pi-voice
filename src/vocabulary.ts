import { existsSync, readFileSync } from "node:fs";
import { basename } from "node:path";

const defaults = ["Pi", "Python", "Subagent", "GitHub", "TypeScript"];

function words(value: unknown): string[] {
	if (!Array.isArray(value) || !value.every(word => typeof word === "string" && /^[\p{L}\p{N}._+# -]{1,32}$/u.test(word))) {
		throw new Error("voice.json 的术语须为字符串数组，每个词不超过 32 个字符，不能含逗号或控制符。");
	}
	return value;
}

export function vocabulary(file: string, cwd: string, draft: string): string[] {
	let personal = defaults;
	let project: string[] = [];
	if (existsSync(file)) {
		const config: unknown = JSON.parse(readFileSync(file, "utf8").replace(/^\uFEFF/, ""));
		if (!config || typeof config !== "object" || Array.isArray(config)) throw new Error("voice.json 应为 JSON 对象。");
		if ("hotwords" in config) personal = words(config.hotwords);
		if ("projects" in config) {
			const projects = config.projects;
			if (!projects || typeof projects !== "object" || Array.isArray(projects)) throw new Error("projects 应为项目名到术语数组的映射。");
			const match = Object.entries(projects).find(([name]) => name.toLowerCase() === basename(cwd).toLowerCase());
			if (match) project = words(match[1]);
		}
	}
	const recent = draft.slice(-500).match(/\b[A-Za-z][A-Za-z0-9_-]{1,23}\b/g) ?? [];
	const result: string[] = [];
	let remaining = 120;
	for (const term of new Set([...project, ...recent.slice(-5).reverse(), ...personal])) {
		const size = Buffer.byteLength(term) + 1;
		if (!term.trim() || size > remaining) continue;
		result.push(term.trim());
		remaining -= size;
	}
	return result;
}
