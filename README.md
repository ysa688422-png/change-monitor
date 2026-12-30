# 信息变化监控

比较两段文字，或检查预先指定的本地文本文件，按新增、变更和撤销分类。支持本地 MCP 对话工具。需要定时检查公开网页时可另用 Python 或 Docker。

**[下载通用 ZIP](https://github.com/ysa688422-png/change-monitor/releases/latest/download/change-monitor.zip)**　·　**[下载 Claude Desktop 扩展包](https://github.com/ysa688422-png/change-monitor/releases/latest/download/change-monitor.mcpb)**　·　[版本与校验值](https://github.com/ysa688422-png/change-monitor/releases/latest)

| 想怎么用 | 第一步 |
| --- | --- |
| Codex、Claude Code、Cursor 等本地 MCP 客户端 | 解压通用 ZIP，双击 `start.html`，选择客户端并复制配置 |
| 支持安装本地扩展的 Claude Desktop | 在扩展管理中导入 `.mcpb` 文件。初次使用可以不选本地文件 |
| 定时检查网页或使用 Docker | [下载项目源码](https://github.com/ysa688422-png/change-monitor/archive/refs/tags/v1.0.0.zip)，按[部署说明](docs/定时部署.md)运行 |

![使用示例路径的本地 MCP 配置向导](docs/connect.png)

## 连接 AI 客户端

在支持本机 MCP 标准输入输出的客户端里添加 `node`，参数是 `mcp/server.cjs` 的绝对路径。需要 Node.js 20 或更新版本，无需 npm 依赖。可以先让 AI 调用 `change_demo` 试用虚构示例。

[安装指南](docs/安装指南.md) · [隐私说明](docs/隐私说明.md) · [定时检查与 Docker 部署](docs/定时部署.md)

| 工具 | 用法 |
| --- | --- |
| `change_demo` | 演示虚构展馆公告的变化，新增、变更和撤销各 1 条 |
| `compare_text` | 比较两段提供给客户端的文字，返回数量和部分原文片段 |
| `check_local_changes` | 首次读取使用者指定的 `CHANGE_FILE` 并在内存中建档，此后仅报告变化数量。进程重启后重新建档 |

文件检查只在调用时进行，定时任务由独立命令行工具运行。本地 MCP 工具不主动联网。AI 客户端可能把结果转发给模型，请先用演示数据。

## 独立使用 Python 监控

比较两次保存的公告、开放时间或活动清单。工具会略过重复内容、空白变化和整行换序，只列出新增、变更和撤销的条目。

[查看示例报告](examples/report.md) · [公开网页检查](docs/网页监控.md) · [对比逻辑](monitor.py)

## 先看一次结果

下载并解压源码，在仓库根目录使用 Python 3.10 或更高版本运行。只用标准库，无需安装依赖。

```sh
python3 monitor.py demo
```

示例离线对比虚构展馆的[第一份公告](examples/before.html)和[第二份公告](examples/after.html)。它使用临时目录，不会改动已有记录。

> 新增 1 条，变更 1 条，撤销 1 条。
>
> - **新增**　讲解活动：行星探索
> - **变更**　开放时间：09:00 至 17:00 → 开放时间：09:00 至 18:00
> - **撤销**　临时展：环形山

## 检查本地文件

把下面的命令依次运行一次。第一条建立基线，第二条输出差异。重复第二条会看到“未发现实质变化”。

```sh
python3 monitor.py check examples/before.html --source-id exhibit --ignore-prefix 更新于
python3 monitor.py check examples/after.html --source-id exhibit --ignore-prefix 更新于
```

换成自己的文件时，支持 UTF-8 纯文本、Markdown 和已下载的 HTML。每次只检查一次。若始终覆盖同一个文件，可省略 `--source-id`，默认使用文件的绝对路径标识来源。

| 参数 | 使用方式 |
| --- | --- |
| `--source-id` | 同一来源的不同文件共用一个固定名称，其他来源另取名称 |
| `--ignore-prefix` | 忽略以指定文字开头的整行，可重复使用 |
| `--store` | 指定本地保存目录。默认是当前工作目录下的 `.monitor/` |

若要直接检查指定的公开 HTTPS 页面，请先看[网页检查说明](docs/网页监控.md)。本地命令不会发起网络请求。

## 如何判断变化

- HTML 会按常见块级元素分行，跳过脚本、样式、导航和页脚。Markdown 按纯文本处理。
- 每行合并连续空白，忽略空行和重复行。两版中都只出现一次的同名字段会配对，例如 `开放时间：上午` 和 `开放时间：下午`。支持中文冒号或英文冒号加空格。
- 普通文本行及同名多值字段按新增和撤销列出。“撤销”仅代表本次输入里缺少这行，重要变动请核对原文。
- 每类展示前 5 条，长行最多展示 120 个字符。总数按完整内容统计。

## 保存位置与限制

`.monitor/state/` 保存规范化后的正文，`.monitor/reports/` 保存各来源的最新 Markdown 报告。文件名由来源标识、HTML 模式和过滤规则共同生成。修改这些设置会使用另一份基线。目录已列入 [Git 忽略规则](.gitignore)，内容是明文，请勿公开。

文件上限为 2 MiB，去重后最多 20,000 条。读取失败、正文为空或历史格式异常时保留原基线。报告和基线分别以临时文件原子替换，请勿同时检查同一来源。页面需能从静态 HTML 提取正文，工具不会执行网页脚本，也不会自动识别内容残缺的快照。

## 运行测试

```sh
python3 -m unittest discover -s tests -v
```

## 测试与打包 MCP 工具

```sh
node --test tests/*.test.cjs
python3 scripts/package.py
```

打包需要 Python 3.10 或更高版本。脚本只打包文件清单里指定的源码和说明，在 `dist/` 生成通用 ZIP、本地 MCPB 扩展包和 SHA-256 校验文件。
