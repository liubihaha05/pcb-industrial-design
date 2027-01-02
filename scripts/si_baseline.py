#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""si_baseline.py — 误差带基准检查：用独立闭式解/恒等式给多导体场解（si_mtl）定带宽

用法：
  python scripts/si_baseline.py check          # 逐锚点检查并打印误差带表
  python scripts/si_baseline.py check --json   # 机器可读
  python scripts/si_baseline.py list           # 只看锚点与来源

判定：
  - 有 band_pct：dev% = (value − reference)/reference×100，落在 [lo, hi] 内才 PASS
  - 有 abs_tol：|value − reference| ≤ abs_tol 才 PASS（用于恒等式参照，如 FEXT=0）
  - pair_identity：比较两个字段的差与 reference_gt 的方向（物理约束）
  带外一律 OUT_OF_BAND，不写成“通过”；锚点仅校准模型偏差，不替代 G3/G4 签核。
"""
import argparse
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
GOLDEN = os.path.join(HERE, "si_golden.json")


def _utf8():
    for s in (sys.stdout, sys.stderr):
        if hasattr(s, "reconfigure"):
            try:
                s.reconfigure(encoding="utf-8")
            except Exception:
                pass


def load_golden(path=None):
    with open(path or GOLDEN, encoding="utf-8") as f:
        return json.load(f)


def run_anchor(a, mtl=None):
    if mtl is None:
        import si_mtl as mtl
    kind = a.get("kind")
    inp = dict(a.get("inputs") or {})
    metric = a["metric"]
    quality = inp.pop("quality", "auto")
    mode = inp.pop("mode", "microstrip")
    try:
        if kind == "single":
            res = mtl.analyze_single(quality=quality, mode=mode, **inp)
            value = res.get(metric)
        elif kind == "pair":
            res = mtl.analyze_pair(quality=quality, mode=mode, **inp)
            value = res.get(metric)
        elif kind == "pair_identity":
            res = mtl.analyze_pair(quality=quality, mode=mode, **inp)
            expr = metric
            # 仅支持 "a-b" 形式
            pos = expr.index("-")
            f1, f2 = expr[:pos].strip(), expr[pos + 1:].strip()
            value = (res.get(f1) or 0.0) - (res.get(f2) or 0.0)
        else:
            raise ValueError("未知锚点类型: %s" % kind)
    except (ValueError, KeyError, TypeError) as e:
        return {"id": a.get("id"), "kind": kind, "status": "ERROR", "reason": str(e)}

    row = {"id": a.get("id"), "kind": kind, "metric": metric, "value": value,
           "ref_source": a.get("ref_source"), "ref_grade": a.get("ref_grade"),
           "note": a.get("note")}
    if value is None:
        row.update({"status": "ERROR", "reason": "指标为 None"})
        return row

    if "abs_tol" in a:
        ref = float(a["reference"])
        dev = value - ref
        ok = abs(dev) <= float(a["abs_tol"])
        row.update({"reference": ref, "abs_dev": round(dev, 4), "abs_tol": a["abs_tol"],
                    "status": "PASS" if ok else "OUT_OF_BAND"})
    elif kind == "pair_identity":
        gt = float(a["reference_gt"])
        ok = value > gt
        row.update({"reference_gt": gt, "status": "PASS" if ok else "OUT_OF_BAND",
                    "rule": "value > reference_gt"})
    else:
        ref = float(a["reference"])
        lo, hi = a["band_pct"]
        dev_pct = (value - ref) / ref * 100.0 if ref else None
        ok = dev_pct is not None and lo <= dev_pct <= hi
        row.update({"reference": ref, "dev_pct": round(dev_pct, 2) if dev_pct is not None else None,
                    "band_pct": [lo, hi], "status": "PASS" if ok else "OUT_OF_BAND"})
    return row


def run_all(golden=None, mtl=None):
    g = golden if golden is not None else load_golden()
    rows = [run_anchor(a, mtl=mtl) for a in g.get("anchors", [])]
    n = len(rows)
    passed = sum(1 for r in rows if r["status"] == "PASS")
    out = [r for r in rows if r["status"] != "PASS"]
    devs = [abs(r["dev_pct"]) for r in rows if r.get("dev_pct") is not None]
    return {
        "status": "ok", "n_anchors": n, "passed": passed, "out_of_band": len(out),
        "max_abs_dev_pct": round(max(devs), 2) if devs else None,
        "anchors": rows,
        "external_evidence": g.get("external_evidence", []),
        "meta": g.get("_meta", {}),
        "note": "误差带仅校准 si_mtl 相对闭式/恒等式的系统偏差；闭式解为 C 级参照，不代表签核结论",
    }


def _summary(rep):
    L = ["=== SI BASELINE: 误差带基准 ==="]
    L.append("锚点 %d 个：PASS %d，OUT_OF_BAND %d，最大偏差 %s%%" % (
        rep["n_anchors"], rep["passed"], rep["out_of_band"],
        ("%.2f" % rep["max_abs_dev_pct"]) if rep.get("max_abs_dev_pct") is not None else "n/a"))
    for r in rep["anchors"]:
        if r["status"] == "ERROR":
            L.append("  [ERROR] %-24s %s" % (r["id"], r.get("reason")))
            continue
        if "dev_pct" in r:
            L.append("  [%s] %-24s %s=%.3f vs %.3f (%+.2f%%，带 %s) | 参照(%s) %s" % (
                r["status"], r["id"], r["metric"], r["value"], r["reference"], r["dev_pct"],
                r["band_pct"], r["ref_grade"], r["ref_source"]))
        elif "abs_dev" in r:
            L.append("  [%s] %-24s %s=%.4f vs %.4f (|Δ|=%.4f ≤ %.4f) | 参照(%s) %s" % (
                r["status"], r["id"], r["metric"], r["value"], r["reference"],
                abs(r["abs_dev"]), r["abs_tol"], r["ref_grade"], r["ref_source"]))
        else:
            L.append("  [%s] %-24s %s=%.4f (> %.4f) | 参照(%s) %s" % (
                r["status"], r["id"], r["metric"], r["value"], r.get("reference_gt", 0.0),
                r["ref_grade"], r["ref_source"]))
    L.append("说明：" + rep["note"])
    return "\n".join(L)


def main():
    _utf8()
    ap = argparse.ArgumentParser(description="误差带基准检查（si_golden.json）")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("check", help="跑全部锚点")
    p.add_argument("--golden", default=None)
    p.add_argument("--json", action="store_true")
    p = sub.add_parser("list", help="列出锚点")
    p.add_argument("--golden", default=None)
    a = ap.parse_args()
    try:
        g = load_golden(a.golden)
        if a.cmd == "list":
            for x in g.get("anchors", []):
                print("%-26s %-13s %-20s ref=%-9s %s | %s" % (
                    x["id"], x["kind"], x["metric"], x.get("reference", x.get("reference_gt")),
                    x.get("band_pct") or ("abs_tol=%s" % x.get("abs_tol")), x.get("ref_source")))
            for x in g.get("external_evidence", []):
                print("[evidence] %s: %s" % (x["id"], x.get("status")))
            return 0
        rep = run_all(g)
    except (OSError, ValueError, KeyError, json.JSONDecodeError) as e:
        print("输入错误:", e, file=sys.stderr)
        return 1
    if a.json:
        print(json.dumps(rep, ensure_ascii=False, indent=1))
    else:
        print(_summary(rep))
    return 0 if rep["out_of_band"] == 0 else 3


if __name__ == "__main__":
    sys.exit(main())
