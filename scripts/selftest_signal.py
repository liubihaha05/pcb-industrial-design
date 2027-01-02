#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""selftest_signal.py — 导入层、信号线稳定性预筛与阻抗公式自测（纯标准库，临时目录）

覆盖：
  pcb_import.py: IPC-2581 / CSV / JSON、单位换算、别名、弧形警告、空输入与错误退出码
  pcb_audit.py: 对导入快照跑通（线宽/过孔统计）
  pcb_signal_check.py: 3W 串扰、线宽突变、差分 skew、回流孔、not_applicable、坏输入
  pcb_calc.py: HJ1980 / Wheeler / IPC-2141 交叉核对、带状线、旧命令兼容、非法参数
"""
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
IMPORT = os.path.join(HERE, "pcb_import.py")
AUDIT = os.path.join(HERE, "pcb_audit.py")
SI = os.path.join(HERE, "pcb_signal_check.py")
CALC = os.path.join(HERE, "pcb_calc.py")
PASS = FAIL = 0


def check(cond, msg):
    global PASS, FAIL
    if cond:
        PASS += 1
        print("  PASS  " + msg)
    else:
        FAIL += 1
        print("  FAIL  " + msg)


def run(script, *args):
    env = os.environ.copy()
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    r = subprocess.run([sys.executable, script] + list(args), env=env,
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    return r.returncode, (r.stdout or "").strip(), (r.stderr or "").strip()


IPC_XML = """<?xml version="1.0" encoding="UTF-8"?>
<IPC-2581 revision="B">
 <Content><FunctionMode mode="ASSY"/></Content>
 <DictionaryLineDesc><LineDesc id="LD1" lineWidth="0.2"/></DictionaryLineDesc>
 <DictionaryStandard><StandardPrimitive id="RECT1"><Rect x="1.0" y="0.8"/></StandardPrimitive></DictionaryStandard>
 <Ecad><CadData>
  <Layer name="TOP" layerFunction="SIGNAL"/>
  <Step name="PCB">
   <Component refDes="R1" layerRef="TOP"><Location x="10" y="10"/></Component>
   <LayerFeature layerRef="TOP"><Set net="MIPI_CLK_P">
     <Line startX="0" startY="0" endX="10" endY="0" lineDescRef="LD1"/>
     <Arc startX="0" startY="0.1" endX="10" endY="0.1" width="0.2"/>
     <Via diameter="0.6"><Location x="10" y="0"/><Drill diameter="0.3"/></Via>
     <Pad padstackDefRef="PS1"><Location x="10" y="10"/><StandardPrimitiveRef id="RECT1"/>
       <PinRef componentRef="R1" pin="1"/></Pad>
   </Set></LayerFeature>
   <LayerFeature layerRef="TOP"><Set net="MIPI_CLK_N">
     <Line startX="0" startY="0.5" endX="10" endY="0.5" width="0.2"/>
   </Set></LayerFeature>
  </Step>
 </CadData></Ecad>
 <LogicalNet name="MIPI_CLK_P"><PinRef componentRef="R1" pin="1"/></LogicalNet>
