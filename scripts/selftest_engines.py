#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""selftest_engines.py — G3-lite 数值引擎与外部引擎桥接自测（纯临时目录，不碰真实画像）"""
import json
import math
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import si_engines as eng
import pcb_calc
import pcb_signal_check as sig

PASS = 0
FAIL = 0


def check(cond, label):
    global PASS, FAIL
    if cond:
        PASS += 1
        print("  PASS  " + label)
    else:
        FAIL += 1
        print("  FAIL  " + label)


def run_cli(*args):
    return subprocess.run([sys.executable, os.path.join(HERE, "si_engines.py")] + list(args),
                          capture_output=True, text=True, encoding="utf-8")


def main():
    print("[1] FFT 与单位时延")
    x = [0j] * 16
    x[3] = 1 + 0j
    y = eng._fft(eng._fft(x, inverse=True))
    check(all(abs(y[i] - x[i]) < 1e-9 for i in range(16)), "IFFT(FFT(x)) 还原复数序列")
    check(abs(eng._td_ps_per_mm(50, 4.0) - 6.671) < 0.02,
          "εeff=4.0 时延 ≈6.67 ps/mm（Bogatin 170 ps/in 对应 εeff≈4.03）")

    print("[2] 2D 场解 Z0 与 Hammerstad / 对称带状线交叉核对")
    fd = eng.field_solve_z0(0.254, 0.2103, 4.4)
    ref_micro = pcb_calc.z0_microstrip(10, 8.283, 4.4)
    err = abs(fd["z0_ohm"] - ref_micro) / ref_micro * 100.0
    check(err < 8.0, "微带 2D 场解 Z0=%.2f Ω vs Hammerstad %.2f Ω，偏差 %.1f%%<8%%" % (
        fd["z0_ohm"], ref_micro, err))
    check(1.0 < fd["eeff"] < 4.4, "微带 εeff=%.3f 介于 1 与 er 之间" % fd["eeff"])
    lc = fd["l_nh_per_m"] * 1e-9 * fd["c_pf_per_m"] * 1e-12
    check(abs(lc - fd["eeff"] / (eng.C0 ** 2)) / lc < 1e-6, "L*C = εeff/c² 物理一致")
    fs = eng.field_solve_z0(0.254, 0.2103, 4.4, mode="stripline")
    ref_strip = pcb_calc.z0_stripline(10, 16.626, 0, 4.4)
    err_s = abs(fs["z0_ohm"] - ref_strip) / ref_strip * 100.0
    check(err_s < 12.0, "带状线 2D 场解 Z0=%.2f Ω vs 近似 %.2f Ω，偏差 %.1f%%<12%%" % (
        fs["z0_ohm"], ref_strip, err_s))
    check(abs(fs["eeff"] - 4.4) < 0.05, "均匀介质带状线 εeff≈er=4.4（实得 %.3f）" % fs["eeff"])

    print("[3] 频变 RLGC / 阶跃与眼高")
    ch, fs_ch = eng.rlgc_channel(fd["z0_ohm"], fd["eeff"], 100.0, 0.254,
                                 rt_ns=0.1, bit_rate_gbps=10.0)
    check(abs(ch["group_delay_ps"] - ch["td_ps"]) / ch["td_ps"] < 0.02,
          "群时延 %.2f ps ≈ 传输时延 %.2f ps" % (ch["group_delay_ps"], ch["td_ps"]))
    check(0 < ch["insertion_loss_db_at_nyquist"] < 10, "100mm 10Gbps 插损 %.2f dB 落在合理区间" % (
        ch["insertion_loss_db_at_nyquist"],))
    ch2, _ = eng.rlgc_channel(fd["z0_ohm"], fd["eeff"], 200.0, 0.254,
                              rt_ns=0.1, bit_rate_gbps=10.0)
    check(ch2["insertion_loss_db_at_nyquist"] > ch["insertion_loss_db_at_nyquist"],
          "走线加倍 → 插损单调增大")
    check(ch2["eye_height_est"] <= ch["eye_height_est"],
          "走线加倍 → 眼高估算不增（%.3f→%.3f）" % (ch["eye_height_est"], ch2["eye_height_est"]))
    _, f_loss = eng.rlgc_channel(fd["z0_ohm"], fd["eeff"], 100.0, 0.254,
                                 rt_ns=0.1, bit_rate_gbps=10.0, max_loss_db=0.5)
    check(any(f["code"] == "CHANNEL_LOSS" for f in f_loss), "超过插损预算触发 CHANNEL_LOSS")

    print("[4] PDN 阻抗与反谐振")
    c_one = [{"value_uf": 10.0, "esr_mohm": 0.0, "esl_nh": 0.0, "count": 1}]
    p, _ = eng.pdn_profile(c_one, plane_cap_pf=0, vrm_r_ohm=1e6, vrm_l_nh=0,
                           f_start_hz=1e6, f_end_hz=1.01e6, points=2)
    ideal = 1.0 / (2.0 * math.pi * 1e6 * 10e-6)
    check(abs(p["zmax_ohm"] - ideal) / ideal < 0.05,
          "单电容 1MHz |Z|=%.5f Ω ≈ 1/(2πfC)=%.5f Ω" % (p["zmax_ohm"], ideal))
    p2, f_pdn = eng.pdn_profile(
        [{"value_uf": 10, "esr_mohm": 20, "esl_nh": 1.2, "count": 2},
         {"value_uf": 0.1, "esr_mohm": 50, "esl_nh": 0.4, "count": 4}],
        delta_v=0.05, delta_i=2.0)
    check(abs(p2["ztarget_ohm"] - 0.025) < 1e-9, "Ztarget=ΔV/ΔI=0.025 Ω")
    check(any(f["code"] == "PDN_IMPEDANCE_EXCEEDED" for f in f_pdn),
          "PDN 峰值 %.4f Ω 超目标触发 P1" % p2["zmax_ohm"])

    print("[5] 过孔残桩")
    vs, f_via = eng.via_stub(1.2, 4.4, rt_ns=0.1, bit_rate_gbps=10, max_stub_mm=0.381)
    check(abs(vs["quarter_wave_resonance_ghz"] - 29.775) < 0.05,
          "残桩 1.2mm/er4.4 1/4 波谐振 %.2f GHz" % vs["quarter_wave_resonance_ghz"])
    check(abs(vs["stub_td_ps"] - 1.2 * eng.PS_PER_MM) < 1e-6, "残桩时延 = L×6.693 ps/mm")
    check(any(f["code"] == "VIA_STUB_PROFILE" for f in f_via), "超接口档案残桩上限触发 P1")
    _, f_via2 = eng.via_stub(2.0, 4.4, rt_ns=0.05)
    check(any(f["code"] == "VIA_STUB_TD" for f in f_via2), "时延 >20%RT 触发 VIA_STUB_TD")

    print("[6] Touchstone 解析（MA / DB / RI）与桥接")
    with tempfile.TemporaryDirectory() as td:
        for fmt, row, expect in (
            ("MA", "1e9 0.1 0 0.707 -45 0.1 0 0.707 -45", 0.707),
            ("DB", "1e9 -20 0 -3 -45 -20 0 -3 -45", 10 ** (-3.0 / 20)),
            ("RI", "1e9 0.1 0 0.500 -0.500 0.1 0 0.500 -0.500", math.hypot(0.5, 0.5)),
        ):
            pth = os.path.join(td, "ch_%s.s2p" % fmt)
            with open(pth, "w", encoding="utf-8") as f:
                f.write("# GHz S %s R 50\n" % fmt)
                f.write(row + "\n")
            rows, got = eng.parse_touchstone(pth)
            check(got == fmt and len(rows) == 1 and abs(abs(rows[0][2]) - expect) < 1e-3,
                  "%s 格式解析出 S21 幅度 %.4f（期望 %.4f）" % (fmt, abs(rows[0][2]), expect))
        s2p = os.path.join(td, "ch_DB.s2p")
        r, fs_t = eng.analyze_touchstone(s2p, bit_rate_gbps=10, max_loss_db=1.0, net="MIPI_D0")
        check(abs(r["insertion_loss_db_at_nyquist"] - 3.01) < 0.05,
              "S21=-3dB@1GHz 插损 %.2f dB" % r["insertion_loss_db_at_nyquist"])
        check(any(f["code"] == "TOUCHSTONE_LOSS" for f in fs_t), "超插损预算触发 TOUCHSTONE_LOSS")

        rep = os.path.join(td, "hl_report.html")
        with open(rep, "w", encoding="utf-8") as f:
            f.write("<html><body><p>Insertion Loss: -4.2 dB</p>"
                    "<p>NEXT: 12.5 %</p><p>Eye Height: 0.35 UI</p>"
                    "<p>Violations: 3</p></body></html>")
        rb, fs_r = eng.bridge_engine_report(rep, "hyperlynx")
        check(rb["status"] == "bridge_parsed_requires_engineer_review" and len(rb["metrics"]) == 4,
              "HyperLynx HTML 报告识别 %d 项定量指标" % len(rb["metrics"]))
        check(any(f["code"] == "EXTERNAL_REPORT_VIOLATIONS" for f in fs_r)
              and any(f["code"] == "EXTERNAL_NEXT_HIGH" for f in fs_r)
              and any(f["code"] == "EXTERNAL_EYE_LOW" for f in fs_r),
              "外部报告违规/NEXT/眼高映射为 P0/P1 发现")
        empty = os.path.join(td, "empty.txt")
        with open(empty, "w", encoding="utf-8") as f:
            f.write("no quantitative si metrics here\n")
        r0, fs0 = eng.bridge_engine_report(empty)
        check(r0["status"] == "not_applicable" and not fs0, "未识别报告不臆造 PASS 或缺陷")

        # 与 pcb_signal_check 集成
        snap = os.path.join(td, "snap.json")
        with open(snap, "w", encoding="utf-8") as f:
            json.dump({"lines": [{"net": "MIPI_D0_P", "layer": "1", "x1": 0, "y1": 0,
                                  "x2": 1000, "y2": 0, "width": 4}],
                       "vias": [], "pads": [], "comps": []}, f)
        out = os.path.join(td, "si.json")
        rc = subprocess.run([sys.executable, os.path.join(HERE, "pcb_signal_check.py"),
                             snap, "--profile", "mipi_csi",
                             "--s2p", s2p, "--engine-report", rep,
                             "--json", out], capture_output=True, text=True, encoding="utf-8")
        merged = json.load(open(out, encoding="utf-8"))
        codes = [f["code"] for f in merged["findings"]]
        check(rc.returncode == 0 and "engine_bridge" in merged
              and "TOUCHSTONE_LOSS" in codes and "EXTERNAL_REPORT_VIOLATIONS" in codes,
              "pcb_signal_check 合并 Touchstone/外部报告发现并更新门禁（%s）" % merged["gate_decision"]["status"])

    print("[7] 引擎探测与 CLI 冒烟")
    det = eng.detect_engines()
    check(det["builtin_g3_lite"]["available"] and len(det["engines"]) >= 8,
          "只读探测到内置 G3-lite 与 %d 个外部引擎条目" % len(det["engines"]))
    for cmd in (["detect"],
                ["channel", "--w-mm", "0.254", "--h-mm", "0.2103", "--length-mm", "50"],
                ["pdn", "--caps", '[{"value_uf":10,"esr_mohm":20,"esl_nh":1,"count":1}]'],
                ["via", "--stub-mm", "0.5", "--rt-ns", "0.1"]):
        check(run_cli(*cmd).returncode == 0, "CLI %s 正常退出" % cmd[0])
    check(run_cli("via", "--stub-mm", "-1").returncode != 0, "非法几何参数返回非 0")
    check(run_cli("touchstone", "not_exist.s2p").returncode != 0, "缺文件返回非 0")

    print("\nRESULT: %d passed, %d failed" % (PASS, FAIL))
    return 0 if FAIL == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
