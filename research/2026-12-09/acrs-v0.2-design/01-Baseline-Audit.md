# ACRS v0.2 Phase 1 · v0.1.0 基线审计

2026-12-09 · READ_ONLY_BASELINE_AUDIT · **BASELINE_AUDIT_PASSED**。

读取了 v0.1.0 的八个原始 Skill 文件、基线报告、P2 实验性修订、Closure 2 综合报告、证据矩阵、量化结果与设计依据。本轮代码、安装和全局配置保持原样。原临时工作树仍缺失，使用主研究仓库、持久备份与冻结 Git 对象复核。

## 来源与字节核验

- 安装副本位于 local-skill:agent-code-reliability/。研究副本相对 ROAC 根位于 skills/agent-code-reliability/。持久副本在 source-repo: 下的同一相对位置。
- 冻结 Git 版本为 712709311dd2382d2ea9184b3b9dc52eca87d397。主仓库当前 HEAD 为 9f5381a41fd3da6804ff33088d7bbb19f5a01712。P2 提案单列，以 f0894a9eb9a44a9aacf4c31f46af26a628990493 的实际对象及持久副本复核。
- 八份源码均为普通文件，无额外文件、符号链接或字节版本差异。安装、研究副本、持久副本与冻结 Git 的比对均为 8/8。基线报告在研究、持久副本与冻结 Git 三方匹配，合并后冻结清单为 9/9。八份源码共 16,427 字节，SKILL.md 为 38 行。
- 19 次本地 Markdown 相对链接引用均定位到文件，Skill 相对链接在安装目录中也可解析。research-basis.md 的四个源码引用按其声明的 ROAC 相对路径和历史提交逐个核对，用于研究溯源。25 次外部链接引用按静态文档记录，本轮没有访问。外部链接不作为运行前置。
- Closure 2 ZIP 的 CRC、六个唯一成员、五项清单和内部清单字节均匹配。逐条读取 36 项 Claim，重新计算其主证据与支持证据所涉及的 46 个不同位置的实际摘要。该步骤核验字节与研究标签，不重跑历史实验。

| 历史锚点 | 本地实际 SHA-256 |
|---|---|
| ROAC-Closure-2-Review.zip | `1d7e527fbda8796f01dc0b6734b73a4753d69918c6d33ccf4cd0346134c8fe5d` |
| artifact-manifest-roac-closure-2.sha256 | `e5ccd59da83cd98de0182093f857dd054eb222004710078bb22e63b6fe79cb26` |
| ROAC-Claim-Evidence-Matrix.csv | `055c86875dae807370a0d6c1207b2816b8ab87031931798f0df857b3dd41e206` |
| ROAC-ACRS-v0.2-Design-Basis.md | `0b3ebd8f4bce8c3099c5ab20fe8a7f7feb7399da6e1a9812019d6ae928568430` |
| artifact-manifest-acrs-v0.1.0.sha256 | `baf790c11504a722efa992f3244e2ba473707064e916981fb5486f66e3864a7d` |
| ACRS-Experimental-Revision.md | `d858475191e06ebc1b47c13610132ff983b6ccdba2618dd257d457ada8e9d464` |

| 冻结 v0.1.0 文件（相对仓库根） | SHA-256 | 字节／行 | 匹配副本 |
|---|---|---:|---|
| skills/agent-code-reliability/SKILL.md | `d888261dfe2c893e093c680925121f4347d9f8f39c7b759849565b58cf94da58` | 3,684 / 38 | 安装、研究、持久及 Git |
| skills/agent-code-reliability/agents/openai.yaml | `e5b7f306dbe21c29450a4f6554dace564683fc2e7b79a6b0cebbdcf80fbc0250` | 242 / 4 | 安装、研究、持久及 Git |
| skills/agent-code-reliability/references/acceptance.md | `3c9dc02aed49aca943977804054301a7b2591d139bfb25ecbf061e7347bf0ff0` | 1,854 / 14 | 安装、研究、持久及 Git |
| skills/agent-code-reliability/references/evidence-report.md | `3e768c6030e4b7bd5cbebd84457771996229776f51311b3c4d4e8b2082fd417f` | 1,669 / 23 | 安装、研究、持久及 Git |
| skills/agent-code-reliability/references/oracle-audit.md | `5035c958cdf2b198b2b3341596cb946a7da7a6ce644907912b86c38825efa24a` | 2,138 / 26 | 安装、研究、持久及 Git |
| skills/agent-code-reliability/references/research-basis.md | `db43bd13dec2a5e21ac52e945384497b70fafd855c4cd87b875f8050e2381e0e` | 2,180 / 28 | 安装、研究、持久及 Git |
| skills/agent-code-reliability/references/risk-levels.md | `a294a0b146684d0e5caf2b38c2a4e44e1db2d9ace49e1005e0cf1fa6ec67c385` | 1,946 / 15 | 安装、研究、持久及 Git |
| skills/agent-code-reliability/references/toolchain.md | `359f6ea30d6581401dc52e180ac53cda7ab5de3c7b83020585483ea326bcd0f6` | 2,714 / 19 | 安装、研究、持久及 Git |
| reports/Agent-Code-Reliability-Skill-Report.md | `fa76a3e758da63828f8940c345e1d62b84400a6c4c9a7fa3ca5e3a14680bf31f` | 6,758 / 65 | 研究、持久及 Git |

## A01–A14 规则审计

以下行号对应上表冻结字节。Skill 文件名相对其研究目录，P2 指 reports/ACRS-Experimental-Revision.md。决定列记录一项主处置。缺口是本次文字设计观察或待验证事项，只有实际证据支持的行为才作为确认缺陷。预算和潜在成本均待现场测量。

