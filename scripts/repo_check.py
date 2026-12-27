#!/usr/bin/env python3
"""仓库 / 技能包发布门禁（纯标准库）。

检查：
  1. SKILL.md 的 Agent Skills frontmatter（name/description/compatibility/license/metadata.version）；
  2. SKILL.md 行数 <= 500；
  3. 文档里引用的 references/*.md、scripts/*.py 是否全部存在（无死链）；
  4. 隐私与产物残留：本机用户路径、工程 UUID 示例、记忆文件、缓存、EDA 工程、压缩包；
  5. 结构完整性：README.md、LICENSE、references/、scripts/ 存在。

退出码：0 = 全部通过；1 = 有错误。用法：python scripts/repo_check.py
"""
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ERRORS = []
CHECKS = 0

SKIP_DIRS = {".git", "dist", "__pycache__", ".pcb-memory", ".venv", "venv", ".idea", ".vscode"}
TEXT_EXT = {".md", ".py", ".txt", ".yml", ".yaml", ".cff", ".toml"}
PRIVACY_PATTERNS = [
    (re.compile(r"[A-Za-z]:[\\/]Users[\\/][^\\/\s]+", re.I), "本机 Windows 用户路径"),
    (re.compile(r"(?:^|[\s`\"'(])(?:/home/|/Users/)[A-Za-z0-9_.-]+"), "本机 Unix 用户路径"),
    (re.compile(r"AppData[\\/](?:Local|Roaming)", re.I), "本机 AppData 路径"),
    (re.compile(r"Baidu" r"Netdisk", re.I), "本机网盘路径"),
    (re.compile(r"\b[0-9a-f]{16,32}@"), "疑似真实工程 tabId/UUID 示例"),
]


def _utf8_stdio():
    for s in (sys.stdout, sys.stderr):
        try:
            s.reconfigure(encoding="utf-8")
        except Exception:
            pass


def _check(cond, msg):
    global CHECKS
    CHECKS += 1
    if not cond:
        ERRORS.append(msg)
    return cond


def _frontmatter(text):
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        return None, None
    for i in range(1, len(lines)):
        if lines[i].strip() == "---":
            fm, nested = {}, {}
            cur = None
            for ln in lines[1:i]:
                if not ln.strip() or ln.lstrip().startswith("#"):
                    continue
                if ln[:1] in (" ", "\t"):
                    if cur:
                        m = re.match(r"^\s+([A-Za-z0-9_-]+):\s*(.*)$", ln)
                        if m:
                            nested.setdefault(cur, {})[m.group(1)] = m.group(2).strip().strip('"\'')
                    continue
                m = re.match(r"^([A-Za-z0-9_-]+):\s*(.*)$", ln)
                if m:
                    cur = m.group(1)
                    fm[cur] = m.group(2).strip()
            return fm, nested
    return None, None


def check_skill():
    path = os.path.join(ROOT, "SKILL.md")
    if not _check(os.path.isfile(path), "缺少 SKILL.md"):
        return None, None
    text = open(path, encoding="utf-8").read()
    lines = text.splitlines()
    fm, nested = _frontmatter(text)
    if not _check(fm is not None, "SKILL.md 缺少合法 YAML frontmatter"):
        return None, lines
    name = fm.get("name", "").strip('"\'')
    _check(bool(re.match(r"^[a-z0-9]+(?:-[a-z0-9]+)*$", name)) and len(name) <= 64,
           "name 必须为 1-64 字符的小写 kebab-case：%r" % name)
    _check(name == os.path.basename(ROOT), "name(%s) 应与技能目录名(%s)一致" % (name, os.path.basename(ROOT)))
    desc = fm.get("description", "").strip('"\'')
    _check(1 <= len(desc) <= 1024, "description 长度需在 1..1024：%d" % len(desc))
    _check("<" not in desc and ">" not in desc, "description 不应包含 XML 标签字符")
    comp = fm.get("compatibility", "").strip('"\'')
    _check(len(comp) <= 500, "compatibility 长度需 <=500：%d" % len(comp))
    _check(bool(fm.get("license", "").strip('"\'')), "frontmatter 缺少 license")
    ver = (nested.get("metadata") or {}).get("version", "")
    _check(bool(re.match(r"^\d+\.\d+\.\d+$", ver)), "metadata.version 应为 X.Y.Z：%r" % ver)
    _check(len(lines) <= 500, "SKILL.md 行数 %d 超过 500" % len(lines))
    _check(len(lines) > 20, "SKILL.md 内容过短")
    return fm, lines


