#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""selftest_v18.py — v1.8+ 新增模块自测（临时目录，不碰真实画像、不联网）

覆盖：
  [A] si_mtl.py 多导体 2D 场解：单线（铜厚/阻焊/带状线）、差分对 Zdiff/Zcommon、
      多攻击线串扰叠加、纯 Python 回退、CLI
  [B] si_ibis.py：IBIS 解析（无后缀 pF 单位）、驱动等效、内置行波法瞬态、
      VIH 失败/过冲 finding 路径、ngspice 桥接（存在时；否则记 SKIP，不计 PASS）
  [B2] si_ibis.py LTspice 桥接：网表生成、raw 解析（混合/全 double 布局）、
      批处理瞬态（存在时；否则记 SKIP）、与内置引擎对照、CLI
  [C] si_rf.py：Touchstone 解析、群时延、回损/插损、TDR（75Ω / 电容下陷 / 直通）、
      scikit-rf 可选后端与纯 Python FFT
  [D] si_baseline.py + si_golden.json：误差带锚点全部 PASS
  [E] pcb_signal_check.py 集成：--mtl 场解 Zdiff + 场解串扰 finding；默认参数旧行为不变
"""
import cmath
import json
import math
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import si_mtl as M          # noqa: E402
import si_ibis as I         # noqa: E402
import si_rf as R           # noqa: E402
import si_baseline as B     # noqa: E402
import pcb_signal_check as S  # noqa: E402
import si_timing as T       # noqa: E402

PASS = 0
FAIL = 0
SKIP = 0
SI = os.path.join(HERE, "pcb_signal_check.py")


def check(cond, label):
    global PASS, FAIL
    if cond:
        PASS += 1
        print("  PASS  " + label)
    else:
        FAIL += 1
        print("  FAIL  " + label)


def skip(label):
    global SKIP
    SKIP += 1
    print("  SKIP  " + label)


def _mkwork(tag):
    """临时工作目录：优先用户指定/脚本目录（沙箱常拦截系统 TEMP 的写入，ngspice 会因此报错）。"""
    bases = [b for b in (os.environ.get("SI_IBIS_WORKDIR"), HERE, os.getcwd()) if b] + [None]
    for base in bases:
        try:
            d = tempfile.mkdtemp(prefix="_v18_%s_" % tag, dir=base)
            t = os.path.join(d, "probe.tmp")
            with open(t, "w") as f:
                f.write("x")
            os.remove(t)
            return d
        except OSError:
            continue
    raise RuntimeError("无法创建临时目录")


# ===================================================================== [A] si_mtl
def test_mtl():
    print("\n[A] si_mtl 多导体 2D 场解")
    s_auto = M.analyze_single(0.254, 0.2103, 4.4, 0.035, quality="auto")
    s_fine = M.analyze_single(0.254, 0.2103, 4.4, 0.035, quality="fine")
    s_t0 = M.analyze_single(0.254, 0.2103, 4.4, 0.0, quality="auto")
    s_mask = M.analyze_single(0.254, 0.2103, 4.4, 0.035, mask_mm=0.02, mask_er=3.3, quality="auto")
    s_pure = M.analyze_single(0.254, 0.2103, 4.4, 0.035, quality="fast", backend="pure")
    s_np = M.analyze_single(0.254, 0.2103, 4.4, 0.035, quality="fast", backend="auto")
    check(59.5 < s_auto["z0_ohm"] < 61.0 and 3.05 < s_auto["eeff"] < 3.2,
          "微带单线 auto：Z0=%.2f Ω εeff=%.4f（w=10mil h=8.28mil εr=4.4 t=35µm）" % (
              s_auto["z0_ohm"], s_auto["eeff"]))
    check(abs(s_fine["z0_ohm"] - s_auto["z0_ohm"]) / s_auto["z0_ohm"] < 0.02,
          "网格收敛：fine vs auto Z0 差 %.2f%%（<2%%）" % (
              abs(s_fine["z0_ohm"] - s_auto["z0_ohm"]) / s_auto["z0_ohm"] * 100))
    d_cu = (s_auto["z0_ohm"] - s_t0["z0_ohm"]) / s_t0["z0_ohm"] * 100
    check(-8.0 < d_cu < -2.0,
          "有限铜厚 35µm 使 Z0 比零厚度低 %.2f%%（零厚 %.2f → %.2f Ω）" % (
              -d_cu, s_t0["z0_ohm"], s_auto["z0_ohm"]))
    check(s_mask["z0_ohm"] < s_auto["z0_ohm"] and s_mask["eeff"] > s_auto["eeff"],
          "阻焊 20µm(εr=3.3) 使 Z0 %.2f→%.2f Ω、εeff %.3f→%.3f" % (
              s_auto["z0_ohm"], s_mask["z0_ohm"], s_auto["eeff"], s_mask["eeff"]))
    check(s_pure.get("backend") == "pure" and s_pure.get("converged") is True
          and abs(s_pure["z0_ohm"] - s_np["z0_ohm"]) / s_np["z0_ohm"] < 0.03,
          "纯 Python 回退 fast：Z0=%.2f Ω vs numpy fast %.2f Ω（差 %.2f%%），iters=%s" % (
              s_pure["z0_ohm"], s_np["z0_ohm"],
              abs(s_pure["z0_ohm"] - s_np["z0_ohm"]) / s_np["z0_ohm"] * 100, s_pure.get("iterations")))

    st = M.analyze_single(0.2, 0.4, 4.4, 0.035, mode="stripline", quality="auto")
    check(abs(st["eeff"] - 4.4) < 0.01 and 38.5 < st["z0_ohm"] < 41.0,
          "带状线：εeff=%.3f（=εr 均匀介质）Z0=%.2f Ω（w=0.2 b=0.4 t=0.035）" % (st["eeff"], st["z0_ohm"]))

    p = M.analyze_pair(0.254, 0.254, 0.2103, 4.4, 0.035, length_mm=50, rt_ps=100, quality="auto")
    check(abs(p["zdiff_ohm"] - 2.0 * p["z_odd_ohm"]) < 0.05
          and abs(p["zcommon_ohm"] - p["z_even_ohm"] / 2.0) < 0.05,
          "差分对恒等式：Zdiff=%.2f=2·Zodd(%.2f)，Zcommon=%.2f=Zeven/2" % (
              p["zdiff_ohm"], p["z_odd_ohm"], p["zcommon_ohm"]))
    check(p["eeff_odd"] < p["eeff_even"] and 95.0 < p["zdiff_ohm"] < 105.0,
          "耦合对物理约束：εeff_odd %.3f < εeff_even %.3f，Zdiff=%.2f Ω（near 100Ω）" % (
              p["eeff_odd"], p["eeff_even"], p["zdiff_ohm"]))
    check(abs(p["td_odd_ps"] - 50.0 * p["td_odd_ps_per_mm"]) < 0.5,
          "奇模时延：td_odd=%.1f ps @ 50mm（%.2f ps/mm）" % (p["td_odd_ps"], p["td_odd_ps_per_mm"]))
    p5 = M.analyze_pair(0.254, 0.254, 0.2103, 4.4, 0.035, length_mm=5, rt_ps=100, quality="fast")
    check(p5["sat_factor"] < 1.0 and p5["next_pct"] < p5["next_sat_pct"],
          "短耦合线饱和因子：5mm td=%.1f ps → fac=%.3f，NEXT %.2f%% < 饱和 %.2f%%" % (
              p5["td_odd_ps"], p5["sat_factor"], p5["next_pct"], p5["next_sat_pct"]))

    ps = M.analyze_pair(0.2, 0.2, 0.4, 4.4, 0.035, mode="stripline", length_mm=50, rt_ps=100, quality="auto")
    check(ps["fext_sat_pct"] <= 0.05 and abs(ps["k_c"] - ps["k_l"]) < 0.005,
          "带状线恒等式：kC=%.4f ≈ kL=%.4f → FEXT_sat=%.4f%%" % (ps["k_c"], ps["k_l"], ps["fext_sat_pct"]))

    pg = M.analyze_pair(0.254, 0.508, 0.2103, 4.4, 0.035, quality="auto")
    check(pg["k_c"] < p["k_c"],
          "间距加倍 kC 单调减小：%.4f（gap 10mil）→ %.4f（gap 20mil）" % (p["k_c"], pg["k_c"]))

    x = M.analyze_xtalk([0.254] * 3, [0.254] * 2, victim=1, h_mm=0.2103, er=4.4, t_mm=0.035,
                        mask_mm=0.02, length_mm=50, rt_ps=100, quality="auto")
    side = [a for a in x["aggressors"] if a["index"] in (0, 2)]
    ssum = sum(a["next_pct"] for a in x["aggressors"])
    check(len(side) == 2 and abs(side[0]["next_pct"] - side[1]["next_pct"]) < 0.01,
          "三线对称：两侧攻击线 NEXT 相等（%.2f%% / %.2f%%）" % (side[0]["next_pct"], side[1]["next_pct"]))
    check(abs(x["next_total_pct"] - ssum) < 0.06 and x["next_total_pct"] < 25.0,
          "多攻击线叠加：总 NEXT=%.2f%% = 各行之和 %.2f%%（最坏线性叠加）" % (x["next_total_pct"], ssum))
    check(x["fext_total_pct"] < x["next_total_pct"] and x["worst_next_aggressor"] in (0, 2),
          "微带 FEXT< NEXN 且 worst 攻击线=%s" % x["worst_next_aggressor"])

    r = subprocess.run([sys.executable, os.path.join(HERE, "si_mtl.py"), "single", "--w-mm", "0.254",
                        "--h-mm", "0.2103", "--er", "4.4", "--quality", "fast"],
                       capture_output=True, text=True, timeout=60)
    check(r.returncode == 0 and "z0_ohm" in r.stdout and "backend=" in r.stdout,
          "CLI single 退出码 0 且输出含 z0_ohm/backend")


# ===================================================================== [B] si_ibis
IBIS_TEXT = """[IBIS Ver] 5.0
[Component] TestDriver
[Manufacturer] WorkBuddy
[Package]
| R_pkg L_pkg C_pkg
R_pkg 0.12 0.10 0.15
L_pkg 1.5n 1.2n 1.8n
C_pkg 0.4 0.3 0.5
[Pin] signal_name model_name R_pin L_pin C_pin
1 D0 OUT1 0.10 2.0n 0.5
2 A0 IN1
[Model] OUT1
Model_type Output
C_comp 2.0p 1.8p 2.2p
Vinl 0.8 0.6 1.0
Vinh 2.0 1.8 2.2
[Voltage Range]
3.3 3.0 3.6
[Pulldown]
| V I
0.0 0.000
0.4 0.012
1.65 0.033
3.3 0.055
[Pullup]
| V I
0.0 -0.050
1.65 -0.030
3.3 0.000
[GND Clamp]
0.0 0.0
-0.5 -0.05
[Power Clamp]
3.3 0.0
3.7 0.05
[Ramp]
| dV/dt_r (typ/min/max)  dV/dt_f
dV/dt_r 30/0.11 20/0.15 40/0.09
dV/dt_f 30/0.11 20/0.15 40/0.09
[Model] IN1
Model_type Input
C_comp 1.0p
Vinl 0.8
Vinh 2.0
[End]
"""


def test_ibis(work_dir):
    print("\n[B] si_ibis IBIS 解析 + 等效 + 瞬态")
    ibs = os.path.join(work_dir, "selftest.ibs")
    with open(ibs, "w", encoding="utf-8") as f:
        f.write(IBIS_TEXT)
    ib = I.parse_ibis(ibs)
    m = ib["models"].get("OUT1", {})
    check(ib["ibis_version"] == "5.0" and len(ib["models"]) == 2 and len(ib["pins"]) == 2,
          "解析：IBIS %s，模型 %d 个，引脚 %d 个" % (ib["ibis_version"], len(ib["models"]), len(ib["pins"])))
    r_ok = abs((m.get("ramp") or {}).get("dvdt_r") or 0.0)
    check(m.get("c_comp_pf") == 2.0 and abs((m.get("ramp") or {}).get("dvdt_r", 0.0) - 30.0) < 1e-6
          and len(m.get("pulldown") or []) == 4,
          "解析：C_comp=%.1f pF，dV/dt_r=%s，Pulldown %d 点" % (
              m.get("c_comp_pf") or 0, (m.get("ramp") or {}).get("dvdt_r"),
              len(m.get("pulldown") or [])))
    check(abs(ib["package"]["c_pf"] - 0.4) < 1e-9 and abs(ib["package"]["l_nh"] - 1.5) < 1e-9,
          "无后缀 C_pkg=0.4 记为 0.4 pF（IBIS 默认 pF），L_pkg=%.2f nH" % ib["package"]["l_nh"])
    check(ib["pins"][0]["c_pf"] == 0.5 and abs(ib["pins"][0]["l_nh"] - 2.0) < 1e-9,
          "Pin 级封装参数：C_pin=0.5（无后缀）pF，L_pin=2.0 nH")

    eq = I.driver_equiv(ib, model_name="OUT1")
    check(abs(eq["ron_ohm"] - 50.0) < 1.0 and abs(eq["rt_ps"] - 110.0) < 1.0
          and eq["c_comp_pf"] == 2.0 and abs(eq["c_pkg_pf"] - 0.4) < 1e-9,
          "驱动等效：Ron=%.1f Ω(%s) RT=%.1f ps(%s) C_comp=%.1f+C_pkg=%.1f pF" % (
              eq["ron_ohm"], eq["ron_source"], eq["rt_ps"], eq["rt_source"],
              eq["c_comp_pf"], eq["c_pkg_pf"]))
    eqp = I.driver_equiv(ib, pin="1")
    check(abs(eqp["r_pkg_ohm"] - 0.10) < 1e-9 and abs(eqp["l_pkg_nh"] - 2.0) < 1e-9
          and abs(eqp["c_pkg_pf"] - 0.5) < 1e-9,
          "Pin 级覆盖 [Package]：R=%.2f L=%.2f nH C=%.2f pF" % (
              eqp["r_pkg_ohm"], eqp["r_pkg_nh"] if "r_pkg_nh" in eqp else eqp["l_pkg_nh"], eqp["c_pkg_pf"]))

    out, _w = I.simulate_channel(ibs, model="OUT1", z0=50.0, td_ps=500.0, c_load_pf=2.0, engine="internal")
    mt = out["metrics"]
    check(out["engine"] == "internal" and abs(mt["v_dc_v"] - 3.3) < 0.01
          and 500 < mt["t50_ps"] < 900 and mt["rise_10_90_ps"] > 100 and mt["meets_vinh"] is True,
          "内置行波法：Vdc=%.2f V Vmax=%.2f V over=%.1f%% under=%.1f%% t50=%.1f ps rise=%.1f ps ring=%d" % (
              mt["v_dc_v"], mt["v_max_v"], mt["overshoot_pct"], mt["undershoot_pct"],
              mt["t50_ps"], mt["rise_10_90_ps"], mt["ring_count"]))
    check(not any(f["code"] == "IBIS_VIH_FAIL" for f in out["findings"]),
          "正常通道不误报 IBIS_VIH_FAIL（findings=%s）" % [f["code"] for f in out["findings"]])

    out2, _ = I.simulate_channel(ibs, model="OUT1", z0=100.0, td_ps=500.0, c_load_pf=1.0, engine="internal")
    codes = [f["code"] for f in out2["findings"]]
    check("IBIS_OVERSHOOT" in codes and out2["metrics"]["overshoot_pct"] > 20.0,
          "过冲 finding 路径：Z0=100Ω 失配 → overshoot=%.1f%%，%s" % (out2["metrics"]["overshoot_pct"], codes))

    out3, _ = I.simulate_channel(ibs, model="OUT1", r_load_ohm=50.0, engine="internal")
    f3 = [f for f in out3["findings"] if f["code"] == "IBIS_VIH_FAIL"]
    check(bool(f3) and f3[0]["severity"] == "P1" and out3["metrics"]["meets_vinh"] is False,
          "端接分压导致直流高电平不足：Vdc=%.2f V < Vih → IBIS_VIH_FAIL %s" % (
              out3["metrics"]["v_dc_v"], f3[0]["severity"] if f3 else "-"))

    ng = I.detect_ngspice()
    if ng:
        try:
            outn, _ = I.simulate_channel(ibs, model="OUT1", z0=50.0, td_ps=500.0, c_load_pf=2.0,
                                         engine="ngspice", workdir=work_dir)
        except RuntimeError as e:
            outn = None
            print("  ngspice 运行失败（环境限制，跳过桥接）:", str(e)[:160])
        if outn is None:
            skip("ngspice 桥接未在受限环境中完成（已降级为 SKIP，不记 PASS 结论）")
            skip("跳过 engine=auto 的 ngspice 选择")
        else:
            mn = outn["metrics"]
            check(outn["engine"] == "ngspice" and len(outn["findings"]) == len(out["findings"])
                  and abs(mn["v_dc_v"] - mt["v_dc_v"]) < 0.02
                  and mn["t50_ps"] > 0 and mn["v_max_v"] >= mn["v_dc_v"] - 0.05,
                  "ngspice 桥接：Vdc=%.2f V Vmax=%.2f V over=%.1f%% t50=%.1f ps rise=%.1f ps" % (
                      mn["v_dc_v"], mn["v_max_v"], mn["overshoot_pct"], mn["t50_ps"], mn["rise_10_90_ps"]))
            outa, _ = I.simulate_channel(ibs, model="OUT1", z0=50.0, td_ps=500.0, c_load_pf=2.0, engine="auto",
                                         workdir=work_dir)
            check(outa["engine"] == "ngspice" and outa["engine_requested"] == "auto",
                  "engine=auto 有 ngspice 时自动选 ngspice")
    else:
        skip("ngspice 未安装：跳过桥接（安装后设 NGSPICE_BIN 或放 tools/ngspice）")
        skip("跳过 engine=auto 的 ngspice 选择")


# ===================================================================== [B2] LTspice 桥接
def test_ltspice(work_dir):
    import struct as _st
    print("\n[B2] si_ibis LTspice 桥接（网表 / raw 解析 / 批处理瞬态 / CLI）")
    eq = {"vcc": 3.3, "rt_ps": 110.0, "ron_ohm": 50.0, "r_pkg_ohm": 0.1, "c_comp_pf": 2.0,
          "c_pkg_pf": 0.4, "l_pkg_nh": 1.5, "vinh": 2.0, "vinl": 0.8}
    deck = I._ltspice_deck(eq, 50.0, 500.0, 1e6, 2.0, 1560.0, 5.0)
    check("PWL(" in deck and "T1 n2 0 n3 0 Z0=50 TD=0.5n" in deck and ".tran 0" in deck
          and ".options plotwinsize=0" in deck and deck.strip().endswith(".end"),
          "LTspice 网表生成：PWL 源 / T 无损线 / .tran / plotwinsize=0")

    def _raw(pts, all_double=False):
        hdr = ("Title: synth\r\nDate: x\r\nPlotname: Transient Analysis\r\nFlags: real forward\r\n"
               "No. Variables: 3\r\nNo. Points: %d\r\nVariables:\r\n\t0\ttime\ttime\r\n"
               "\t1\tV(n2)\tvoltage\r\n\t2\tV(n3)\tvoltage\r\nBinary:\r\n" % len(pts)).encode("utf-16-le")
        body = b"".join((_st.pack("<3d", *p) if all_double else _st.pack("<d2f", *p)) for p in pts)
        return hdr + body

    pts = [(0.0, 0.0, 0.0), (1e-10, 1.0, 0.5), (2e-10, 2.0, 1.5), (3e-10, 3.0, 2.5)]
    rp = os.path.join(work_dir, "synth_mix.raw")
    with open(rp, "wb") as f:
        f.write(_raw(pts))
    tp, cols = I._parse_ltspice_raw(rp)
    check(len(tp) == 4 and abs(tp[1] - 100.0) < 1e-6 and abs(cols["v(n3)"][-1] - 2.5) < 1e-6
          and abs(cols["v(n2)"][1] - 1.0) < 1e-6,
          "raw 解析（UTF-16LE 头 + Binary，float64 时间 + float32 变量）：4 点，V(n3) 末值 2.5 V")
    rp2 = os.path.join(work_dir, "synth_dbl.raw")
    with open(rp2, "wb") as f:
        f.write(_raw(pts, all_double=True))
    tp2, cols2 = I._parse_ltspice_raw(rp2)
    check(len(tp2) == 4 and abs(tp2[3] - 300.0) < 1e-6 and abs(cols2["v(n3)"][2] - 1.5) < 1e-6,
          "raw 解析（全 float64 布局）：4 点，V(n3) 第 3 点 1.5 V")

    lt = I.detect_ltspice()
    if not lt:
        skip("LTspice 未安装：跳过批处理桥接（安装后自动探测或设 LTSPICE_BIN）")
        skip("跳过 LTspice 与内置引擎的瞬态对照")
        skip("跳过 si_ibis.py --engine ltspice 的 CLI 端到端")
        return
    ibs = os.path.join(work_dir, "selftest.ibs")
    base, _ = I.simulate_channel(ibs, model="OUT1", z0=50.0, td_ps=500.0, c_load_pf=2.0, engine="internal")
    try:
        outl, _ = I.simulate_channel(ibs, model="OUT1", z0=50.0, td_ps=500.0, c_load_pf=2.0,
                                     engine="ltspice", workdir=work_dir)
    except RuntimeError as e:
        print("  LTspice 运行失败（环境限制，跳过桥接）:", str(e)[:200])
        skip("LTspice 批处理未在受限环境中完成（记 SKIP，不计 PASS）")
        skip("跳过 LTspice 与内置引擎的瞬态对照")
        skip("跳过 si_ibis.py --engine ltspice 的 CLI 端到端")
        return
    ml, mb = outl["metrics"], base["metrics"]
    check(outl["engine"] == "ltspice" and ml["points"] >= 100 and abs(ml["v_dc_v"] - mb["v_dc_v"]) < 0.02
          and abs(ml["t50_ps"] - mb["t50_ps"]) <= 0.06 * mb["t50_ps"]
          and abs(ml["overshoot_pct"] - mb["overshoot_pct"]) <= 4.0 and ml["meets_vinh"] == mb["meets_vinh"],
          "LTspice 批处理瞬态：Vdc=%.2f V Vmax=%.2f V over=%.1f%% t50=%.1f ps rise=%.1f ps ring=%d（%d 点）" % (
              ml["v_dc_v"], ml["v_max_v"], ml["overshoot_pct"], ml["t50_ps"],
              ml["rise_10_90_ps"], ml["ring_count"], ml["points"]))
    check(bool(outl["ltspice_available"]) and I.detect_ltspice(lt) == lt,
          "LTspice 探测与显式路径：ltspice_available=%s" % bool(outl["ltspice_available"]))
    r = subprocess.run([sys.executable, os.path.join(HERE, "si_ibis.py"), "sim", ibs, "--model", "OUT1",
                        "--z0", "50", "--td-ps", "500", "--c-load-pf", "2", "--engine", "ltspice"],
                       capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=240)
    check(r.returncode == 0 and "engine=ltspice" in (r.stdout or ""),
          "CLI --engine ltspice 端到端：rc=%d，输出含 engine=ltspice" % r.returncode)


# ===================================================================== [C] si_rf
def _write_s2p(path, kind):
    with open(path, "w", encoding="utf-8") as f:
        if kind == "thru":
            f.write("# GHz S RI R 50\n")
            for i in range(201):
                f.write("%.6f 0 0 1 0 1 0 0 0\n" % (i * 0.05))
        elif kind == "z75":
            f.write("# GHz S MA R 50\n")
            for i in range(201):
                f.write("%.6f 0.2 0 %.6f 0 %.6f 0 0.2 0\n" % (i * 0.05, math.sqrt(0.96), math.sqrt(0.96)))
        elif kind == "delay":
            td = 250e-12
            f.write("# GHz S RI R 50\n")
            for i in range(201):
                fq = i * 0.05
                s21 = cmath.exp(-1j * 2 * math.pi * fq * 1e9 * td)
                f.write("%.6f 0.001 0 %.6f %.6f %.6f %.6f 0.001 0\n" % (
                    fq, s21.real, s21.imag, s21.real, s21.imag))
        elif kind == "cap":
            c = 0.5e-12
            f.write("# GHz S RI R 50\n")
            for i in range(201):
                fq = i * 0.05
                y = 1j * 2 * math.pi * fq * 1e9 * c
                s11 = -y * 50.0 / (2.0 + y * 50.0)
                s21 = 2.0 / (2.0 + y * 50.0)
                f.write("%.6f %.6f %.6f %.6f %.6f %.6f %.6f %.6f %.6f\n" % (
                    fq, s11.real, s11.imag, s21.real, s21.imag, s21.real, s21.imag, s11.real, s11.imag))


def test_rf(work_dir):
    print("\n[C] si_rf Touchstone / TDR")
    for k in ("thru", "z75", "delay", "cap"):
        _write_s2p(os.path.join(work_dir, k + ".s2p"), k)
    d = R.read_touchstone(os.path.join(work_dir, "delay.s2p"))
    check(d["nports"] == 2 and len(d["freqs_hz"]) == 201 and abs(d["freqs_hz"][-1] - 1e10) < 1,
          "内置解析：#GHz → 201 点，上限 %.3g Hz，Z0=%.0f" % (d["freqs_hz"][-1], d["z0"]))
    a = R.analyze_s2p(os.path.join(work_dir, "delay.s2p"), bit_rate_gbps=1.0, use_skrf=False)
    check(abs(a["group_delay_ps"] - 250.0) < 3.0 and abs(a["insertion_loss_db"]) < 0.05
          and a["return_loss_db"] > 50.0,
          "时延线：群时延=%.1f ps（真值 250）IL=%.2f dB RL=%.1f dB @ Nyquist %.2f GHz" % (
              a["group_delay_ps"], a["insertion_loss_db"], a["return_loss_db"], a["nyquist_hz"] / 1e9))
    z = R.analyze_s2p(os.path.join(work_dir, "z75.s2p"), use_skrf=False)
    t = z["tdr"]
    check(abs(t["z_tail_mean_ohm"] - 75.0) < 1.0 and abs(z["return_loss_db"] - 13.98) < 0.05,
          "75Ω 失配：TDR 尾部=%.2f Ω（Zmax %.1f），RL=%.2f dB（理论 13.98）" % (
              t["z_tail_mean_ohm"], t["z_max_ohm"], z["return_loss_db"]))
    cp = R.analyze_s2p(os.path.join(work_dir, "cap.s2p"), use_skrf=False)
    tc = cp["tdr"]
    check(tc["z_min_ohm"] < 48.0 and abs(tc["z_tail_mean_ohm"] - 50.0) < 1.0,
          "并联 0.5pF 电容：TDR 先下陷到 %.2f Ω（容性）再回到 %.2f Ω" % (
              tc["z_min_ohm"], tc["z_tail_mean_ohm"]))
    th = R.analyze_s2p(os.path.join(work_dir, "thru.s2p"), use_skrf=False)
    check(abs(th["tdr"]["z_tail_mean_ohm"] - 50.0) < 0.05 and th["insertion_loss_db"] > -0.01,
          "理想直通：TDR 平直 %.2f Ω，IL=%.2f dB" % (th["tdr"]["z_tail_mean_ohm"], th["insertion_loss_db"]))
    sk = R.detect_skrf()
    if sk:
        as_ = R.analyze_s2p(os.path.join(work_dir, "delay.s2p"), bit_rate_gbps=1.0, use_skrf=True)
        check(str(as_["backend"]).startswith("scikit-rf") and abs(as_["group_delay_ps"] - 250.0) < 3.0
              and not any("不一致" in w or "最大差" in w for w in as_.get("warnings", [])),
              "scikit-rf %s 后端与内置解析互校一致（群时延 %.1f ps，warnings=%d）" % (
                  sk, as_["group_delay_ps"], len(as_.get("warnings", []))))
    else:
        skip("scikit-rf 未安装：跳过可选后端（内置解析/纯 Python FFT 已测）")
    # 纯 Python FFT 与 numpy 对照
    vec = [complex(math.sin(i * 0.7), math.cos(i * 1.3)) for i in range(64)]
    fp = R._fft_pure(vec, inverse=False)
    if R._np is not None:
        import numpy as _np
        fn = list(_np.fft.fft(_np.asarray(vec, dtype=complex)))
        dm = max(abs(x - y) for x, y in zip(fp, fn))
        check(dm < 1e-8, "纯 Python 基 2 FFT 与 numpy 最大差 %.2e（N=64）" % dm)
    else:
        skip("numpy 未安装：跳过 FFT 对照（纯 Python FFT 路径已用于上述 TDR）")


# ===================================================================== [D] baseline
def test_baseline():
    print("\n[D] 误差带基准 si_baseline")
    rep = B.run_all()
    check(rep["n_anchors"] >= 6 and rep["out_of_band"] == 0,
          "锚点 %d 个：PASS %d，OUT_OF_BAND %d，最大偏差 %s%%" % (
              rep["n_anchors"], rep["passed"], rep["out_of_band"], rep["max_abs_dev_pct"]))
    check((rep.get("max_abs_dev_pct") or 99) < 5.0,
          "场解相对闭式/恒等式最大偏差 %.2f%%（<5%%）" % (rep.get("max_abs_dev_pct") or 0))
    fext = [a for a in rep["anchors"] if a["id"] == "sl_pair_fext_zero"]
    check(bool(fext) and fext[0]["status"] == "PASS",
          "带状线 FEXT=0 恒等式锚点 PASS（实测 %s%%）" % (fext[0]["value"] if fext else "-"))
    check(bool(rep.get("external_evidence")) and "不" in json.dumps(rep, ensure_ascii=False),
          "外部证据仅作记录、不冒充可复现锚点（含边界说明）")


# ===================================================================== [E] 集成
def _synth():
    stk = {
        "format": "eda_stackup", "_normalized": True,
        "signal_layers": {
            "1": {"layer": "1", "name": "Top Layer", "layer_type": "TOP", "mode": "microstrip",
                  "h_mm": 0.2103, "h_up_mm": 0.2103, "h_down_mm": 0.2103, "er": 4.4,
                  "tan_delta": 0.02, "cu_mm": 0.035, "refs": ["GND"], "ref_solid": True}},
        "layer_types": {"1": "microstrip"}, "aliases": {}, "warnings": [],
        "board_thickness_mm": 1.6, "via": {"er": 4.4, "clearance_mil": 8.0},
    }
    lines = []
    for net, x in (("MIPI_CSI_RX0_D0_P", 0.0), ("MIPI_CSI_RX0_D0_N", 14.0), ("MIPI_CSI_RX0_D1_P", 28.0)):
        lines.append({"net": net, "layer": "1", "x1": x, "y1": 0.0, "x2": x, "y2": 400.0, "w": 10.0})
    snap = {"lines": lines, "vias": [], "pads": [], "comps": [], "stackup": stk}
    return snap, stk


def test_integration(work_dir):
    print("\n[E] pcb_signal_check 集成（--mtl 与默认行为）")
    snap, stk = _synth()
    m0 = S.analyze(snap, simulate=True)
    ch0 = ((m0.get("timing_sim") or {}).get("simulation") or {}).get("channels") or []
    check(m0["crosstalk_mtl"]["status"] == "not_applicable" and ch0
          and ch0[0].get("zdiff_field_ohm") is None and ch0[0].get("zdiff_est_ohm") is not None,
          "默认参数旧行为：无场解 Zdiff（解析 %.1f Ω），crosstalk_mtl=not_applicable" % (
              ch0[0]["zdiff_est_ohm"] if ch0 else -1))
    check(not any(f["code"] == "XTALK_MTL" for f in m0["findings"]),
          "默认参数不产生 XTALK_MTL finding")

    m1 = S.analyze(snap, simulate=True, mtl=True)
    ch1 = ((m1.get("timing_sim") or {}).get("simulation") or {}).get("channels") or []
    c = ch1[0] if ch1 else {}
    check(c.get("zdiff_field_ohm") is not None and abs(c["zdiff_field_ohm"] - c["zdiff_used_ohm"]) < 1e-9
          and "2D 场解" in (c.get("zdiff_source") or "") and (c.get("mtl") or {}).get("converged") is True,
          "--mtl 场解 Zdiff=%.1f Ω（解析 %.1f Ω），grid=%s" % (
              c.get("zdiff_field_ohm") or 0, c.get("zdiff_est_ohm") or 0, (c.get("mtl") or {}).get("grid")))
    cm = m1["crosstalk_mtl"]
    vs = cm.get("victims") or {}
    v = vs.get("MIPI_CSI_RX0_D0_N")
    vmax = max(vs.values(), key=lambda d: d["next_total_pct"]) if vs else None
    check(cm["status"] == "ok" and cm["over_limit"] == 2 and v is not None and v["next_total_pct"] > 5.0
          and len(v["aggressors"]) == 1 and vmax is not None and vmax["net"] == "MIPI_CSI_RX0_D1_P"
          and len(vmax["aggressors"]) == 2 and vmax["next_total_pct"] > vmax["aggressors"][0]["next_pct"],
          "场解串扰：D0_N 受 1 条攻击线 NEXT=%.1f%%；D1_P 受 2 条叠加 NEXT=%.1f%%（>单条最大 %.1f%%），over_limit=%d" % (
              v["next_total_pct"] if v else -1, vmax["next_total_pct"] if vmax else -1,
              vmax["aggressors"][0]["next_pct"] if vmax else -1, cm["over_limit"]))
    check(all(a["net"] != "MIPI_CSI_RX0_D0_N" for a in (v or {}).get("aggressors", []))
          and any("互补线" in str(s.get("reason")) for s in cm.get("skipped", [])),
          "对内互补线（D0_N）已从对外串扰攻击线中剔除（skip 记录：%d 条）" % sum(
              1 for s in cm.get("skipped", []) if "互补线" in str(s.get("reason"))))
    xt = [f for f in m1["findings"] if f["code"] == "XTALK_MTL"]
    check(bool(xt) and xt[0]["severity"] in ("P1", "P2") and "弱耦合" in xt[0]["detail"] + xt[0]["title"],
          "XTALK_MTL finding：%s，%s" % (xt[0]["severity"] if xt else "-", xt[0]["title"] if xt else "-"))

    stkf = os.path.join(work_dir, "stk.json")
    snapf = os.path.join(work_dir, "snap.json")
    with open(stkf, "w", encoding="utf-8") as f:
        json.dump(stk, f)
    with open(snapf, "w", encoding="utf-8") as f:
        json.dump(snap, f)
    r = subprocess.run([sys.executable, SI, snapf, "--stackup", stkf, "--simulate", "--mtl"],
                       capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120)
    out = r.stdout or ""
    check(r.returncode == 0 and "串扰·场解" in out and "XTALK_MTL" in out,
          "CLI --mtl 端到端：退出码 %d，输出含场解串扰段与 XTALK_MTL finding" % r.returncode)
    r2 = subprocess.run([sys.executable, SI, snapf, "--stackup", stkf, "--simulate"],
                        capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120)
    out2 = r2.stdout or ""
    check(r2.returncode == 0 and "串扰·场解" not in out2 and "XTALK_MTL" not in out2,
          "CLI 默认（无 --mtl）输出不含场解串扰段（向后兼容）")
    # 档案 _meta 与新限值覆盖键
    raw = json.load(open(os.path.join(HERE, "si_profiles.json"), encoding="utf-8"))
    profs, _rules = S.load_profiles()
    check(len(profs) == 12 and raw["_meta"].get("xtalk_defaults", {}).get("next_max_pct") == 5.0
          and raw["_meta"]["version"] == "1.9.0",
          "si_profiles.json：12 个档案，_meta 1.9.0 含 xtalk_defaults（D 级 5%% 参考）")


def main():
    work = _mkwork("main")
    try:
        test_mtl()
        test_ibis(work)
        test_ltspice(work)
        test_rf(work)
        test_baseline()
        test_integration(work)
    finally:
        shutil.rmtree(work, ignore_errors=True)
    print("\n=== selftest_v18: PASS %d / FAIL %d / SKIP %d（SKIP 为环境缺失项，不计 PASS） ===" % (PASS, FAIL, SKIP))
    return 0 if FAIL == 0 else 1


if __name__ == "__main__":
    for s in (sys.stdout, sys.stderr):
        if hasattr(s, "reconfigure"):
            try:
                s.reconfigure(encoding="utf-8")
            except Exception:
                pass
    sys.exit(main())
