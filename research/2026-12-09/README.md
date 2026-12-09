# ROAC 研究快照 · 2026-12-09

[综合研究报告](research-closure-2/ROAC-Comprehensive-Research-Report.md) 汇总 ASVB Pilot、Oracle 和测量修订、TIB 离线验证及两轮真实 Canary，并说明哪些观察支持 ACRS 的工程设计。

| 主题 | 研究记录 |
|---|---|
| 结论与量化 | [36 项结论的证据矩阵](research-closure-2/ROAC-Claim-Evidence-Matrix.csv) · [量化结果](research-closure-2/ROAC-Quantitative-Results.json) · [报告验收](research-closure-2/ROAC-Closure-2-Acceptance.md) |
| 研究状态 | [25 个研究阶段](research-closure/00-index/Phase-Index.json) · [Closure 1 状态](research-closure/00-index/Research-Status.md) · [未决问题](research-closure/03-research-ledger/Open-Questions.md) |
| 测量与 TIB | [ASVB v0.2.1 测量收尾](reports/ASVB-v0.2.1-Closure-Report.md) · [TIB 协议](protocol/Phase-1.3-A-TIB-Protocol.md) · [A2 离线校准](reports/Phase-1.3-A2-Calibration-Report.md) |
| ACRS v0.2 设计 | [研究依据](research-closure-2/ROAC-ACRS-v0.2-Design-Basis.md) · [基线审计](acrs-v0.2-design/01-Baseline-Audit.md) · [四模块设计](acrs-v0.2-design/02-ACRS-v0.2-Design.md) · [设计验收](acrs-v0.2-design/03-Design-Acceptance.md) |

两轮 TIB Canary 都在 B1 停止，状态为 `STOPPED / NOT_VERIFIED`。正式 B/D 对照未执行，TIB 在线研究保持暂停。报告分别记录真实观测、合成校准、模拟执行、事后复评和反事实诊断。

## ACRS Phase 2 候选

| 归档 | 来源 | 入口与逻辑大小 |
|---|---|---|
| [外部审查候选](acrs-candidates/reviewed-external/ACRS-v0.2-Candidate-Review.zip) · [SHA-256](acrs-candidates/reviewed-external/ACRS-v0.2-Candidate-Review.zip.sha256) | [外部实施会话记录](acrs-candidates/reviewed-external/ShareChat.md) | 46 行，20,414 B |
| [宿主工作区候选](acrs-candidates/host-candidate/ACRS-v0.2-Candidate-Review.zip) · [SHA-256](acrs-candidates/host-candidate/ACRS-v0.2-Candidate-Review.zip.sha256) | 基线安装副本现场核验后的独立实现 | 44 行，20,448 B |

两个 ZIP 以原始字节保存，供独立审查。v0.2 未安装，实际发现、触发和遵从尚未验证，开发收益仍为 `UNVALIDATED`。

## 来源与完整性

[来源锚点](source-anchors.json)记录冻结来源与公开文件摘要。公开副本用逻辑路径代替宿主绝对路径和私有运行标识。仅内部可读的材料在正文中保留定位说明。阶段索引提供 25 项简表，结构化研究结果保留数值、来源类别和限度。完整原始日志、私有控制数据和本地备份在原保管位置保存。

从仓库根目录核对本快照及早期公开记录。

```sh
sha256sum --check --quiet research/2026-12-09/artifact-manifest-public.sha256
sha256sum --check --quiet research/artifact-manifest-public.sha256
```
