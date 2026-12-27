# NOTICE

pcb-industrial-design（PCB 工业级设计 / 评审技能包）
Copyright 2026 pcb-industrial-design contributors

本仓库按 Apache License 2.0 授权，全文见根目录 `LICENSE`。

## 1. 设计参考与致谢（仅借鉴思路，未复制代码）

`references/10-memory-protocol.md` 的存储模型与维护机制参考了以下公开项目/文档的结构与交互方式，
**未复制其源代码**；`scripts/pcb_memory.py` 为本项目独立实现（纯 Python 标准库）：

- OpenClaw 记忆体系：<https://github.com/openclaw/openclaw>（`docs/concepts/memory.md`）
- fockus/skill-memory-bank：<https://github.com/fockus/skill-memory-bank>
- somestay07/claude-memory-skill：<https://github.com/somestay07/claude-memory-skill>
- lirrensi/memory-bank：<https://github.com/lirrensi/memory-bank>
- Anthropic Agent Skills 规范与渐进披露说明：<https://agentskills.io/specification>

上述项目名称与著作权归各自作者所有，本项目与它们不存在隶属或背书关系。

## 2. 标准与文献引用

文档中引用的标准、书籍、应用笔记（IPC-7525C、IPC-2221、IPC-2152、IPC-4761、IPC-7351、J-STD-001、
TI AN-1149 / AN-1229、ST AN2867、Intel AN754 等）仅以**标准号、条款主题与工程经验数值**的形式被讨论；
未附标准原文。标准全文请通过 IPC、IEC、各标准化组织或授权渠道购买正版。
各标准与文献的适用等级（A/B/C/D）见 `references/08-standards-bibliography.md`。

## 3. 商标与第三方名称

- 嘉立创、EasyEDA、JLCPCB 等名称与标识归其权利人所有；
- 正点原子、ATK-DLRV1126B、RV1126BJ 等名称用于说明参考来源与案例，归其权利人所有；
- 本项目与上述厂商**无隶属、合作或官方背书关系**，也不包含其任何工程文件、Gerber、封装库或专有资料。

## 4. 示例与数据

- 文档中的板级数字（94×63 mm、579 焊盘、447 钢网开孔、127.9 Ω 等）是作者项目的实测样例，用于说明方法；
- `references/10-memory-protocol.md` §10 的用户画像与项目事实为脱敏示例；
- 用户真实记忆不存放在本仓库，默认写入 `~/.pcb-industrial-design/` 与项目 `.pcb-memory/`。
