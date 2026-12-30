"use strict";

const limit = 500 * 1024;
const clean = text => text.trim().replace(/\s+/gu, " ");

function normalize(text, prefix = "") {
  if (typeof text !== "string" || text.includes("\0") || typeof prefix !== "string") {
    throw new Error("请检查正文与忽略前缀。");
  }
  if (text.length > limit || Buffer.byteLength(text, "utf8") > limit) {
    throw new Error("正文超过 500 KiB，请缩短输入。");
  }
  const skip = clean(prefix);
  const rows = new Set();
  for (const line of text.split(/\r\n|[\r\n\v\f\u001c-\u001e\u0085\u2028\u2029]/u)) {
    const value = clean(line);
    if (value && !(skip && value.startsWith(skip))) rows.add(value);
    if (rows.size > 10000) throw new Error("去重后超过 10,000 行，请缩短输入。");
  }
  if (!rows.size) throw new Error("没有有效正文，请检查输入和忽略前缀。");
  return [...rows];
}

// Mark repeated labels before comparing, even if one of their values is unchanged.
function fields(rows) {
  const map = new Map();
  for (const row of rows) {
    const match = /^([^：:]{1,48})(?:：|: ) *\S/u.exec(row);
    if (!match) continue;
    const name = match[1].trim();
    map.set(name, map.has(name) ? null : row);
  }
  return map;
}

function compare(before, after) {
  const old = fields(before), current = fields(after);
  const added = new Set(after), removed = new Set(before), changed = [];
  for (const row of before) {
    if (added.delete(row)) removed.delete(row);
  }
  for (const name of [...old.keys()].sort()) {
    const from = old.get(name), to = current.get(name);
    if (removed.has(from) && added.has(to)) {
      removed.delete(from);
      added.delete(to);
      changed.push([from, to]);
    }
  }
  return { added: [...added].sort(), changed, removed: [...removed].sort() };
}

module.exports = { normalize, compare, limit };
