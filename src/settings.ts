import type { ExtensionContext } from "@earendil-works/pi-coding-agent";
import { loadConfig, projectName, saveConfig, shortcuts, type Rule, type Shortcut, type VoiceConfig } from "./config.ts";

type UI = Pick<ExtensionContext["ui"], "select" | "input" | "confirm" | "notify">;

async function choose(ui: UI, title: string, items: string[]) {
	const selected = await ui.select(title, items);
	return selected === undefined ? -1 : items.indexOf(selected);
}

async function input(ui: UI, label: string, current?: string) {
	const hint = current === undefined ? "" : `\n当前：${current}（留空保留）`;
	const value = await ui.input(label + hint);
	if (value === undefined) return;
	if (/[\p{Cc}\u2028\u2029]/u.test(value)) throw new Error("请输入单行文字。");
	if (!value.trim() && current === undefined) throw new Error("不能为空，按 Esc 可以取消。");
	return value.trim() || current;
}

function ruleLabel(rule: Rule) {
	const scope = rule.when.length ? `同句含 ${rule.when.join(" / ")}` : "直接替换";
	return `${rule.from} → ${rule.to}  ·  ${scope}`;
}

async function editRule(ui: UI, current?: Rule): Promise<Rule | undefined> {
	const from = await input(ui, "识别错的词或短语（按字面匹配）", current?.from);
	if (from === undefined) return;
	const to = await input(ui, "应当写成什么？", current?.to);
	if (to === undefined) return;
	const direct = "直接替换所有匹配";
	const context = "同一句出现指定关键词时替换";
	const mode = await ui.select(`${from} → ${to}  ·  何时替换？`, current?.when.length ? [context, direct] : [direct, context]);
	if (!mode) return;
	let when: string[] = [];
	if (mode === context) {
		const terms = await input(ui, "条件关键词（逗号分隔，满足任意一个即可）", current?.when.join("，") || undefined);
		if (terms === undefined) return;
		when = terms.split(/[,，]/).map(x => x.trim()).filter(Boolean);
		if (!when.length) throw new Error("条件替换至少需要一个关键词。");
	}
	const rule = { from, to, when };
	if (!await ui.confirm("保存纠错规则？", `${ruleLabel(rule)}\n对所有项目生效。`)) return;
	return rule;
}

export async function addRule(ui: UI, file: string) {
	const { source, config } = loadConfig(file);
	const rule = await editRule(ui);
	if (!rule) return;
	config.rules.push(rule);
	saveConfig(file, source, config);
	ui.notify("已保存规则，下次听写生效。", "info");
}

async function manageRules(ui: UI, config: VoiceConfig) {
	const rules = config.rules;
	const index = await choose(ui, "自定义纠错规则 · 所有项目", ["＋ 添加规则", ...rules.map((rule, i) => `${i + 1}. ${ruleLabel(rule)}`)]);
	if (index < 0) return false;
	const old = rules[index - 1];
	if (old) {
		const action = await choose(ui, ruleLabel(old), ["编辑规则", "删除规则"]);
		if (action < 0) return false;
		if (action === 1) {
			if (!await ui.confirm("删除这条规则？", ruleLabel(old))) return false;
			rules.splice(index - 1, 1);
			return true;
		}
	}
	const rule = await editRule(ui, old);
	if (!rule) return false;
	if (old) rules[index - 1] = rule;
	else rules.push(rule);
	return true;
}

async function manageWords(ui: UI, title: string, words: string[]) {
	const choice = await choose(ui, `${title} · 靠前的词优先提示`, ["＋ 添加术语", ...words.map((word, i) => `${i + 1}. ${word}`)]);
	if (choice < 0) return false;
	const index = choice - 1;
	const old = words[index];
	if (old) {
		const action = await choose(ui, old, ["编辑术语", "移到最前", "删除术语"]);
		if (action < 0) return false;
		if (action === 1) {
			words.unshift(...words.splice(index, 1));
			return true;
		}
		if (action === 2) {
			if (!await ui.confirm("删除这个术语？", old)) return false;
			words.splice(index, 1);
			return true;
		}
	}
	const word = await input(ui, "输入一个术语（最多 32 个字符）", old);
	if (word === undefined || word === old) return false;
	if (words.includes(word)) throw new Error("词库中已有这个术语。");
	if (old) words[index] = word;
	else words.unshift(word);
	return true;
}

export async function settings(ui: UI, file: string, cwd: string, activeKey: Shortcut, showLast: () => Promise<void>) {
	let section: "personal" | "project" | "rules" | undefined;
	while (true) {
		const { config, source } = loadConfig(file);
		const name = projectName(config, cwd);
		const project = Object.hasOwn(config.projects, name) ? config.projects[name] : [];
		try {
			if (section === "rules") {
				if (!await manageRules(ui, config)) { section = undefined; continue; }
			} else if (section) {
				const personal = section === "personal";
				const words = personal ? config.hotwords : [...project];
				if (!await manageWords(ui, personal ? "个人术语库" : `项目术语库 · ${name}`, words)) { section = undefined; continue; }
				if (!personal) config.projects = { ...config.projects, [name]: words };
			} else {
				const pending = config.shortcut === activeKey ? "" : `（当前 ${activeKey.toUpperCase()}，/reload 后切换）`;
				const choice = await choose(ui, "语音输入设置 · 本地识别，不保存录音", [
					`个人术语库        ${config.hotwords.length} 个词`,
					`项目术语库        ${project.length} 个词 · ${name}`,
					`自定义纠错规则    ${config.rules.length} 条`,
					`功能键规范化      ${config.normalizeFunctionKeys ? "开启" : "关闭"} · F八 → F8`,
					"最近一次识别      原文与纠错对照",
					`录音快捷键        ${config.shortcut.toUpperCase()}${pending}`,
					`最长录音时间      ${config.maxSeconds} 秒`,
					`模型空闲释放      ${config.idleSeconds ? config.idleSeconds + " 秒" : "立即"}`,
					"完成",
				]);
				switch (choice) {
					case 0: section = "personal"; continue;
					case 1: section = "project"; continue;
					case 2: section = "rules"; continue;
					case 3: config.normalizeFunctionKeys = !config.normalizeFunctionKeys; break;
					case 4: await showLast(); continue;
					case 5: {
						const key = await choose(ui, "录音快捷键 · 修改后执行 /reload", shortcuts.map(key => key.toUpperCase()));
						if (key < 0) continue;
						config.shortcut = shortcuts[key];
						break;
					}
					case 6: case 7: {
						const field = choice === 6 ? "maxSeconds" : "idleSeconds";
						const label = choice === 6 ? "最长录音时间（5 至 120 秒）" : "模型空闲释放（0 至 600 秒，0 表示立即）";
						const seconds = await input(ui, label, String(config[field]));
						if (seconds === undefined) continue;
						config[field] = Number(seconds);
						break;
					}
					default: return;
				}
			}
			saveConfig(file, source, config);
			ui.notify(config.shortcut === activeKey ? "已保存，下次听写生效。" : "已保存，快捷键需 /reload 后生效。", "info");
		} catch (e) {
			ui.notify(e instanceof Error ? e.message : "设置未保存。", "error");
		}
	}
}
