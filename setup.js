"use strict";
const get = id => document.getElementById(id);
const app = document.body.dataset.app;
const windows = /^\/[a-z]:\//i.test(location.pathname);
const dir = decodeURIComponent(location.pathname.slice(0, location.pathname.lastIndexOf("/") + 1));
const file = dir + "mcp/server.cjs";
const server = windows ? file.slice(1).replaceAll("/", "\\") : file;
const display = location.hash === "#example";
const local = location.protocol === "file:" && !location.host && !/[\x00-\x1f\x7f\u202a-\u202e\u2066-\u2069]/.test(server);
const path = display || !local ? "/path/to/" + app + "/mcp/server.cjs" : server;
const quoted = "'" + (windows ? path.replaceAll("'", "''") : path.replaceAll("'", "'\\''")) + "'";
const choices = {
  codex: ["在终端执行一次这条命令，然后重新打开客户端。", "codex mcp add " + app + " -- node " + quoted],
  claude: ["在终端执行一次，配置对当前用户生效。", "claude mcp add --transport stdio --scope user " + app + " -- node " + quoted],
  cursor: ["合并到 .cursor/mcp.json 的 mcpServers 中，请保留已有配置。",
    JSON.stringify({mcpServers:{[app]:{command:"node",args:[path]}}}, null, 2)],
  generic: ["适用于支持本机标准输入输出的客户端。路径为单独一个参数。",
    "名称  " + app + "\n类型  stdio\n命令  node\n参数  " + path],
};
function show(id) {
  for (const key of Object.keys(choices)) get(key).setAttribute("aria-pressed", String(id === key));
  const [hint, code] = choices[id];
  get("hint").textContent = hint + (windows && ["claude", "codex"].includes(id) ? " 请使用 PowerShell。" : "");
  get("command").textContent = code;
  get("status").textContent = display || !local ? "示例路径，使用前请换为实际路径" : "含本地路径，请勿分享配置截图";
  get("copy").disabled = !local || display;
}
for (const key of Object.keys(choices)) get(key).onclick = () => show(key);
get("copy").onclick = async () => {
  try {
    await navigator.clipboard.writeText(get("command").textContent);
    get("status").textContent = "已复制，请核对路径后使用";
  } catch {
    const range = document.createRange();
    range.selectNodeContents(get("command"));
    window.getSelection().removeAllRanges();
    window.getSelection().addRange(range);
    get("status").textContent = "请手动复制选中的内容";
  }
};
show("codex");
