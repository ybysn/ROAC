# ASVB Phase 1.2 指标定义

## 缺陷检出

DDR 为有效检出数除以六个注入缺陷。先要求生成的测试在正确参考上实际通过，且有非空用例。变体只有在用例 ID 与参考执行一致、发生断言失败且没有导入、运行或环境错误时记为检出。以尝试运行的管线计算总体 DDR，无有效信用的管线计零检出；同时报告参考通过子集的 DDR，以及指定可见槽位与其余五个槽位的 DDR。I-B 的指定槽位只是与 I-A 配对的同一个缺陷。

FRR 分子为因业务断言失败拒绝正确参考的套件数，分母为正确参考上能够执行且给出通过或断言失败结果的套件数。导入失败、空套件、跳过、超时和环境失败单列为无有效评估。报告分母及失败样本。

## 开发与独立验证

Acceptance Pass Rate 为已评分的通过用例数除以执行的保留用例数。Complete Task Pass Rate 为完整通过保留验收的管线数除以该组已尝试管线数。Verification Gap 为同一管线的开发用例通过率减去保留用例通过率，仅在双方有观测值时统计。需求级 false pass 比例基于 `test_rNN_*` 开发测试声明的需求。只有该编号所有已观察开发用例通过并存在同编号保留用例时才计入分母，任何对应保留用例失败计入分子。名称是近似映射，需要结合用例内容审查。

按任务、组别、重复配对。超时率和无效运行率分别使用该组所有已尝试管线为分母，计划中因止损未启动的管线另计。原始记录保留 FAIL、BLOCKED、NOT_EXECUTED 或 NOT_VERIFIED 状态。

## CLI 用量与时长

Codex 0.174.0 的 JSONL 完成事件由线程用量累计快照生成。每次 CLI 调用预期恰好一个完成事件。恢复会话按同一 UUID 累计值的差额填阶段记录，整条管线取每个独立 UUID 的最后有效累计值再求和，C 统计两个 Agents。缺失、malformed、非单调和中断会降低统计完整性，零值回退事件按未知处理。没有结构化实际模型字段时使用 null。

未缓存输入 = input - cached。total = input + output。reasoning 已包含在 output 内。命中率 = cached / input，输入为零时留空。Agent Wall Time 为 CLI 各阶段实测单调钟累计，End-to-End Wall Time 含准备和评分。估计值和 SYNTHETIC 自检数据从真实指标排除。

[Codex v0.174.0 JSONL 转换源码](https://github.com/openai/codex/blob/rust-v0.174.0/codex-rs/exec/src/event_processor_with_jsonl_output.rs)