</IPC-2581>
"""


def main():
    tmp = tempfile.mkdtemp(prefix="pcb_sig_test_")
    try:
        print("[1] pcb_import.py: IPC-2581 解析")
        xml = os.path.join(tmp, "board.cvg")
        open(xml, "w", encoding="utf-8").write(IPC_XML)
        snap = os.path.join(tmp, "snap.json")
        rc, out, err = run(IMPORT, "--from", "ipc2581", xml, "-o", snap, "--unit", "mm")
        check(rc == 0 and os.path.isfile(snap), "IPC-2581 导入成功（.cvg）")
        check("弧形按起终点弦近似" in err, "弧形按弦近似并给出警告")
        import json
        s = json.load(open(snap, encoding="utf-8"))
        check(len(s["lines"]) == 3, "解析出 3 段线（含 Arc 弦）: %d" % len(s["lines"]))
        check(len(s["vias"]) == 1 and abs(s["vias"][0]["h"] - 11.811) < 0.05, "过孔钻孔 0.3mm→11.81mil")
        check(len(s["pads"]) == 1 and abs(s["pads"][0]["w"] - 39.3701) < 0.05, "焊盘尺寸经 StandardPrimitive 字典解析")
        check(s["pads"][0]["net"] == "MIPI_CLK_P", "LogicalNet 反查焊盘网络")
        check(len(s["comps"]) == 1 and s["comps"][0]["des"] == "R1", "器件 refDes 解析")

        print("[2] pcb_import.py: CSV / JSON / 空输入")
        csv_dir = os.path.join(tmp, "csv")
        os.makedirs(csv_dir)
        open(os.path.join(csv_dir, "lines.csv"), "w", encoding="utf-8").write(
            "start_x,start_y,end_x,end_y,track_width,net_name,layer\n"
            "0,0,10,0,0.2,NET_A,TOP\n")
        open(os.path.join(csv_dir, "vias.csv"), "w", encoding="utf-8").write(
            "x,y,outer,drill,net\n10,0,0.6,0.3,GND\n")
        open(os.path.join(csv_dir, "pads.csv"), "w", encoding="utf-8").write(
            "x,y,width,height,drill,net,layer\n10,10,1.0,0.8,0.0,NET_A,TOP\n")
        open(os.path.join(csv_dir, "comps.csv"), "w", encoding="utf-8").write(
            "designator,layer\nR1,TOP\n")
        csv_snap = os.path.join(tmp, "csv_snap.json")
        rc, _, err = run(IMPORT, "--from", "csv", csv_dir, "-o", csv_snap, "--unit", "mm")
        c = json.load(open(csv_snap, encoding="utf-8"))
        check(rc == 0 and abs(c["lines"][0]["w"] - 7.874) < 0.05, "CSV 别名与单位换算正确")
        check(c["pads"][0]["h"] == 31.4961 and c["pads"][0]["hole"] == 0.0,
              "焊盘 height 与 drill 不混淆（%s / %s）" % (c["pads"][0]["h"], c["pads"][0]["hole"]))
        raw_json = os.path.join(tmp, "raw.json")
        open(raw_json, "w", encoding="utf-8").write(json.dumps(
            {"lines": [{"startX": 0, "startY": 0, "endX": 10, "endY": 0, "width": 8, "net": "N"}]}))
        rc, out, _ = run(IMPORT, "--from", "json", raw_json, "--unit", "mil")
        d = json.loads(out)
        check(rc == 0 and d["lines"][0]["w"] == 8.0, "JSON 别名与 mil 单位直通")
        empty = os.path.join(tmp, "empty.xml")
        open(empty, "w", encoding="utf-8").write("<IPC-2581><Content/></IPC-2581>")
        rc, _, _ = run(IMPORT, "--from", "ipc2581", empty, "-o", os.path.join(tmp, "e.json"))
        check(rc == 1, "空 IPC-2581 返回 1（不静默出空快照）")
        rc, _, _ = run(IMPORT, "--from", "ipc2581", xml, "--unit", "furlong")
        check(rc != 0, "非法单位返回非 0")
        rc, _, _ = run(IMPORT, "--from", "ipc2581", os.path.join(tmp, "missing.xml"))
        check(rc == 1, "缺文件返回 1")

        print("[3] pcb_audit.py 与 pcb_signal_check.py 对接统一快照")
        rc, out, _ = run(AUDIT, snap)
        check(rc == 0 and "线宽: min" in out and "过孔:" in out, "pcb_audit 能读导入快照")
        si_json = os.path.join(tmp, "si.json")
        rc, out, _ = run(SI, snap, "--json", si_json)
        check(rc == 0 and os.path.isfile(si_json), "pcb_signal_check 跑通并输出 JSON")
        si = json.load(open(si_json, encoding="utf-8"))
        check(si["crosstalk_3w"]["count"] >= 1, "检出 3W 长距离并行串扰候选: %d" % si["crosstalk_3w"]["count"])
        check(si["diff_pair"]["pairs_found"] >= 1, "自动识别差分对 MIPI_CLK_P/N")
        check(len(si["not_applicable"]) >= 2, "缺平面/叠层/板框时输出 not_applicable（不臆造）")

        print("[4] 线宽突变 / 回流孔 / 差分 skew / 参数校验")
        s2 = {"lines": [
            {"x1": 0, "y1": 0, "x2": 800, "y2": 0, "w": 10, "net": "MIPI_D0_P", "layer": "TOP"},
            {"x1": 800, "y1": 0, "x2": 1600, "y2": 0, "w": 4, "net": "MIPI_D0_P", "layer": "TOP"},
            {"x1": 0, "y1": 40, "x2": 800, "y2": 40, "w": 10, "net": "MIPI_D0_N", "layer": "TOP"},
        ], "vias": [{"x": 0, "y": 0, "d": 24, "h": 12, "net": "MIPI_D0_P"},
                   {"x": 1000, "y": 100, "d": 24, "h": 12, "net": "GND"}], "pads": [], "comps": []}
        p2 = os.path.join(tmp, "s2.json")
        open(p2, "w", encoding="utf-8").write(json.dumps(s2))
        rc, out, _ = run(SI, p2, "--json", os.path.join(tmp, "si2.json"))
        m2 = json.load(open(os.path.join(tmp, "si2.json"), encoding="utf-8"))
        check(rc == 0 and m2["width_discontinuity"]["count"] >= 1, "检出线宽突变/阻抗不连续")
        check(m2["diff_pair"]["skew_over_count"] == 1, "检出差分对内 skew 超限")
        check(m2["return_via"]["missing_1mm_count"] == 1, "检出高速过孔 1mm 内缺 GND 回流孔")
        rc, _, _ = run(SI, p2, "--gap-factor", "-1")
        check(rc == 2, "非法参数返回 2")
        rc, _, _ = run(SI, os.path.join(tmp, "e.json"))
        check(rc == 1, "空快照返回 1")
        rc, _, _ = run(SI, os.path.join(tmp, "no_such.json"))
        check(rc == 1, "坏 JSON 返回 1")

        print("[5] pcb_calc.py 多模型阻抗公式")
        rc, out, _ = run(CALC, "compare", "10", "8.283", "4.4", "--t", "1.378", "--s", "9.7")
        check(rc == 0 and "HJ 1980" in out and "Wheeler/Wadell" in out and "IPC-2141A" in out,
              "compare 输出 4 种模型")
        sys.path.insert(0, HERE)
        import pcb_calc
        hj = pcb_calc.z0_hj(10, 8.283, 1.378, 4.4)
        wh = pcb_calc.z0_wheeler(10, 8.283, 1.378, 4.4)
        check(abs((wh - hj) / hj) < 0.01, "Wheeler 相对 HJ1980 偏差 <1%%（实测 %.2f%%）" % (100 * (wh - hj) / hj))
        check(abs(pcb_calc.z0_stripline(6, 16, 1.378, 3.66) - 50.0) < 0.5,
              "对称带状线示例（W=6,b=16,t=1.378,er=3.66）≈50Ω")
        rc, out, _ = run(CALC, "zdiff", "10", "9.7", "8.283", "4.4")
        check(rc == 0 and "127.9" in out, "旧 zdiff 命令保持 127.9Ω 兼容")
        check("适用范围" in out, "zdiff 输出带适用范围提醒")
        rc, _, _ = run(CALC, "z0", "0", "8.283", "4.4")
        check(rc != 0, "非法几何返回非 0")

        print("[6] 企业级审查：时序判据与 Bogatin 串扰定量表")
        sys.path.insert(0, HERE)
        import pcb_signal_check as ent
        tb = ent.timing_budget(clock_mhz=100, length_mm=50)
        check(abs(tb["rise_time_ns"] - 1.0) < 1e-9, "100MHz → RT≈1ns（Bogatin 附录 B.1）")
        check(abs(tb["bandwidth_mhz"] - 350.0) < 1e-6, "BW=0.35/RT=350MHz（B.3）")
        check(abs(tb["front_space_mm"] - 152.4) < 0.01, "前沿空间延伸=6 in/ns×RT=152.4mm（B.32）")
        check(abs(tb["max_unterminated_mm"] - 25.4) < 0.01, "无端接最大长度=RT(in)=25.4mm（式 8.13）")
        check(abs(tb["next_saturation_mm"] - 76.2) < 0.01, "NEXT 饱和长度=前沿一半=76.2mm（§10.20）")
        check(tb["need_termination"] and abs(tb["td_over_rt"] - 0.335) < 0.01, "TD/RT>20% 判需端接（§8.9）")
        check(ent.timing_budget()["status"] == "not_applicable", "无 RT/时钟时诚实 not_applicable")
        check([ent.estimate_crosstalk(x, "microstrip", 100, 1000)[0] for x in (1, 2, 3)] == [5.0, 2.0, 1.0],
              "50Ω 微带 NEXT 表 5%/2%/1%（B.74-76）")
        check([ent.estimate_crosstalk(x, "stripline", 100, 1000)[0] for x in (1, 2, 3)] == [6.0, 2.0, 0.5],
              "50Ω 带状线 NEXT 表 6%/2%/0.5%（B.77-79）")
        check(abs(ent.estimate_crosstalk(1, "microstrip", 1000, 1000)[1] - 4.0) < 1e-6,
              "微带 FEXT=4%×TD/RT（B.80）")
        check(ent.estimate_crosstalk(1, "stripline", 1000, 1000)[1] == 0.0, "带状线 FEXT≈0（B.83）")

        print("[7] 企业级审查：接口档案与 CLI 新参数")
        profs, rules = ent.load_profiles()
        check(len(profs) >= 10, "接口档案库 >=10 个（实得 %d）" % len(profs))
        check(ent.infer_profile("MIPI_CSI_D0_P", rules) == "mipi_csi", "MIPI CSI 自动匹配档案")
        check(ent.infer_profile("HDMI_TX2_P", rules) == "hdmi", "HDMI 自动匹配档案")
        check(ent.infer_profile("GPIO_LED", rules) == "generic_hs", "未知接口落入 generic_hs（不得当通过）")

        ent_snap = {
            "lines": [
                {"x1": 0, "y1": 0, "x2": 1000, "y2": 0, "w": 10, "net": "MIPI_CSI_D0_P", "layer": "TOP"},
                {"x1": 0, "y1": 20, "x2": 1000, "y2": 20, "w": 10, "net": "MIPI_CSI_D0_N", "layer": "TOP"},
                {"x1": 1000, "y1": 0, "x2": 1000, "y2": 2000, "w": 10, "net": "MIPI_CSI_D0_P", "layer": "TOP"},
                {"x1": 1000, "y1": 20, "x2": 1200, "y2": 20, "w": 5, "net": "MIPI_CSI_D0_N", "layer": "TOP"},
            ],
            "vias": [{"x": 500, "y": 0, "d": 24, "h": 12, "net": "MIPI_CSI_D0_P"},
                     {"x": 500, "y": 20, "d": 24, "h": 12, "net": "MIPI_CSI_D0_N"}],
            "pads": [], "comps": [],
        }
        ep = os.path.join(tmp, "ent.json")
        open(ep, "w", encoding="utf-8").write(json.dumps(ent_snap))
        sp = os.path.join(tmp, "splits.json")
        open(sp, "w", encoding="utf-8").write(json.dumps([{"x1": 300, "y1": -100, "x2": 300, "y2": 100, "layer": "L2"}]))
        ol = os.path.join(tmp, "outline.json")
        open(ol, "w", encoding="utf-8").write(json.dumps([{"x": -10, "y": -10}, {"x": 2000, "y": -10},
                                                         {"x": 2000, "y": 3000}, {"x": -10, "y": 3000}]))
        st = os.path.join(tmp, "stackup.json")
        open(st, "w", encoding="utf-8").write(json.dumps(
            {"board_thickness_mm": 1.6, "signal_layers": {"MIPI_CSI_D0_P": 0.2, "MIPI_CSI_D0_N": 0.2}}))
        ejson = os.path.join(tmp, "ent_si.json")
        rc, out, err = run(SI, ep, "--profile", "mipi_csi", "--rise-time-ns", "0.5",
                           "--splits", sp, "--outline", ol, "--stackup", st, "--json", ejson)
        check(rc == 0 and os.path.isfile(ejson), "企业级 CLI 全参数跑通")
        em = json.load(open(ejson, encoding="utf-8"))
        codes = [f["code"] for f in em["findings"]]
        for c in ("PLANE_SPLIT", "RETURN_VIA", "VIA_STUB", "DIFF_SKEW", "IMPEDANCE_STEP", "EDGE_CLEARANCE"):
            check(c in codes, "检出 %s" % c)
        check(em["gate_decision"]["status"] == "BLOCK" and em["gate_decision"]["p0"] >= 4,
              "P0 缺陷触发 BLOCK 门禁")
        check(len(em["signoff_gates"]) == 4, "四道签核闸完整列出")
        check(any("termination_topology" in n for n in em["not_applicable"]),
              "缺端接/BOM 时不臆造端接合规")
        check(any("pdn_target_impedance" in n for n in em["not_applicable"]),
              "缺电流/纹波时不臆造 PDN 目标阻抗")
        check(em["diff_pair"]["detail"][0]["profile"] == "mipi_csi", "差分对关联接口档案")
        check(em["diff_pair"]["detail"][0]["limit_mil"] == 2.0, "MIPI profile 收紧对内 skew 至 2 mil")
        check(em["via_enterprise"]["return_via_max_mm"] < 0.8, "MIPI 回流孔距离按 profile 收紧至 30 mil")
        rc, out, _ = run(SI, ep, "--profile", "no_such_profile")
        check(rc == 2, "非法 --profile 返回 2")
        rc, out, _ = run(SI, ep, "--rise-time-ns", "-1")
        check(rc == 2, "非法 --rise-time-ns 返回 2")
        rc, out, _ = run(SI, ep, "--clock-mhz", "100", "--json", os.path.join(tmp, "clk.json"))
        check(rc == 0 and "100MHz" not in out and "RT=1.000 ns" in out, "仅给时钟频率时按 RT≈0.1/f 推导")

        print("[8] 企业级审查：蛇形/锐角/支线/过孔对称/长度上限")
        ed = {
            "lines": [
                {"x1": 0, "y1": 0, "x2": 2000, "y2": 0, "w": 10, "net": "HDMI_TX0_P", "layer": "TOP"},
                {"x1": 2000, "y1": 0, "x2": 2000, "y2": 20, "w": 10, "net": "HDMI_TX0_P", "layer": "TOP"},
                {"x1": 2000, "y1": 20, "x2": 0, "y2": 20, "w": 10, "net": "HDMI_TX0_P", "layer": "TOP"},
                {"x1": 0, "y1": 20, "x2": 0, "y2": 0, "w": 10, "net": "HDMI_TX0_P", "layer": "TOP"},
                {"x1": 0, "y1": 300, "x2": 500, "y2": 300, "w": 10, "net": "HDMI_TX0_N", "layer": "TOP"},
                {"x1": 500, "y1": 300, "x2": 100, "y2": 290, "w": 10, "net": "HDMI_TX0_N", "layer": "TOP"},
                {"x1": 400, "y1": 0, "x2": 400, "y2": 1000, "w": 10, "net": "HDMI_TX1_P", "layer": "TOP"},
                {"x1": 400, "y1": 1000, "x2": 900, "y2": 1000, "w": 10, "net": "HDMI_TX1_P", "layer": "TOP"},
                {"x1": 0, "y1": 500, "x2": 1000, "y2": 500, "w": 10, "net": "HDMI_TX1_P", "layer": "TOP"},
                {"x1": 1000, "y1": 500, "x2": 2000, "y2": 500, "w": 10, "net": "HDMI_TX1_P", "layer": "TOP"},
                {"x1": 1000, "y1": 500, "x2": 1000, "y2": 1100, "w": 10, "net": "HDMI_TX1_P", "layer": "TOP"},
            ],
            "vias": [{"x": 100, "y": 0, "d": 24, "h": 12, "net": "HDMI_TX0_P"},
                     {"x": 100, "y": 300, "d": 24, "h": 12, "net": "HDMI_TX0_N"},
                     {"x": 200, "y": 300, "d": 24, "h": 12, "net": "HDMI_TX0_N"}],
            "pads": [], "comps": [],
        }
        em2 = ent.analyze(ed, profile="hdmi", rt_ns=0.2)
        c2 = [f["code"] for f in em2["findings"]]
        check(em2["serpentine"]["count"] >= 1, "检出蛇形折返自耦合")
        check(em2["corners"]["right_angle_count"] >= 1, "检出 90° 拐角")
        check(em2["branch_stub"]["count"] >= 1, "检出长支线/T 分支")
        check("DIFF_VIA_ASYM" in c2, "检出差分对过孔数不对称")
        check("DIFF_MAX_LEN" in c2, "HDMI 超 63.5mm 长度上限触发 P0")
        check("ACUTE_CORNER" in c2, "检出锐角走线")
        check(em2["gate_decision"]["status"] == "BLOCK", "多项 P0 维持 BLOCK")
    finally:
        import shutil
        shutil.rmtree(tmp, ignore_errors=True)
    print("\nSELFTEST SIGNAL: %d passed, %d failed" % (PASS, FAIL))
    return 0 if FAIL == 0 else 1


if __name__ == "__main__":
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    sys.exit(main())
