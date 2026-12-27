<!-- 感谢贡献！请填写以下内容，并确认不含真实工程、凭据或个人信息。 -->

## 改了什么

- 

## 为什么 / 依据

- 规则或阈值变更请给出出处（标准号/书籍/应用笔记链接），并注明 A/B/C/D 依据等级。
- 关联 Issue：#

## 如何验证

- [ ] `python scripts/repo_check.py` → `REPO CHECK OK`
- [ ] `python scripts/selftest_gateway.py` → `RESULT: 40 passed, 0 failed`（若改了对应逻辑）
- [ ] `python scripts/selftest_memory.py` → `RESULT: 37 passed, 0 failed`（若改了对应逻辑）
- [ ] `python scripts/package.py` 可正常打包
- [ ] 如新增自测项，已同步 README / CHANGELOG / CI 说明

## 文档同步

- [ ] `CHANGELOG.md` 已更新（Unreleased 或版本小节）
- [ ] `SKILL.md` 路由 / 阈值 / 条目数已同步
- [ ] `references/08-standards-bibliography.md` 已登记新依据（如有）
- [ ] 版本号已按 SemVer 更新（如有发布意图）

## 隐私与边界

- [ ] 未包含真实工程、Gerber、客户数据、本机绝对路径、个人记忆文件或 token
- [ ] 未新增“保证过 DRC / 保证良率 / 替代工程师签核”的承诺
- [ ] 未新增绕过 EDA 网关鉴权、自动下单或对外发送内容的功能
