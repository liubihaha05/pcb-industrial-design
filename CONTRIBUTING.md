# 贡献指南

感谢愿意改进 `pcb-industrial-design`。为了让修改可验证、可追溯、可发布，请先读本页。

## 1. 适合贡献的内容

- 修正文档中过时、表述错误或缺乏依据的阈值/结论；
- 为 `references/08-standards-bibliography.md` 补充更权威、可公开引用的标准/书籍/应用笔记；
- 修复脚本 bug、增加边界校验、补充自测用例；
- 改进跨平台兼容性（Windows / Linux / macOS）与中文输出；
- 增加真实板型（2/4/6/8 层、不同工艺）的通用模板或检查清单。

**不接收**：

- 任何真实项目的 Gerber、工程文件、原理图、板厂资料、客户数据或个人信息；
- 个人习惯画像（`habits.json`、`PROFILE.md`、`.pcb-memory/`）与任何本机绝对路径；
- 修改/绕过嘉立创 EDA 网关鉴权、自动下单、付款或对外发送内容的功能；
- 承诺“保证过 DRC / 保证良率 / 替代工程师签核”的表述。

## 2. 依据要求（阈值与规则）

新增或修改任何数值阈值、判据时，必须在 `references/08-standards-bibliography.md` 标明依据等级：

| 等级 | 含义 | 示例 |
|---|---|---|
| A | 公开标准/规范（注明标准号与条款主题） | IPC-7525 钢网面积比、IPC-4761 盘中孔类型 |
| B | 板厂工艺规范 | 阻焊坝、丝印最小线宽、开窗补偿 |
| C | 厂商应用笔记/数据手册 | TI AN-1149、ST AN2867、芯片硬件设计指南 |
| D | 经验值（需写明适用条件与失效边界） | 去耦电容 1.5 mm、晶振 5 mm |

禁止把 D 级经验值写成“标准规定”或“不合格”；禁止引用无法追溯的口口相传数字。

## 3. 修改脚本

- 运行环境：Python 3.8+；除 `gerber_check.py` 使用 Pillow 外，其余脚本**仅用标准库**；
- 所有脚本 stdout/stderr 必须能 UTF-8 输出（已有 `_utf8_stdio()` 写法可参考）；
- CLI 失败必须返回非零退出码，并给出可读错误，不要只抛 traceback；
- 新行为必须补自测：协议/离线行为放 `scripts/selftest_gateway.py`，记忆系统放 `scripts/selftest_memory.py`；
- 不要写入网络请求、遥测、外部上报或自动下载。

## 4. 本地验证（提交前必须全绿）

```bash
python -m pip install pillow
python scripts/repo_check.py          # 合规/隐私/引用检查
python scripts/selftest_gateway.py    # 期望 40 passed, 0 failed
python scripts/selftest_memory.py     # 期望 37 passed, 0 failed
python scripts/package.py             # 生成 dist/ 与 SHA256SUMS，确认能打包
```

如修改了 `references/` 或 `SKILL.md`，请同步：

- `SKILL.md` 路由表（如新增参考手册）；
- `references/08-standards-bibliography.md`（如新增阈值/依据）；
- `CHANGELOG.md` 的 `Unreleased` 或新版本小节；
- `README.md` 的目录树与自测数量（如有变化）。

## 5. 提交与 PR

- 分支：从 `main` 拉出 `fix/...` 或 `feat/...`；
- 提交信息建议采用 Conventional Commits：`fix(gerber_check): ...`、`docs(08): ...`；
- PR 请填写 `.github/PULL_REQUEST_TEMPLATE.md`，说明“改了什么 / 为什么 / 如何验证”；
- 涉及规则变更时，请附上可公开引用的出处（标准号/论文/应用笔记链接），不要只写“经验”；
- 提交即表示你同意以 Apache-2.0 授权你的贡献。

## 6. 隐私与合规

- 提交前请运行 `python scripts/repo_check.py`，它会拒绝本机用户路径、项目 UUID 与记忆文件；
- 不要在 Issue/PR 中粘贴真实工程文件、客户名称、板厂报价或 token；
- 如发现敏感信息已进入仓库，请按 `SECURITY.md` 私下联系维护者，不要在公开 Issue 中扩散。
