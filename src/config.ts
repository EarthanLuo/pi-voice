import { randomUUID } from "node:crypto";
import { readFileSync, renameSync, writeFileSync } from "node:fs";
import { basename } from "node:path";

export const shortcuts = ["f1", "f2", "f3", "f4", "f5", "f6", "f7", "f8", "f9", "f10", "f11", "f12"] as const;
export type Shortcut = typeof shortcuts[number];
export type Rule = { from: string; to: string; when: string[] };
export type VoiceConfig = {
	hotwords: string[];
	projects: Record<string, string[]>;
	rules: Rule[];
	normalizeFunctionKeys: boolean;
	shortcut: Shortcut;
	maxSeconds: number;
	idleSeconds: number;
};

function record(value: unknown): value is Record<string, unknown> {
	return typeof value === "object" && value !== null && !Array.isArray(value);
}

function field(value: unknown, limit: number): string {
	if (typeof value !== "string" || !value.trim() || [...value.trim()].length > limit || /[\p{Cc}\u2028\u2029]/u.test(value)) {
		throw new Error(`请输入 1 到 ${limit} 个字符，不能包含换行或控制符。`);
	}
	return value.trim();
}

function words(value: unknown): string[] {
	if (!Array.isArray(value)) throw new Error("术语列表应为数组。");
	return [...new Set(value.map(item => {
		const word = field(item, 32);
		if (!/^[\p{L}\p{N}._+# -]+$/u.test(word)) throw new Error("术语仅支持文字、数字、空格及 . _ + # -");
		return word;
	}))];
}

function parseRule(value: unknown): Rule {
	if (!record(value)) throw new Error("纠错规则应为对象。");
	const from = field(value.from, 64);
	const to = field(value.to, 64);
	if (from === to) throw new Error("原词和替换词不能相同。");
	const when = value.when === undefined ? [] : value.when;
	if (!Array.isArray(when) || when.length > 8) throw new Error("条件应为最多 8 个关键词的数组。");
	return { from, to, when: [...new Set(when.map(word => field(word, 32)))] };
}

function seconds(value: unknown, min: number, max: number): number {
	if (value === undefined) return 120;
	if (typeof value !== "number" || !Number.isInteger(value) || value < min || value > max) {
		throw new Error(`请输入 ${min} 到 ${max} 之间的整数秒数。`);
	}
	return value;
}

export function parseConfig(value: unknown): VoiceConfig {
	if (!record(value)) throw new Error("voice.json 应为 JSON 对象。");
	const hotwords = words(value.hotwords === undefined ? ["Pi", "Subagent", "GitHub", "TypeScript", "Python"] : value.hotwords);
	const projects = value.projects === undefined ? {} : value.projects;
	if (!record(projects)) throw new Error("projects 应为项目名到术语数组的映射。");
	const list = value.rules === undefined ? [] : value.rules;
	if (!Array.isArray(list) || list.length > 128) throw new Error("最多可设置 128 条纠错规则。");
	const rules = list.map(parseRule);
	const keys = rules.map(rule => JSON.stringify([rule.from, [...rule.when].sort()]));
	if (new Set(keys).size !== keys.length) throw new Error("已有相同原词和条件的规则，请编辑原规则。");
	const normalizeFunctionKeys = value.normalizeFunctionKeys === undefined ? true : value.normalizeFunctionKeys;
	if (typeof normalizeFunctionKeys !== "boolean") throw new Error("normalizeFunctionKeys 应为布尔值。");
	const shortcut = shortcuts.find(key => key === (value.shortcut === undefined ? "f8" : value.shortcut));
	if (!shortcut) throw new Error("快捷键应为 f1 至 f12。");
	return {
		...value, hotwords, rules, normalizeFunctionKeys, shortcut,
		projects: Object.fromEntries(Object.entries(projects).map(([name, list]) => [name, words(list)])),
		maxSeconds: seconds(value.maxSeconds, 5, 120),
		idleSeconds: seconds(value.idleSeconds, 0, 600),
	};
}

export function projectName(config: VoiceConfig, cwd: string): string {
	const name = basename(cwd) || cwd;
	return Object.keys(config.projects).find(key => key.toLowerCase() === name.toLowerCase()) ?? name;
}

function readSource(file: string) {
	try { return readFileSync(file, "utf8"); }
	catch (error) {
		if (error instanceof Error && "code" in error && error.code === "ENOENT") return undefined;
		throw new Error("无法读取 voice.json，请检查文件权限。");
	}
}

export function loadConfig(file: string) {
	const source = readSource(file);
	let data: unknown = {};
	if (source !== undefined) {
		try { data = JSON.parse(source.replace(/^\uFEFF/, "")); }
		catch { throw new Error("voice.json 不是有效的 JSON，请修复后再试。"); }
	}
	return { source, config: parseConfig(data) };
}

export function saveConfig(file: string, source: string | undefined, next: VoiceConfig) {
	const config = parseConfig(next);
	const contents = JSON.stringify(config, null, 2) + "\n";
	if (readSource(file) !== source) throw new Error("配置已在别处修改，本次未保存。请重新打开设置。");
	const temp = `${file}.${randomUUID()}.tmp`;
	writeFileSync(temp, contents, { flag: "wx", mode: 0o600 });
	renameSync(temp, file);
	return { config, source: contents };
}
