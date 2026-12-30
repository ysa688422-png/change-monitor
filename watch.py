"""Foreground snapshot checks. Only count summaries go to the console."""

import argparse
from datetime import datetime, timezone
from http.client import HTTPException
import json
from pathlib import Path
import sys
import time

import fetch_page
import monitor


def options(argv):
    parser = argparse.ArgumentParser(description="检查本地文件或指定的公开 HTTPS 页面，默认只运行一次")
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--file", type=Path, help="一个本地 UTF-8 文件")
    source.add_argument("--url", help="一个不含参数的公开 HTTPS 地址")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--once", action="store_true", help="只检查一次，随后退出")
    mode.add_argument("--interval", type=int, metavar="SECONDS", help="在前台重复检查，间隔 60 至 86400 秒")
    parser.add_argument("--source-id", help="同一来源不同快照的固定代号")
    parser.add_argument("--ignore-prefix", action="append", default=[], help="忽略行前缀，可重复")
    parser.add_argument("--store", type=Path, default=Path(".monitor"))
    args = parser.parse_args(argv)
    if args.url is not None and not args.url.strip():
        parser.error("请明确指定公开 HTTPS 地址")
    if args.source_id is not None and not args.source_id.strip():
        parser.error("来源代号不能为空")
    if args.interval is not None and not 60 <= args.interval <= 86400:
        parser.error("间隔应在 60 至 86400 秒内")
    return args


def run_once(args):
    if args.file is not None:
        kind = "file"
        source = args.source_id or str(args.file.resolve())
        text = monitor.read_local(args.file)
        html = args.file.suffix.lower() in (".html", ".htm")
    else:
        kind = "url"
        source = args.source_id or args.url
        text, html = fetch_page.fetch(args.url)

    message = None

    def save_alert(key, counts):
        nonlocal message
        added, changed, removed = counts
        stamp = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
        message = (f"{stamp} · 来源 {key[:12]} · 新增 {added} 条，"
                   f"变更 {changed} 条，撤销 {removed} 条。")
        monitor.atomic_write(args.store / "alerts" / (key + ".md"), "# 变化提醒\n\n" + message + "\n")

    # Never persist an address or a path as the visible name of a source.
    identity = json.dumps(["watch", kind, "alias" if args.source_id else "target", source])
    monitor.check(text, identity, is_html=html, ignore_prefixes=args.ignore_prefix,
                  store=args.store, on_change=save_alert)
    return message


def main(argv=None):
    args = options(argv)
    failures = 0
    try:
        while True:
            try:
                message = run_once(args)
            except (OSError, ValueError, HTTPException):
                failures += 1
                print(f"检查失败，保留原基线。连续失败 {failures} 次。", file=sys.stderr)
                if not args.interval or failures >= 3:
                    return 1
            else:
                failures = 0
                if message:
                    print(message, flush=True)
                if not args.interval:
                    return 0
            time.sleep(args.interval)
    except KeyboardInterrupt:
        return 130


if __name__ == "__main__":
    sys.exit(main())
