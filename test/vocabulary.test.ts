import { test } from "node:test";
import assert from "node:assert/strict";
import { vocabulary } from "../src/vocabulary.ts";

test("only this project's terms and recent draft names join personal words", () => {
	const terms = vocabulary("voice.example.json", "work/PI-VOICE", "我在用 OpenCV 和 OpenCV");
	assert.deepEqual(terms.slice(0, 3), ["Qwen3-ASR", "sherpa-onnx", "OpenCV"]);
	assert.ok(terms.includes("OpenCV"));
	assert.ok(!terms.includes("data"));
	assert.equal(terms.filter(x => x === "OpenCV").length, 1);
});

test("limits prompt size even for large pasted drafts", () => {
	const terms = vocabulary("no-config.json", ".", "OldName " + "长".repeat(1000) + " NewName");
	assert.ok(terms.includes("NewName"));
	assert.ok(!terms.includes("OldName"));
	assert.ok(Buffer.byteLength(terms.join(",")) <= 120);
});
