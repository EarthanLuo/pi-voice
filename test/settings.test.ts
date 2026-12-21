import assert from "node:assert/strict";
import { mkdirSync, mkdtempSync, readFileSync, writeFileSync } from "node:fs";
import { join } from "node:path";
import test from "node:test";
import { loadConfig } from "../src/config.ts";
import { addRule, settings } from "../src/settings.ts";

function fixture() {
	mkdirSync("outputs", { recursive: true });
	const file = join(mkdtempSync("outputs/panel-"), "voice.json");
	writeFileSync(file, JSON.stringify({ hotwords: ["Pi"], projects: { App: ["ABC"], other: ["D"] } }));
	return { file, read: () => loadConfig(file).config };
}

async function run(file: string, actions: (string | boolean | undefined)[], quick = false) {
	const errors: string[] = [];
	const ui: Parameters<typeof settings>[0] = {
		async select(title, items) {
			const action = actions.shift();
			if (action === undefined) return;
			const choice = items.find(option => option.startsWith(String(action)));
			assert.ok(choice, `${title} has no option ${action}`);
			return choice;
		},
		async input() {
			const value = actions.shift();
			if (typeof value !== "boolean") return value;
			assert.fail("Unexpected confirm");
		},
		async confirm() { return actions.shift() === true; },
		notify(message, level) { if (level === "error") errors.push(message); },
	};
	if (quick) await addRule(ui, file);
	else await settings(ui, file, "work/app", "f8", async () => assert.fail("Unexpected transcript"));
	assert.deepEqual(actions, []);
	return errors;
}

test("term add, edit, reorder and confirmed removal stay in their intended scope", async () => {
	const { file, read } = fixture();
	const errors = await run(file, ["个人术语", "＋", "Python", "2.", "移到最前", undefined,
		"项目术语", "1.", "编辑", "Local", "1.", "删除", false, undefined]);
	assert.deepEqual(errors, []);
	assert.deepEqual(read().hotwords, ["Pi", "Python"]);
	assert.deepEqual(read().projects, { App: ["Local"], other: ["D"] });
	await run(file, ["项目术语", "1.", "删除", true]);
	assert.deepEqual(read().projects, { App: [], other: ["D"] });
});

test("cancel at any rule prompt leaves the file byte-for-byte unchanged", async () => {
	const { file } = fixture();
	const before = readFileSync(file);
	const actions = ["拍森", "Python", "同一句", "脚本，代码"];
	for (let i = 0; i <= actions.length; i++) {
		await run(file, actions.slice(0, i), true);
		assert.deepEqual(readFileSync(file), before);
	}
	await run(file, [...actions, true], true);
	assert.deepEqual(loadConfig(file).config.rules, [{ from: "拍森", to: "Python", when: ["脚本", "代码"] }]);
});

test("manage direct and conditional rules; deleting requires confirmation", async () => {
	const { file, read } = fixture();
	assert.deepEqual(await run(file, ["自定义", "＋", "库德", "Code", "直接", true,
		"1.", "编辑", "", "Cursor", "同一句", "打开,使用", true, "1.", "删除", false]), []);
	assert.deepEqual(read().rules, [{ from: "库德", to: "Cursor", when: ["打开", "使用"] }]);
	await run(file, ["自定义", "1.", "删除", true]);
	assert.deepEqual(read().rules, []);
});

test("time limits, shortcut and normalization persist, invalid edits do not", async () => {
	const { file, read } = fixture();
	const errors = await run(file, ["最长", "10", "最长", "200", "模型", "0", "录音快捷键", "F7", "功能键", "完成"]);
	assert.equal(errors.length, 1);
	assert.match(errors[0], /120/);
	assert.equal(read().maxSeconds, 10);
	assert.equal(read().idleSeconds, 0);
	assert.equal(read().shortcut, "f7");
	assert.equal(read().normalizeFunctionKeys, false);
});