| ID | 原始定位及现有行为 | 缺口及研究依据 | 主处置／额外成本 |
|---|---|---|---|
| A01 风险分级 | SKILL.md 12–14。risk-levels.md 3–14。按后果、可逆性与覆盖选择最高适用 L1–L4，区分只读与实施 | 阶梯明确。E-05、F-02、F-03 仅支持按风险展开讨论 | KEEP。通常只需说明理由，高风险另核授权 |
| A02 外部风险下限 | SKILL.md 8、12–14 服从政策并选最高适用级。P2 7–9 才写明强制下限来源及批准者 | 已安装版未定义多个下限取最高、缺失来源及受授权豁免的处置。E-05，P2 提案 | NEW。政策定位与歧义升级可能增加人工等待 |
| A03 验证预算 | SKILL.md 14。risk-levels.md 5–10、15。建议 30/120/300 秒，L4 由用户或协议决定，用于规划 | 基线未命名“默认增量”，也未规定到点终止。F-09 只覆盖已知被测开销 | KEEP。原数值不变。设计说明将其用于任务验证成本，开发和等待分开 |
| A04 停止条件 | SKILL.md 22–23。risk-levels.md 15。P2 18–20。原版遇阻说明、歧义暂停，P2 提议次数及升级 | 需要统一重复失败、无新证据、预算和外部门禁的转接点。E-04、E-05、H-03 | REFINE。默认至多两轮有可检验假设的循环，按需小记首次失败与结论。最佳次数未测 |
| A05 验收独立性 | SKILL.md 21、27–29。acceptance.md 5–8。区分开发验证、独立预期与实际权限，L4 要独立验证上下文 | 原基础明确。F-02、M-01、E-02 支持保留。独立预期与写保护分别报告 | KEEP。L3/L4 的独立审查或夹具准备是主要额外成本 |
| A06 Oracle 可靠性 | SKILL.md 22。oracle-audit.md 3–11、15–26。检查规格、输入、异常位置和预期，保存反例 | 入口与验收冲突处理放入同一模块。M-01、M-02、M-03、M-06。新类型契约不能追溯改写 Pilot | MERGE。复用独立预期或小反例，避免重复推导 |
| A07 测试修改策略 | SKILL.md 27。acceptance.md 14。P2 18、26。保护批准的断言，允许根据规格修复错误测试 | 明示开发、受控验收与外部维护的授权。F-06、E-03、H-01。合成案例不可作真实退化率 | REFINE。审查修改前后预期及覆盖，受保护更改交独立批准 |
| A08 首次失败保存 | SKILL.md 21–22、27。oracle-audit.md 7–10。evidence-report.md 12。保存首次可复现失败，先归因再回归 | 已有明确规则。F-04、F-05、M-04 支持继续保留原始与修复结果 | KEEP。复用现有 CI 或测试摘要，涉及敏感数据按授权 |
| A09 证据状态 | SKILL.md 23、29。evidence-report.md 9–23。原整体允许 PARTIAL，未执行写 NOT_RUN，无法确认写 NOT_VERIFIED | 需要区分单项、整体和阻断。F-07、F-08、M-05、M-09 提供例子 | REFINE。新版用 NOT_EXECUTED 表示新记录未执行，PARTIAL 仅描述部分已验证，不改历史标签。少量补记门禁 |
| A10 触发及加载 | SKILL.md 2–3。agents/openai.yaml 1–4。基线报告 13–15、21、40、63–65。description 声明适用范围，default_prompt 提供显式调用文本 | 历史 skills/list 只证实两个上下文可发现。动态加载、自动触发、实际行为和遵从均 NOT_VERIFIED。H-03，P2 11–13 | REFINE。补足正负范围与四层观测，未来动态评价另审批 |
| A11 正常辅助操作 | toolchain.md 3–5、17–19 建议检查项目与 Git。v0.1.0 无固定轨迹规则，未明确未匹配事件的处置标准 | M-07、F-08、F-14、H-04。真实 B1 与 Agent Plane 反事实分开，未确认错误拒绝 | NEW。授权、影响、项目规则和证据共同裁定。高风险未决时有复查成本 |
| A12 工具链复用 | SKILL.md 18、21。toolchain.md 3–5、17–19。优先现有命令和等价替代，新增全局依赖须批准 | E-08、F-13 支持保持现有低开销路径。单项工具缺失不是已确认治理缺陷 | KEEP。仅对真实能力缺口进行补证 |
| A13 参考加载范围 | SKILL.md 31–38。六个参考各有明确加载条件。research-basis.md 25 指向维护溯源 | 原设计范围合适。D10 背景不应进入普通任务负担 | KEEP。默认只载核心，报告和研究资料按需 |
| A14 强制门禁与提示约束 | acceptance.md 6–7 已区分独立上下文与权限。P2 22–29 已提议强制来源与文字规则分列 | M-08、M-09、F-10、E-04。提示与终态哈希都不能证明强制只读。需要合并为一处责任和证明规则 | MERGE。用实际既有门禁，缺少机制时报告限制，不自建执行平台 |

主处置统计为 KEEP 6、REFINE 4、MERGE 2、REMOVE 0、NEW 2。动态行为另记 NOT_VERIFIED，不列入处置计数。基线静态已安装并有历史发现记录，真实行为证据在原报告中为 NOT_RUN。外部审批、次数和触发等 P2 建议并未写入 v0.1.0 安装版。本轮根据以上实测字节做设计，不根据摘要重建任何源文件。
