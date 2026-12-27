#!/usr/bin/env python3
"""可复现打包脚本（纯标准库）。

产物（默认 dist/）：
  pcb-industrial-design-<version>.zip     zip 根目录直接是 SKILL.md
  pcb-industrial-design-<version>.skill   与 zip 字节一致
  SHA256SUMS.txt                           两个文件的 SHA256

排除：.git / .github / dist / __pycache__ / *.pyc / 本地记忆与个人产物。
打包前先跑 repo_check.py，未通过不打包。

用法：python scripts/package.py [--out-dir dist] [--no-gate]
"""
import argparse
import hashlib
import os
import re
import shutil
import subprocess
import sys
import time
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
NAME = "pcb-industrial-design"
SKIP_DIRS = {".git", ".github", "dist", "__pycache__", ".pcb-memory", ".venv", "venv", ".idea", ".vscode"}
SKIP_FILES = {"habits.json", "project.json", "review-log.md", "PROFILE.md",
              "SHA256SUMS.txt", ".DS_Store", "Thumbs.db"}


def _utf8_stdio():
    for s in (sys.stdout, sys.stderr):
        try:
            s.reconfigure(encoding="utf-8")
        except Exception:
            pass


def _version():
    t = open(os.path.join(ROOT, "SKILL.md"), encoding="utf-8").read()
    m = re.search(r'^\s+version:\s*"?([0-9]+\.[0-9]+\.[0-9]+)"?\s*$', t, re.M)
    if not m:
        raise SystemExit("无法从 SKILL.md metadata.version 读取版本号")
    return m.group(1)


def _collect():
    files = []
    for dp, dn, fn in os.walk(ROOT):
        dn[:] = [d for d in dn if d not in SKIP_DIRS]
        for f in fn:
            if f in SKIP_FILES or f.endswith((".pyc", ".pyo", ".zip", ".skill")):
                continue
            p = os.path.join(dp, f)
            files.append(os.path.relpath(p, ROOT).replace("\\", "/"))
    return sorted(files)


def _sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def main(argv=None):
    _utf8_stdio()
    ap = argparse.ArgumentParser(description="构建技能包 zip / .skill / SHA256SUMS")
    ap.add_argument("--out-dir", default=os.path.join(ROOT, "dist"))
    ap.add_argument("--no-gate", action="store_true", help="跳过 repo_check（不推荐）")
    a = ap.parse_args(argv)

    if not a.no_gate:
        gate = os.path.join(ROOT, "scripts", "repo_check.py")
        r = subprocess.run([sys.executable, gate], cwd=ROOT)
        if r.returncode != 0:
            print("打包中止：repo_check.py 未通过")
            return 1

    ver = _version()
    files = _collect()
    if "SKILL.md" not in files:
        print("打包中止：未找到 SKILL.md")
        return 1

    out = os.path.abspath(a.out_dir)
    os.makedirs(out, exist_ok=True)
    zpath = os.path.join(out, "%s-%s.zip" % (NAME, ver))
    spath = os.path.join(out, "%s-%s.skill" % (NAME, ver))
    epoch = int(os.environ.get("SOURCE_DATE_EPOCH", "1767225600"))  # 2026-01-01T00:00:00Z
    dt = time.gmtime(max(epoch, 315532800))[:6]                      # zip 要求 >= 1980

    with zipfile.ZipFile(zpath, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for rel in files:
            zi = zipfile.ZipInfo(rel, date_time=dt)
            zi.compress_type = zipfile.ZIP_DEFLATED
            zi.external_attr = 0o644 << 16
            with open(os.path.join(ROOT, rel), "rb") as f:
                z.writestr(zi, f.read())
    shutil.copyfile(zpath, spath)

    lines = ["%s  %s" % (_sha256(zpath), os.path.basename(zpath)),
             "%s  %s" % (_sha256(spath), os.path.basename(spath))]
    with open(os.path.join(out, "SHA256SUMS.txt"), "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(lines) + "\n")

    print("VERSION:", ver)
    print("FILES:", len(files))
    print("ZIP:", zpath, os.path.getsize(zpath), "bytes")
    print("SKILL:", spath, os.path.getsize(spath), "bytes")
    print("SHA256:", lines[0].split()[0])
    print("SUMS:", os.path.join(out, "SHA256SUMS.txt"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
