# ROAC · ASVB research record

本仓库记录 ASVB Phase 1.2 的研究设计、首轮生成物和离线复评。研究使用原生 Codex CLI，对比实现可见性对 Agent 测试的影响，以及不同开发流程在独立验收中的表现。两个任务分别为金额计算和 CSV 清洗，每任务每组生成一次。

| 阶段 | 观测 | 研究记录 |
| --- | --- | --- |
| 1.2 Pilot | 冻结套件级 DDR 为 I-A 5/12、I-B 11/12。三个开发组均通过同一独立验收，各为 20/20 | [逐管线数据](research/pilot-metrics.json) · [首轮生成物](research/first-run/) |
| 1.2-P1 | 用相同产物事后诊断参考偏差和 BOM 异常。联合口径两组均为 12/12，三开发组扩展验收各为 21/21 | [敏感性分析数据](research/p1-results.json) |
| 1.2-P2 | 复核 24 个机会。补充用例归因各为 12/12，13 项合成校准符合预期。另确认字符串子类边界及评分器的 test_case 同名缺陷 | [逐用例证据](research/p2-evidence.json) · [校准源码](post-hoc/p2/calibration.py) |

原始 Pilot、P1 事后复评、P2 审计各自保留。P1/P2 新增被测模型调用为 0。三组独立验收在 Pilot 全部满分，当前样本缺乏质量区分度。Verification Gap 为同一管线开发测试通过率减独立验收通过率，双方有有效观测才比较。独立评分执行约占 Pilot 逐管线时间的 0.55%，验证资产建立与维护成本在这一分母之外。当前样本只能描述本次观测。ACRS 仍为 EXPERIMENTAL，Phase 1.3 尚未在线执行。

## 查阅和核验

- [协议](protocol/Experiment-Protocol.md)、[冻结指标定义](protocol/Metrics-Definition.md)、[规格](tasks/)、[提示词](prompts/)、[参考实现和受控变体](control/)记录实验设置。
- [首轮产物索引](research/first-run-inventory.json)保留每份产物在原记录中的相对路径与 SHA-256。数据保留原指标值，公开版 Pilot 只导出研究字段。原始日志、会话标识、认证文件和私有审批留在内部。P1/P2 的历史回放入口需要这些内部原始资产；公开版提供源代码、首轮产物和已筛查的结构化结果。
- 公开快照源自本地 ROAC 的 1.2 Pilot 提交 8a3c05e、P1 提交 6ede60c 和 P2 提交 f0894a9。Codex CLI 生成被测产物，Codex 辅助准备控制资产及离线记录，人工批准 Pilot 并给出 P2 整改范围。后端实际模型身份及部分逐项署名未独立核实。

Linux x86-64、Python 3 和可用的 Bubblewrap 用户命名空间可运行以下离线检查。

```sh
sha256sum --check --quiet research/artifact-manifest-public.sha256
sha256sum --check --quiet manifests/candidate-assets-pilot.sha256
python3 -B scripts/runner.py --plan
python3 -B -m unittest discover -s harness-tests -v
python3 -B -m unittest discover -s r2/tests -v
```
