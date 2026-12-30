"use strict";
const { test } = require("node:test");
const assert = require("node:assert/strict");
const { spawnSync } = require("node:child_process");
const { join } = require("node:path");
const root = process.env.TEST_BUNDLE || join(__dirname, "..");
const manifest = require(join(root, "manifest.json"));
const names = ["change_demo","compare_text","check_local_changes"];

function exchange(messages) {
  const proc = spawnSync(process.execPath, [join(root, manifest.server.entry_point)], {
    input: messages.map(m => typeof m === "string" ? m : JSON.stringify({jsonrpc:"2.0", ...m})).join("\n") + "\n",
    encoding: "utf8", timeout: 8000, env: { ...process.env, CHANGE_FILE: "" },
  });
  assert.equal(proc.status, 0, proc.stderr);
  assert.equal(proc.stderr, "");
  return proc.stdout.trim().split("\n").map(s => JSON.parse(s));
}
const init = {id: 0, method:"initialize", params:{protocolVersion:"2025-06-18", capabilities:{},
  clientInfo:{name:"demo",version:"1.0"}}};
const ready = {method:"notifications/initialized"};

test("MCP initialization, discovery and offline example via stdio", () => {
  const [hello,list,result,ping] = exchange([init, ready, {id:"a",method:"tools/list"},
    {id:2,method:"tools/call",params:{name:names[0],arguments:{}}}, {id:3,method:"ping"}]);
  assert.equal(hello.id, 0);
  assert.equal(hello.result.protocolVersion, "2025-06-18");
  assert.equal(hello.result.serverInfo.name, manifest.name);
  assert.deepEqual(list.result.tools.map(t=>t.name), names);
  assert.equal(result.result.content[0].type, "text");
  const demo = JSON.parse(result.result.content[0].text);
  assert.deepEqual(demo.counts, {added:1,changed:1,removed:1});
  assert.deepEqual(ping.result, {});
});

test("invalid data and unknown arguments fail closed without echoing a path", () => {
  const rows = exchange(["{", {id:1,method:"tools/list"},init,ready,
    {id:2,method:"tools/call",params:{name:names.at(-1),arguments:{path:"private-fixture"}}},
    {id:3,method:"tools/call",params:{name:names.at(-1)}},
    {id:4,method:"tools/call",params:{name:"unknown"}}]);
  assert.equal(rows[0].error.code,-32700);
  assert.equal(rows[1].error.code,-32002);
  assert.ok(rows[3].result.isError && rows[4].result.isError);
  assert.equal(rows[5].error.code,-32602);
  assert.ok(!JSON.stringify(rows).includes("private-fixture"));
});
