"""Compare text snapshots from a single source. No network or scheduler."""

import argparse
from collections import defaultdict
import hashlib
from html.parser import HTMLParser
import json
import os
from pathlib import Path
import re
import sys
import tempfile

MAX_BYTES = 2 * 1024 * 1024
MAX_LINES = 20_000
EXAMPLES = Path(__file__).resolve().parent / "examples"


class BodyText(HTMLParser):
    """Preserve simple block boundaries but ignore navigation and scripts."""

    skip = set("head nav footer aside script style noscript template svg".split())
    blocks = set(("p div section article main li h1 h2 h3 h4 h5 h6 "
                  "tr br hr dt dd blockquote pre address").split())

    def __init__(self):
        super().__init__()
        self.parts = []
        self.hidden = []

    def handle_starttag(self, tag, attrs):
        if tag in self.skip:
            self.hidden.append(tag)
        elif not self.hidden and tag in self.blocks:
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if self.hidden:
            if tag == self.hidden[-1]:
                self.hidden.pop()
        elif tag in self.blocks:
            self.parts.append("\n")
        elif tag in ("td", "th"):
            self.parts.append(" ")

    def handle_data(self, data):
        if not self.hidden:
            self.parts.append(re.sub(r"\s+", " ", data))


def extract_text(text: str, *, is_html: bool = False) -> str:
    if not isinstance(text, str) or "\0" in text or len(text.encode()) > MAX_BYTES:
        raise ValueError("请提供不超过 2 MiB 的 UTF-8 正文")
    text = text.lstrip("\ufeff")
    if is_html:
        parser = BodyText()
        parser.feed(text)
        parser.close()
        if parser.hidden:
            raise ValueError("HTML 结构不完整")
        text = "".join(parser.parts)
    return text


def normalize(line):
    return " ".join(line.split())


def keyed(rows):
    groups = defaultdict(list)
    for row in rows:
        # Only pair lines with one unique label in each complete snapshot.
        match = re.match(r"^([^：:]{1,48}?)(?:：|:\s+)\s*\S", row)
        if match:
            groups[match[1].strip()].append(row)
    return {k: v[0] for k, v in groups.items() if len(v) == 1}


def clip(row):
    return row if len(row) <= 120 else row[:119] + "…"


def report(before, after):
    return _report_details(before, after)[0]


def _report_details(before, after):
    title = "# 变化摘要\n\n"
    if before is None:
        return title + f"首次建立基线，共记录 {len(after)} 条。\n", None
    added = set(after) - set(before)
    removed = set(before) - set(after)
    old, new = keyed(before), keyed(after)
    changed = []
    for key in sorted(old.keys() & new.keys()):
        if old[key] in removed and new[key] in added:
            removed.remove(old[key])
            added.remove(new[key])
            changed.append(f"{clip(old[key])} → {clip(new[key])}")
    if not (added or removed or changed):
        return title + "未发现实质变化。\n", None
    groups = [("新增", sorted(added)), ("变更", changed), ("撤销", sorted(removed))]
    result = title + "，".join(f"{name} {len(items)} 条" for name, items in groups) + "。\n"
    for name, items in groups:
        if not items:
            continue
        result += f"\n## {name}\n\n"
        for item in items[:5]:
            # Markdown indented code keeps untrusted links and HTML inert.
            result += "    " + (item if name == "变更" else clip(item)) + "\n"
        if len(items) > 5:
            result += f"\n另有 {len(items) - 5} 条未展开。\n"
    return result, (len(added), len(changed), len(removed))


def atomic_write(path, data):
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as temp:
        pending = Path(temp.name)
        try:
            temp.write(data.encode())
            temp.flush()
            os.fsync(temp.fileno())
            temp.close()
            os.replace(pending, path)
        finally:
            pending.unlink(missing_ok=True)


def check(text: str, source_id: str, *, is_html: bool = False,
          ignore_prefixes=(), store=Path(".monitor"), on_change=None) -> str:
    """Compare a complete snapshot, persist the result and return Markdown."""
    if not isinstance(source_id, str) or not source_id.strip():
        raise ValueError("来源标识不能为空")
    prefixes = tuple(sorted({normalize(p) for p in ignore_prefixes}))
    if "" in prefixes:
        raise ValueError("忽略前缀不能为空")
    body = extract_text(text, is_html=is_html)
    rows = {s for line in body.splitlines() if (s := normalize(line)) and not s.startswith(prefixes)}
    if not rows or len(rows) > MAX_LINES:
        raise ValueError("有效正文为空或超过 20,000 条，请检查输入与过滤规则")

    # Separate baselines when the extraction settings change.
    identity = json.dumps([source_id, is_html, prefixes], ensure_ascii=False)
    key = hashlib.sha256(identity.encode()).hexdigest()
    state = Path(store) / "state" / (key + ".json")
    output = Path(store) / "reports" / (key + ".md")
    previous = None
    if state.exists():
        previous = json.loads(state.read_text(encoding="utf-8"))
        if not isinstance(previous, list) or not previous or not all(
            isinstance(x, str) and normalize(x) == x and x for x in previous
        ):
            raise ValueError("历史基线格式异常，请先检查备份")
    digest, counts = _report_details(previous, rows)
    # Polling should preserve the latest useful diff across quiet checks.
    if on_change is None or previous is None or counts is not None:
        atomic_write(output, digest)
    if counts is not None and on_change is not None:
        # A failed alert write must not advance the baseline.
        on_change(key, counts)
    if previous is None or counts is not None:
        atomic_write(state, json.dumps(sorted(rows), ensure_ascii=False) + "\n")
    return digest


def read_local(path):
    if not path.is_file():
        raise ValueError("请提供本地普通文件")
    with path.open("rb") as stream:
        data = stream.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise ValueError("文件超过 2 MiB")
    return data.decode("utf-8-sig")


def demo():
    with tempfile.TemporaryDirectory() as directory:
        options = dict(source_id="exhibit", is_html=True, ignore_prefixes=["更新于"], store=directory)
        check(read_local(EXAMPLES / "before.html"), **options)
        return check(read_local(EXAMPLES / "after.html"), **options)


def main():
    parser = argparse.ArgumentParser(description="对比本地保存的两个版本，每次运行一次")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("demo", help="用两份虚构展馆公告离线演示")
    run = commands.add_parser("check", help="检查一个 UTF-8 文件")
    run.add_argument("file", type=Path)
    run.add_argument("--source-id", help="同一来源的不同文件共用此标识")
    run.add_argument("--ignore-prefix", action="append", default=[], help="忽略指定前缀的整行，可重复")
    run.add_argument("--store", type=Path, default=Path(".monitor"), help="状态与报告存放目录")
    args = parser.parse_args()
    try:
        if args.command == "demo":
            result = demo()
        else:
            result = check(read_local(args.file),
                           str(args.file.resolve()) if args.source_id is None else args.source_id,
                           is_html=args.file.suffix.lower() in (".html", ".htm"),
                           ignore_prefixes=args.ignore_prefix, store=args.store)
    except (OSError, ValueError) as error:
        print(f"检查失败，未更新基线。{error}", file=sys.stderr)
        return 1
    print(result, end="")
    return 0


if __name__ == "__main__":
    sys.exit(main())
