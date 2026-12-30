#!/usr/bin/env node
"use strict";

// Local MCP over stdio. One JSON-RPC message per line, no listening port.
const { once } = require("node:events");
const { tools, call } = require("./tools.cjs");
const { name, version } = require("../manifest.json");
const versions = ["2025-11-25", "2025-06-18", "2025-03-26", "2024-11-05"];
let initialized = false;
const object = value => value !== null && typeof value === "object" && !Array.isArray(value);

function error(code, message, id = null) {
  return { jsonrpc: "2.0", id, error: { code, message } };
}

async function respond(line) {
  let request;
  try { request = JSON.parse(line); } catch { return error(-32700, "Parse error"); }
  if (!object(request) || request.jsonrpc !== "2.0" || typeof request.method !== "string") {
    return error(-32600, "Invalid request");
  }
  if (!Object.hasOwn(request, "id")) return;
  const { id, method, params = {} } = request;
  if (typeof id !== "string" && !Number.isSafeInteger(id)) return error(-32600, "Invalid id");
  if (!object(params)) return error(-32602, "Invalid params", id);
  const ok = result => ({ jsonrpc: "2.0", id, result });

  if (method === "ping") return ok({});
  if (method === "initialize") {
    if (initialized) return error(-32600, "Already initialized", id);
    if (typeof params.protocolVersion !== "string") return error(-32602, "Missing protocolVersion", id);
    initialized = true;
    const protocolVersion = versions.includes(params.protocolVersion) ? params.protocolVersion : versions[0];
    return ok({ protocolVersion, capabilities: { tools: {} }, serverInfo: { name, version } });
  }
  if (!initialized) return error(-32002, "Initialize first", id);
  if (method === "tools/list") return ok({ tools });
  if (method !== "tools/call") return error(-32601, "Method not found", id);
  if (!tools.some(tool => tool.name === params.name)) return error(-32602, "Unknown tool", id);
  if (params.arguments !== undefined && !object(params.arguments)) return error(-32602, "Invalid arguments", id);
  try {
    const output = await call(params.name, params.arguments);
    return ok({ content: [{ type: "text", text: JSON.stringify(output) }] });
  } catch (err) {
    // Never send native filesystem exceptions or stack traces to the client.
    const text = err?.constructor === Error && !err.code && /^[\u4e00-\u9fff]/u.test(err.message)
      ? err.message : "无法完成操作，请检查参数和本地配置。";
    return ok({ isError: true, content: [{ type: "text", text }] });
  }
}

async function send(value) {
  if (value && !process.stdout.write(JSON.stringify(value) + "\n")) await once(process.stdout, "drain");
}

async function run() {
  process.stdin.setEncoding("utf8");
  let line = "", discard = false;
  const max = 8 * 1024 * 1024;
  for await (const chunk of process.stdin) {
    let start = 0;
    while (start < chunk.length) {
      const end = chunk.indexOf("\n", start);
      if (!discard) {
        line += chunk.slice(start, end < 0 ? chunk.length : end);
        if (line.length > max) { line = ""; discard = true; }
      }
      if (end < 0) break;
      if (discard) await send(error(-32600, "Message too large"));
      else if (line.trim()) await send(await respond(line));
      line = "";
      discard = false;
      start = end + 1;
    }
  }
}

process.stdout.on("error", () => process.exit(1));
run().catch(() => { process.exitCode = 1; });
