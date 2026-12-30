"use strict";

const { test } = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const entry = require.resolve("../mcp/tools.cjs");

// Each instance simulates an independent server startup.
function instance(source = "") {
  const saved = process.env.CHANGE_FILE;
  try {
    process.env.CHANGE_FILE = source;
    delete require.cache[entry];
    return require(entry);
  } finally {
    if (saved === undefined) delete process.env.CHANGE_FILE;
    else process.env.CHANGE_FILE = saved;
  }
}
const { tools, call } = instance();
const empty = { added: 0, changed: 0, removed: 0 };
const check = () => call("check_local_changes");
const compare = (before, after, extra = {}) => call("compare_text", { before, after, ...extra });

test("advertise only three closed schemas and run demo without configuration", () => {
  assert.deepEqual(tools.map(t => t.name), ["change_demo", "compare_text", "check_local_changes"]);
  for (const tool of tools) assert.equal(tool.inputSchema.additionalProperties, false);
  assert.deepEqual(call("change_demo").counts, { added: 1, changed: 1, removed: 1 });
  assert.throws(check, /CHANGE_FILE/);
});

test("no extra keys, invalid inputs, or path overrides", () => {
  for (const name of tools.map(t => t.name)) {
    for (const args of [null, [], 0, "x", { path: "fixture" }, { CHANGE_FILE: "fixture" },
      { before: "a", after: "b", url: "fixture" }, JSON.parse('{"__proto__":"fixture"}')]) {
      assert.throws(() => call(name, args), e => !e.message.includes("fixture"));
    }
  }
  assert.throws(() => call("fixture"), e => !e.message.includes("fixture"));
  assert.throws(() => call("compare_text", { before: "a" }));
  for (const bad of [" ", "\0", "\ud800", {}, [], null, undefined]) {
    assert.throws(() => compare(bad, "text"));
    assert.throws(() => compare("text", bad));
  }
  for (const bad of [false, 1, "a\nb", "x".repeat(129)]) {
    assert.throws(() => compare("a", "b", { ignore_prefix: bad }));
  }
});

test("normalize line order, whitespace, duplicates, and one literal prefix", () => {
  const result = compare("甲  乙\n丙\n时间 周一\n丙", "丙\r\n甲\t乙\n时间 周二", { ignore_prefix: "时间" });
  assert.equal(result.status, "unchanged");
  assert.deepEqual(result.counts, empty);
  assert.throws(() => compare("时间 周一", "丙", { ignore_prefix: "时间" }));
});

test("match unique labels only, without treating time as a label", () => {
  const result = compare("展品：甲\n展品：乙\n开放: 早\n09:00", "展品：甲\n展品：丙\n开放: 晚\n09:30");
  assert.equal(result.status, "changed");
  assert.deepEqual(result.counts, { added: 2, changed: 1, removed: 2 });
  assert.deepEqual(result.detail.changed, [["开放: 早", "开放: 晚"]]);
  assert.match(result.notice, /不可信/);
});

test("cap excerpts without cutting a Unicode character or undercounting", () => {
  const lines = label => Array.from({ length: 9 }, (_, i) =>
    i + label + "🌙".repeat(180) + "\n字段" + i + "：" + label + "星".repeat(180)).join("\n");
  const result = compare(lines("甲"), lines("乙"));
  assert.deepEqual(result.counts, { added: 9, changed: 9, removed: 9 });
  for (const rows of Object.values(result.detail)) {
    assert.equal(rows.length, 5);
    for (const row of rows.flat()) {
      assert.equal(Array.from(row).length, 120);
      assert.doesNotMatch(row, /[\ud800-\udfff]/u);
    }
  }
});

test("500 KiB of UTF-8 and 10,000 distinct lines are inclusive limits", () => {
  const max = "你".repeat(170666) + "ab";
  assert.deepEqual(compare(max, max).counts, empty);
  assert.throws(() => compare(max + "a", max), /500 KiB/);
  const rows = Array.from({ length: 10000 }, (_, i) => String(i)).join("\n");
  assert.deepEqual(compare(rows, rows + "\n0").counts, empty);
  assert.throws(() => compare(rows, rows + "\nextra"), /10,000/);
});

// Simulate the complete filesystem boundary. No actual files are opened.
function fixture(t) {
  const filename = path.resolve("fixture.md");
  const server = instance(filename);
  const restarted = instance(filename);
  const state = { data: Buffer.from("场次：上午\n旧公告"), opens: 0, closes: 0 };
  const stat = () => ({
    isFile: () => !state.special, size: state.size ?? BigInt(state.data.length),
    ino: 1n, dev: 2n, mtimeNs: 3n, ctimeNs: 4n,
  });
  let offset;
  t.mock.method(fs, "lstatSync", name => {
    if (name !== filename || state.fail) throw new Error("fixture.md");
    return stat();
  });
  t.mock.method(fs, "openSync", () => { state.opens++; offset = 0; return 42; });
  t.mock.method(fs, "fstatSync", () => state.swapped ? { ...stat(), ino: 99n } : stat());
  t.mock.method(fs, "readSync", (_, dest, start, length) => {
    const n = state.data.copy(dest, start, offset, offset + Math.min(length, 3));
    offset += n;
    return n;
  });
  t.mock.method(fs, "closeSync", () => state.closes++);
  state.run = () => server.call("check_local_changes", {});
  state.restart = () => restarted.call("check_local_changes", {});
  return state;
}

test("configuration is fixed at startup, with only an absolute .txt or .md file", () => {
  for (const name of ["", "fixture.txt", path.resolve("fixture.csv"), "//example.org/fixture.txt"]) {
    const api = instance(name);
    assert.throws(() => api.call("check_local_changes"), /CHANGE_FILE/);
  }
});

test("return counts only, retain baseline on failures, and reset at restart", t => {
  const f = fixture(t);
  assert.deepEqual(f.run(), { status: "baseline", counts: empty });
  for (const bad of [{ special: true }, { fail: true }, { swapped: true },
    { size: 512001n }, { size: 2n }, { size: 100n },
    { data: Buffer.from([255]) }, { data: Buffer.from("  ") }]) {
    Object.assign(f, bad);
    assert.throws(f.run, e => !/fixture|场次|旧公告/.test(e.message));
    delete f[Object.keys(bad)[0]];
    f.data = Buffer.from("场次：下午\n新公告");
  }
  assert.deepEqual(f.run(), { status: "changed", counts: { added: 1, changed: 1, removed: 1 } });
  assert.deepEqual(f.run(), { status: "unchanged", counts: empty });
  assert.deepEqual(f.restart(), { status: "baseline", counts: empty });
  assert.equal(f.opens, f.closes);
});

test("non-regular entries never reach the open call", t => {
  const f = fixture(t);
  f.special = true;
  assert.throws(f.run);
  assert.equal(f.opens, 0);
});
