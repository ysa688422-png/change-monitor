"""Build reproducible MCP bundles using an explicit file list and no network."""
import hashlib
import json
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

root = Path(__file__).resolve().parents[1]
out = root / "dist"
out.mkdir(exist_ok=True)
name = json.loads((root / "manifest.json").read_text("utf-8"))["name"]
assert name == "change-monitor"
core = [
    "manifest.json", "mcp/icon.png", "mcp/server.cjs", "mcp/tools.cjs",
    "mcp/compare.js",
]
extras = [
    "start.html", "setup.js", "docs/安装指南.md", "docs/隐私说明.md",
]
hashes = []
for suffix, files in [(".zip", core + extras), (".mcpb", core)]:
    archive = out / (name + suffix)
    with ZipFile(archive, "w") as z:
        for entry in sorted(files):
            path = root / entry
            if path.is_symlink() or path.resolve() != path or not path.is_file():
                raise ValueError("Expected a regular package file")
            info = ZipInfo(entry, (2026, 1, 1, 0, 0, 0))
            info.external_attr = 0o100644 << 16
            z.writestr(info, path.read_bytes(), compress_type=ZIP_DEFLATED)
    with ZipFile(archive) as z:
        assert z.testzip() is None and z.namelist() == sorted(files)
        assert all(z.read(f) == (root / f).read_bytes() for f in files)
    hashes.append(hashlib.sha256(archive.read_bytes()).hexdigest() + "  " + archive.name)
(out / "SHA256SUMS.txt").write_bytes(("\n".join(hashes) + "\n").encode())
