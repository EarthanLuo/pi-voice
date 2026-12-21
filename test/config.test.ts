import assert from "node:assert/strict";
import { mkdirSync, mkdtempSync, readFileSync, writeFileSync } from "node:fs";
import { join } from "node:path";
import test from "node:test";
import { loadConfig, parseConfig, saveConfig, projectName } from "../src/config.ts";

function fixture() {
	mkdirSync("outputs", { recursive: true });
	return join(mkdtempSync("outputs/config-"), "voice.json");
}

test("old config keeps other projects and unrelated keys; no changes until explicit save", () => {
	const path = fixture();
	const original = '\uFEFF{"hotwords":["Pi"],"projects":{"MyApp":["DB"]},"custom":7}';
	writeFileSync(path, original);
	const { config, source } = loadConfig(path);
	assert.equal(readFileSync(path, "utf8"), original);
	assert.equal(config.shortcut, "f8");
	assert.equal(config.normalizeFunctionKeys, true);
	assert.equal(projectName(config, "work/myapp"), "MyApp");
	config.rules.push({ from: "语言", to: "语研", when: ["项目"] });
	saveConfig(path, source, config);
	assert.deepEqual(loadConfig(path).config, config);
	assert.equal(JSON.parse(readFileSync(path, "utf8")).custom, 7);
});

test("a stale editor cannot overwrite a newer edit or invalid JSON", () => {
	const path = fixture();
	const first = loadConfig(path);
	const saved = saveConfig(path, first.source, { ...first.config, hotwords: [] });
	assert.throws(() => saveConfig(path, first.source, first.config), /别处修改/);
	assert.deepEqual(loadConfig(path).config.hotwords, []);
	writeFileSync(path, "{");
	assert.throws(() => loadConfig(path), /JSON/);
	assert.throws(() => saveConfig(path, saved.source, first.config));
	assert.equal(readFileSync(path, "utf8"), "{");
});

test("rules have nonempty distinct sides, bounded conditions and unique match keys", () => {
	const rule = { from: "派", to: "Pi", when: ["扩展", "插件"] };
	for (const input of [{ from: " ", to: "a" }, { from: "a", to: "a" }, { ...rule, when: ["\x1b"] },
		{ ...rule, when: ["x".repeat(33)] }, { ...rule, when: Array(9).fill("词") }]) {
		assert.throws(() => parseConfig({ rules: [input] }));
	}
	assert.throws(() => parseConfig({ rules: [rule, { ...rule, when: ["插件", "扩展"] }] }), /相同/);
	for (const invalid of [{ hotwords: ["x,y"] }, { hotwords: [" "] }, { projects: { a: 0 } }, { shortcut: "enter" },
		{ normalizeFunctionKeys: "false" }, { maxSeconds: 121 }, { idleSeconds: -1 }]) assert.throws(() => parseConfig(invalid));
});