def check_structure():
    for rel in ("README.md", "LICENSE", "NOTICE.md", "DISCLAIMER.md", "CHANGELOG.md",
                "CONTRIBUTING.md", "SECURITY.md", "requirements.txt",
                "references", "scripts"):
        _check(os.path.exists(os.path.join(ROOT, rel)), "缺少必要文件/目录：%s" % rel)
    lic = ""
    if os.path.isfile(os.path.join(ROOT, "LICENSE")):
        lic = open(os.path.join(ROOT, "LICENSE"), encoding="utf-8").read()
    _check("Apache License" in lic and "Version 2.0" in lic, "LICENSE 不是完整 Apache-2.0 文本")
    return lic


def check_refs():
    dead = []
    scanned = 0
    for dp, dn, fn in os.walk(ROOT):
        dn[:] = [d for d in dn if d not in SKIP_DIRS and not d.startswith(".")]
        for f in fn:
            if not f.lower().endswith((".md", ".py")):
                continue
            p = os.path.join(dp, f)
            rel = os.path.relpath(p, ROOT).replace("\\", "/")
            if rel.startswith(".github/"):
                continue
            scanned += 1
            t = open(p, encoding="utf-8").read()
            for m in set(re.findall(r"(?:references|scripts)/[A-Za-z0-9_.\-]+\.(?:md|py)", t)):
                if not os.path.exists(os.path.join(ROOT, m)):
                    dead.append("%s -> %s" % (rel, m))
    _check(not dead, "存在死引用：%s" % "; ".join(sorted(dead)[:8]))
    return scanned


def check_privacy_and_artifacts():
    bad = []
    for dp, dn, fn in os.walk(ROOT):
        rel_dir = os.path.relpath(dp, ROOT).replace("\\", "/")
        if rel_dir == "dist" or rel_dir.startswith("dist/"):
            dn[:] = []
            continue
        dn[:] = [d for d in dn if d not in SKIP_DIRS]
        for d in list(dn):
            if d == "__pycache__":
                bad.append(os.path.join(rel_dir, d))
        for f in fn:
            p = os.path.join(dp, f)
            rel = os.path.relpath(p, ROOT).replace("\\", "/")
            if f.endswith(".pyc"):
                bad.append(rel + " (pyc)")
            if rel_dir == "." and (f in ("habits.json", "project.json", "review-log.md", "PROFILE.md")
                                   or f.endswith((".zip", ".skill", ".eprj", ".eprj2", ".epro"))):
                bad.append(rel + " (不应位于仓库根)")
            if os.path.splitext(f)[1].lower() in TEXT_EXT:
                try:
                    t = open(p, encoding="utf-8").read()
                except Exception:
                    continue
                for rx, label in PRIVACY_PATTERNS:
                    m = rx.search(t)
                    if m:
                        bad.append("%s: %s (%r)" % (rel, label, m.group(0)[:36]))
    _check(not bad, "隐私/产物残留：%s" % "; ".join(bad[:10]))
    _check(not os.path.isdir(os.path.join(ROOT, ".pcb-memory")), "技能目录不应存在 .pcb-memory")
    _check(not os.path.isfile(os.path.join(ROOT, "scripts", "habits.json")), "技能目录不应存在 habits.json")


def main():
    _utf8_stdio()
    fm, lines = check_skill()
    check_structure()
    scanned = check_refs()
    check_privacy_and_artifacts()
    if ERRORS:
        print("REPO CHECK FAILED (%d 项错误 / %d 项检查):" % (len(ERRORS), CHECKS))
        for e in ERRORS:
            print("  -", e)
        return 1
    ver = ((fm or {}).get("_") or "")
    nref = len([x for x in os.listdir(os.path.join(ROOT, "references")) if x.endswith(".md")])
    nscript = len([x for x in os.listdir(os.path.join(ROOT, "scripts")) if x.endswith(".py")])
    print("REPO CHECK OK: %d 项检查通过 | SKILL.md %d 行 | references %d 篇 | scripts %d 个 | 扫描文本 %d 个"
          % (CHECKS, len(lines or []), nref, nscript, scanned))
    return 0


if __name__ == "__main__":
    sys.exit(main())
