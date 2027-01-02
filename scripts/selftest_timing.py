#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""selftest_timing.py — 真实叠层电气时延（ps 级）与 G3-lite 通道仿真自测（临时目录，不碰真实画像、不联网）

覆盖：
  [1] 嘉立创 EDA getStackup JSON → 层模型（微带/带状线、h、εr、铜厚、参考平面告警）
  [2] 层传输参数：εeff / ps/mm / Z0（Hammerstad-Jensen / Cohn）+ 2D 场解交叉核对
  [3] 过孔时延：孔桶 + 焊盘电容加载（Johnson & Graham）
  [4] lane-to-clock 到达时间：MIPI D0/D2 相对 CLK 晚 ~56/~70 ps、限 0.075 UI=50 ps
  [5] 对内电气偏斜：P/N 过孔数不同（2 vs 1）导致 ~π ps 级差异，而不是只看线长
  [6] 通道仿真：Zdiff 估算 / 插损 / 回损 / 阶跃眼高；P2 不确定带
  [7] CLI 端到端（--stackup --simulate）与旧行为兼容（无 stackup 不产生 timing_sim）
"""
import copy
import json
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import si_timing as T
import pcb_signal_check as S

PASS = 0
FAIL = 0
SI = os.path.join(HERE, "pcb_signal_check.py")


def check(cond, label):
    global PASS, FAIL
    if cond:
        PASS += 1
        print("  PASS  " + label)
    else:
        FAIL += 1
        print("  FAIL  " + label)


def eda_stackup():
    """与真实 4 层 1.6mm 板一致的 getStackup 结构（mil / zIndex / kind / layerType）。"""
    L = [
        {"layerId": 3, "layerName": "Top Silkscreen Layer", "layerType": "TOP_SILK", "kind": "other",
         "thickness": 0, "permittivity": 0, "lossTangent": 0, "zIndex": 1},
        {"layerId": 5, "layerName": "Top Solder Mask Layer", "layerType": "TOP_SOLDER_MASK", "kind": "other",
         "thickness": 0, "permittivity": 0, "lossTangent": 0, "zIndex": 3},
        {"layerId": 1, "layerName": "Top Layer", "layerType": "TOP", "kind": "copper",
         "material": "Outer layer thickness 1oz", "thickness": 1.378, "permittivity": 0, "lossTangent": 0,
         "zIndex": 1000},
        {"layerId": 361, "layerName": "Dielectric1", "layerType": "SUBSTRATE", "kind": "dielectric",
         "material": "7628 RC49% 8.6mil", "thickness": 8.283, "permittivity": 4.4, "lossTangent": 0,
         "zIndex": 1001},
        {"layerId": 15, "layerName": "GND", "layerType": "PLANE", "kind": "copper",
         "material": "Inner layer thickness", "thickness": 0.598, "permittivity": 0, "lossTangent": 0,
         "zIndex": 1002},
        {"layerId": 362, "layerName": "Dielectric2", "layerType": "SUBSTRATE", "kind": "dielectric",
         "material": "1.1mm H/HOZ Copper", "thickness": 41.929, "permittivity": 4.43, "lossTangent": 0,
         "zIndex": 1003},
        {"layerId": 16, "layerName": "PWR_SIG", "layerType": "SIGNAL", "kind": "copper",
         "material": "Inner layer thickness", "thickness": 0.598, "permittivity": 0, "lossTangent": 0,
         "zIndex": 1004},
        {"layerId": 363, "layerName": "Dielectric3", "layerType": "SUBSTRATE", "kind": "dielectric",
         "material": "7628 RC49% 8.6mil", "thickness": 8.283, "permittivity": 4.4, "lossTangent": 0,
         "zIndex": 1005},
        {"layerId": 2, "layerName": "Bottom Layer", "layerType": "BOTTOM", "kind": "copper",
         "material": "Outer layer thickness 1oz", "thickness": 1.378, "permittivity": 0, "lossTangent": 0,
         "zIndex": 9000},
        {"layerId": 4, "layerName": "Bottom Silkscreen Layer", "layerType": "BOT_SILK", "kind": "other",
         "thickness": 0, "permittivity": 0, "lossTangent": 0, "zIndex": 10002},
    ]
    return {"layers": L, "totalThickness": 62.447, "unit": "mil"}


def seg(net, layer, x0_mm, y_mm, length_mm, w=10):
    f = 1.0 / 0.0254
    return {"net": net, "layer": layer, "x1": x0_mm * f, "y1": y_mm * f,
            "x2": (x0_mm + length_mm) * f, "y2": y_mm * f, "w": w}


def via(net, x_mm=0.0, y_mm=0.0, d=24, h=12):
    f = 1.0 / 0.0254
    return {"net": net, "x": x_mm * f, "y": y_mm * f, "d": d, "h": h, "layer": None}


def mipi_snapshot():
    """合成 MIPI_CSI_RX0：CLK/D0/D1/D2/D3 差分对 + FEPHY_RX（P 2 孔 / N 1 孔）。"""
    lines, vias = [], []
    y = 0.0
    # 时钟：L1 4.9mm，无过孔
    for s in ("P", "N"):
        lines.append(seg("MIPI_CSI_RX0_CLK0_" + s, 1, 0, y, 4.90)); y += 0.5
    # D0：L1 3.8 + L16 1.63，2 个过孔
    for s in ("P", "N"):
        n = "MIPI_CSI_RX0_D0_" + s
        lines.append(seg(n, 1, 0, y, 3.80)); lines.append(seg(n, 16, 4.0, y, 1.63))
        vias += [via(n, 4.0, y), via(n, 4.0, y)]; y += 0.5
    # D1：L1 5.47，无过孔
    for s in ("P", "N"):
        lines.append(seg("MIPI_CSI_RX0_D1_" + s, 1, 0, y, 5.47)); y += 0.5
    # D2：L1 4.03 + L16 3.51，2 个过孔
    for s in ("P", "N"):
        n = "MIPI_CSI_RX0_D2_" + s
        lines.append(seg(n, 1, 0, y, 4.03)); lines.append(seg(n, 16, 4.3, y, 3.51))
        vias += [via(n, 4.3, y), via(n, 4.3, y)]; y += 0.5
    # D3：L1 4.90，无过孔
    for s in ("P", "N"):
        lines.append(seg("MIPI_CSI_RX0_D3_" + s, 1, 0, y, 4.90)); y += 0.5
    # FEPHY_RX：P 走 L1 12.97 + L16 42.38（2 孔）；N 走 L1 35.34 + L16 13.44（1 孔）
    lines.append(seg("FEPHY_RX_P", 1, 0, y, 12.97)); lines.append(seg("FEPHY_RX_P", 16, 0, y + 0.25, 42.38))
    vias += [via("FEPHY_RX_P"), via("FEPHY_RX_P")]
    lines.append(seg("FEPHY_RX_N", 1, 0, y + 0.5, 35.34)); lines.append(seg("FEPHY_RX_N", 16, 0, y + 0.75, 13.44))
    vias.append(via("FEPHY_RX_N"))
    return {"lines": lines, "vias": vias, "pads": [], "comps": []}


def net_profiles(snap, rules):
    out = {}
    for l in snap["lines"]:
        n = str(l.get("net") or "")
        if n:
            out[n] = S.infer_profile(n, rules)
    return out


def run_cli(*args):
    return subprocess.run([sys.executable, SI] + list(args), capture_output=True, text=True,
                          encoding="utf-8", errors="replace")


def main():
    profiles, rules = S.load_profiles()
    raw = eda_stackup()
    tmp = tempfile.mkdtemp(prefix="sitemp_")

    print("[1] EDA getStackup JSON 归一化")
    stk = T.normalize_stackup(raw)
    check(stk is not None and stk.get("format") == "eda_stackup", "识别 EDA 叠层格式")
    sl = stk["signal_layers"]
    check(set(sl.keys()) == {"1", "16", "2"}, "信号层 = 1/16/2（PLANE 的 GND 不当作走线层）")
    check(sl["1"]["mode"] == "microstrip" and abs(sl["1"]["h_mm"] - 0.2104) < 0.002,
          "Top 为微带，h=8.283mil→0.210mm")
    check(abs(sl["1"]["er"] - 4.4) < 1e-6 and abs(sl["1"]["cu_mm"] - 0.035) < 0.002, "Top εr=4.4、铜厚 1oz≈0.035mm")
    check(sl["16"]["mode"] == "stripline" and abs(sl["16"]["h_mm"] - 0.6377) < 0.003,
          "PWR_SIG 为带状线，等效半间距 (41.929+8.283)/2 mil")
    check(abs(sl["16"]["er"] - 4.425) < 0.01, "带状线 εr 按介质厚度加权 ≈4.425")
    check(abs(stk["board_thickness_mm"] - 1.586) < 0.003, "板厚 62.447mil→1.586mm")
    check(sl["2"]["ref_solid"] is False and any("PWR_SIG" in w for w in stk["warnings"]),
          "Bottom 参考层 PWR_SIG 非 GND 平面 → 产生回流告警")
    check(T.normalize_stackup({"board_thickness_mm": 1.6, "signal_layers": {"X": 0.2}})["format"] == "simple",
          "旧简化叠层保持 simple 兼容")
    check(T.normalize_stackup({"foo": 1}) is None, "无法识别的输入返回 None（不臆造）")

    print("[2] 层传输参数（εeff / ps/mm / Z0）")
    tr1 = T.layer_transmission(sl["1"], 10)
    check(5.5 <= tr1["td_ps_per_mm"] <= 6.2, "Top 10mil 微带时延 %.2f ps/mm ∈ [5.5,6.2]" % tr1["td_ps_per_mm"])
    check(50 <= tr1["z0_ohm"] <= 64, "Top 10mil 微带 Z0=%.1fΩ（含铜厚修正）" % tr1["z0_ohm"])
    check(tr1["z0_fd_ohm"] is not None and abs(tr1["z0_fd_delta_pct"]) <= 25,
          "2D 场解交叉核对 Z0_fd=%.1fΩ 偏差 %.1f%%（≤25%%）" % (tr1["z0_fd_ohm"] or 0, tr1["z0_fd_delta_pct"] or 0))
    tr16 = T.layer_transmission(sl["16"], 10)
    check(abs(tr16["td_ps_per_mm"] - 7.02) < 0.08, "PWR_SIG 10mil 带状线时延 %.2f ps/mm ≈ √4.425/c" % tr16["td_ps_per_mm"])
    check(abs(tr16["eeff"] - 4.425) < 0.02, "带状线 εeff≈εr=4.425")
    check(T.layer_transmission(sl["1"], 10) is tr1, "同参数命中缓存（不重复场解）")

    print("[3] 过孔时延模型")
    v1 = T.via_delay_ps({"d": 24}, stk)
    check(abs(v1["barrel_ps"] - 11.11) < 0.15, "孔桶时延 1.586mm×√4.408/c ≈ %.2f ps" % v1["barrel_ps"])
    check(abs(v1["c_pf"] - 0.58) < 0.03, "焊盘电容 C_via≈%.3f pF（D1=24mil, clearance=8mil）" % v1["c_pf"])
    check(abs(v1["load_ps"] - 14.5) < 0.8 and abs(v1["total_ps"] - 25.6) < 0.8,
          "过孔总时延 ≈%.2f ps（孔桶+焊盘加载）" % v1["total_ps"])
    v2 = T.via_delay_ps({"d": 32}, stk)
    check(v2["c_pf"] > v1["c_pf"] and v2["total_ps"] > v1["total_ps"], "焊盘更大 → 电容与时延更大")
    stk_big = copy.deepcopy(stk); stk_big["via"]["clearance_mil"] = 14.0
    v3 = T.via_delay_ps({"d": 24}, stk_big)
    check(v3["c_pf"] < v1["c_pf"], "反焊盘间隙更大 → 电容更小")

    print("[4] MIPI lane-to-clock 到达时间（D0/D2 超 0.075 UI）")
    snap = mipi_snapshot()
    npf = net_profiles(snap, rules)
    nets = T.net_timing(snap["lines"], snap["vias"], stk)
    rep = T.lane_skew_report(nets, npf, profiles)
    check(len(rep["lane_groups"]) == 1, "识别 1 个 MIPI lane 组")
    g = rep["lane_groups"][0]
    check(g["prefix"] == "MIPI_CSI_RX0_" and g["limit_ps"] == 50.0 and g["limit_ui"] == 0.075,
          "组前缀/限值 0.075UI→50 ps @1.5Gbps")
    check(abs(g["clock_ps"] - 29.5) < 1.5, "CLK 到达时间 %.2f ps（4.9mm 微带）" % g["clock_ps"])
    lanes = {r["lane"]: r for r in g["lanes"]}
    check(abs(lanes["D0"]["delta_vs_clk_ps"] - 56.3) < 3.0 and lanes["D0"]["over"],
          "D0 比 CLK 晚 %.1f ps（目标 ~56 ps）→ 超限" % lanes["D0"]["delta_vs_clk_ps"])
    check(abs(lanes["D2"]["delta_vs_clk_ps"] - 70.2) < 3.0 and lanes["D2"]["over"],
          "D2 比 CLK 晚 %.1f ps（目标 ~70 ps）→ 超限" % lanes["D2"]["delta_vs_clk_ps"])
    check(abs(lanes["D1"]["delta_vs_clk_ps"] - 3.4) < 1.5 and not lanes["D1"]["over"],
          "D1 仅晚 %.1f ps → 通过" % lanes["D1"]["delta_vs_clk_ps"])
    check(abs(lanes["D3"]["delta_vs_clk_ps"]) < 0.5 and not lanes["D3"]["over"], "D3 与 CLK 等长 → 通过")
    check(lanes["D0"]["intra_skew_ps"] < 2.0 and lanes["D2"]["intra_skew_ps"] < 2.0,
          "D0/D2 对内 P/N 偏斜 %.2f / %.2f ps < 2 ps" % (lanes["D0"]["intra_skew_ps"], lanes["D2"]["intra_skew_ps"]))
    check(any("vias" in r and r["vias"] == 2 for r in g["lanes"] if r["lane"] == "D0"), "记录 lane 过孔数")

    print("[5] 对内电气偏斜（过孔/层别，不只线长）")
    pr = {p["pair"]: p for p in rep["pairs"]}
    rx = pr["FEPHY_RX"]
    check(rx["vias_p"] == 2 and rx["vias_n"] == 1, "FEPHY_RX 过孔 P=2 / N=1")
    check(80.0 < rx["skew_ps"] < 110.0, "FEPHY_RX 电气偏斜 %.1f ps（旧线长口径仅 43.9 ps）" % rx["skew_ps"])
    check(rx["over"] and rx["limit_ps"] == 50.0 and rx["profile"] == "eth_mdi", "eth_mdi 档案 50 ps 限值下超限")
    check(pr["MIPI_CSI_RX0_D0"]["skew_ps"] < 2.0 and not pr["MIPI_CSI_RX0_D0"]["over"], "MIPI D0 对内 ~0.3 ps 通过")
    # 同样线长、过孔不对称：D0_N 少 1 个孔 → 电气偏斜 > 20 ps
    snap2 = mipi_snapshot()
    snap2["vias"] = [v for i, v in enumerate(snap2["vias"])
                     if not (v["net"] == "MIPI_CSI_RX0_D0_N" and i % 2 == 1)]
    n2 = T.net_timing(snap2["lines"], snap2["vias"], stk)
    rep2 = T.lane_skew_report(n2, npf, profiles)
    d0 = [p for p in rep2["pairs"] if p["pair"] == "MIPI_CSI_RX0_D0"][0]
    check(d0["skew_ps"] > 20.0 and d0["over"], "线长几乎相同但少 1 孔 → 电气偏斜 %.1f ps > 2 ps" % d0["skew_ps"])

    print("[6] UG863 限值随线速率缩放")
    for gbps, lim in ((1.0, 75.0), (2.5, 30.0)):
        prof2 = copy.deepcopy(profiles)
        prof2["mipi_csi"]["bit_rate_gbps"] = gbps
        g2 = T.lane_skew_report(nets, npf, prof2)["lane_groups"][0]
        check(abs(g2["limit_ps"] - lim) < 1e-6, "%s Gbps → 0.075UI=%.0f ps" % (gbps, lim))
        d = {r["lane"]: r for r in g2["lanes"]}
        check(d["D0"]["over"] == (56.3 > lim), "%s Gbps 下 D0 超限=%s" % (gbps, d["D0"]["over"]))

    print("[7] 板级分析 + G3-lite 通道仿真")
    res = T.analyze_board(snap, stk, profiles, npf, simulate=True)
    check(res["status"] == "ok" and len(res["layer_delays"]) == 3, "analyze_board 输出 3 层时延")
    codes = [f["code"] for f in res["findings"]]
    check("LANE_CLK_SKEW" in codes, "发现 LANE_CLK_SKEW")
    lf = [f for f in res["findings"] if f["code"] == "LANE_CLK_SKEW"][0]
    check("D0 晚 56" in lf["detail"] and "D2 晚 70" in lf["detail"] and "MIPI_CSI_RX0:" in lf["detail"],
          "finding 文案含 ps 级结果（D0 56 / D2 70）")
    check("PAIR_DELAY_SKEW" not in codes, "不重复输出 PAIR_DELAY_SKEW（由 DIFF_SKEW 统一）")
    sim = res["simulation"]
    check(sim and len(sim["channels"]) >= 5, "通道仿真覆盖 %d 对" % len(sim["channels"]))
    ch = {c["pair"]: c for c in sim["channels"]}
    d0c = ch["MIPI_CSI_RX0_D0"]
    check(d0c["bit_rate_gbps"] == 1.5 and abs(d0c["nyquist_ghz"] - 0.75) < 1e-6, "MIPI 1.5Gbps → 奈奎斯特 0.75GHz")
    check(all(k in d0c for k in ("zdiff_est_ohm", "insertion_loss_db", "return_loss_db", "eye_height_ui")),
          "通道条目含 Zdiff/插损/回损/眼高")
    check(d0c["eye_height_ui"] > 0.8 and d0c["insertion_loss_db"] < 2.2, "MIPI D0 短链眼高 %.2f UI、插损 %.2f dB" % (
        d0c["eye_height_ui"], d0c["insertion_loss_db"]))
    check(d0c["zdiff_est_ohm"] is not None and 95.0 <= d0c["zdiff_est_ohm"] <= 112.0,
          "MIPI D0 Zdiff 估算 %.1f Ω（10mil/9.7mil gap，含 L16 段）" % (d0c["zdiff_est_ohm"] or 0))
    check(not any(f["code"] == "DIFF_Z_DEVIATION" for f in d0c["findings"]), "MIPI D0 不再误报阻抗超差")
    zt = T._zdiff_estimate(58.0, 4.0, {"mode": "microstrip", "h_mm": 0.2104})
    check(75.0 <= zt <= 88.0, "紧耦合 4mil gap → Zdiff≈%.1f Ω（偏低于 100Ω 目标）" % zt)
    zt2 = T._zdiff_estimate(58.0, 9.7, {"mode": "stripline", "h_mm": 0.6377})
    check(88.0 <= zt2 <= 100.0, "带状线 b=50.2mil gap=9.7mil → Zdiff≈%.1f Ω" % zt2)
    summ = T.summary_lines(res)
    check(any("MIPI_CSI_RX0 (1.50 Gbps" in s for s in summ) and any("D0 +5" in s for s in summ),
          "文本摘要含 lane 到达时间表")
    check(any("过孔: 25.6" in s or "过孔: 25.7" in s for s in summ), "文本摘要含过孔时延分解")
    check(T.analyze_board(snap, None, profiles, npf)["status"] == "not_applicable", "无叠层 → not_applicable")
    check(T.analyze_board(snap, {"board_thickness_mm": 1.6}, profiles, npf)["status"] == "not_applicable",
          "旧简化叠层 → not_applicable（不臆造时延）")

    print("[8] analyze() 集成与 CLI 端到端")
    m = S.analyze(snap, stackup=raw, simulate=True)
    check(m.get("timing_sim", {}).get("status") == "ok", "analyze() 接受原始 EDA 叠层并生成 timing_sim")
    codes2 = [f["code"] for f in m["findings"]]
    check("LANE_CLK_SKEW" in codes2 and "DIFF_SKEW" in codes2, "findings 含 LANE_CLK_SKEW 与 DIFF_SKEW")
    d0p = [p for p in m["diff_pair"]["detail"] if p["pair"] == "MIPI_CSI_RX0_D0"][0]
    check("delay_p_ps" in d0p and d0p["skew_ps"] == d0p["skew_ps"] and d0p.get("skew_len_ps") is not None,
          "差分对 skew_ps 改为电气时延并保留 skew_len_ps")
    rxp = [p for p in m["diff_pair"]["detail"] if p["pair"] == "FEPHY_RX"][0]
    check(rxp["skew_over"] and rxp["skew_ps"] > 80, "FEPHY_RX 电气 skew %.1f ps 超限" % rxp["skew_ps"])
    dsk = [f for f in m["findings"] if f["code"] == "DIFF_SKEW" and f["detail"].startswith("FEPHY_RX")][0]
    check(dsk["severity"] == "P1" and dsk["basis"] == "C/D" and "参考值" in dsk["title"] and "非标准强制" in dsk["detail"],
          "D 级档案（eth_mdi）的 DIFF_SKEW 降为 P1 并标注参考值/依据，不冒充 A 级红线")
    check(m["gate_decision"]["status"] == "BLOCK", "存在 P0 → 门禁 BLOCK")

    sp = os.path.join(tmp, "snap.json"); st = os.path.join(tmp, "stackup.json"); oj = os.path.join(tmp, "out.json")
    json.dump(snap, open(sp, "w", encoding="utf-8"))
    json.dump(raw, open(st, "w", encoding="utf-8"))
    r = run_cli(sp, "--stackup", st, "--simulate", "--json", oj)
    check(r.returncode == 0 and os.path.isfile(oj), "CLI --stackup --simulate 正常退出（rc=0）")
    txt = r.stdout or ""
    check("[时序仿真·真实叠层]" in txt and "LANE_CLK_SKEW" in txt and "通道仿真 G3-lite" in txt,
          "CLI 文本含时序仿真/通道仿真/发现")
    outj = json.load(open(oj, encoding="utf-8"))
    check(outj["timing_sim"]["lane_groups"][0]["lanes"][0]["delta_vs_clk_ps"] > 50, "JSON 写入 lane 到达时间差")
    r2 = run_cli(sp, "--json", os.path.join(tmp, "out2.json"))
    check(r2.returncode == 0 and "timing_sim" not in json.load(open(os.path.join(tmp, "out2.json"), encoding="utf-8")),
          "不传叠层时行为与旧版兼容（无 timing_sim）")
    r3 = run_cli(sp, "--stackup", st, "--rise-time-ns", "0.1", "--simulate", "--json", os.path.join(tmp, "out3.json"))
    check(r3.returncode == 0 and "timing_sim" in json.load(open(os.path.join(tmp, "out3.json"), encoding="utf-8")),
          "--rise-time-ns 与叠层通道仿真可同时使用")

    print("\nSELFTEST TIMING: %d passed, %d failed" % (PASS, FAIL))
    return 0 if FAIL == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
