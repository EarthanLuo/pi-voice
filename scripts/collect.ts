import { spawnSync } from "node:child_process";
import { homedir } from "node:os";
import { join } from "node:path";
import { loadConfig } from "../src/config.ts";
import { vocabulary } from "../src/vocabulary.ts";

const agent = process.env.PI_CODING_AGENT_DIR || join(homedir(), ".pi", "agent");
const { config } = loadConfig(join(agent, "voice.json"));
const { rules, normalizeFunctionKeys, maxSeconds } = config;
const start = { type: "start", id: 1, hotwords: vocabulary(config, process.cwd(), ""), rules, normalizeFunctionKeys, maxSeconds };
const child = spawnSync(join(process.cwd(), ".venv", "Scripts", "python.exe"), ["-E", "-s", "-X", "utf8", "-m", "backend.collect"], {
  input: JSON.stringify(start), stdio: ["pipe", "inherit", "inherit"],
});
if (child.error) throw child.error;
process.exitCode = child.status ?? 1;
