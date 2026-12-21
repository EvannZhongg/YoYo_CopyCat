# 增量修订

先选择补丁目标。每份补丁的 `baseSha256` 必须来自相同目标和同一假设。换文件、换假设或更新输入后重新取摘要。用 `node yoyo.mjs patch-schema` 查看结构，先用 `--preview` 检查影响，再用 `-o` 写入新路径。

| 目标 | 取摘要 | 操作与输出 |
| --- | --- | --- |
| 观测表 | inspect-calibration 读取观测表文件 | 仅 [setObservations](CANDIDATES.md#同一份观测两种解释)，另存观测表，再核对线名与 observationsSha256 |
| 标定工程 | inspect-calibration 读取目录及目标假设 | 用 [setTimeline、setSupport、setShape、setTracks](TIMELINE.md) 或 updateStep。操作追加到所选 case 的 edits，输出新目录，原始观测与约束字节保持不变 |
| 动作文件 | summarize 读取 motion.json | 仅 updateStep，输出新动作文件并将 source 置为 agent |

## 修改标定

整段搭脱变化用 setTimeline，只改一次接触用 setSupport，只改某股弯折用 setShape。区间结束后恢复原路线。局部编辑示例、预览和重解命令见[时间线与局部编辑](TIMELINE.md)。已有路线键需要整键替换时才用 setRoute，保留对应的经过 id。该修改持续到下一条路线键。

修改工程中的教学文字也可以使用下方的 updateStep，索引以所选假设生效的步骤为准。必须用工程摘要并另存工程，再执行 analyze 生成新动作。选择非默认假设时，检查、补丁、校验、分析和复核都要指定相同的 `--hypothesis 名称`。

## 只修改已有动作的步骤文字

```text
node yoyo.mjs summarize scratch/run-example/motion.json
```

将下例保存为 scratch/run-example/patch.json。填入上一步的摘要，并根据实际步骤选择从 0 开始的 index。title 和 note 至少提供一项。

```json
{
  "version":"yoyo-patch/1",
  "baseSha256":"<动作的 baseSha256>",
  "operations":[{"op":"updateStep","index":0,"title":"左食指托绳","note":"左食指从下方挑起靠近身体的一股绳。"}]
}
```

```text
node yoyo.mjs apply-patch scratch/run-example/motion.json scratch/run-example/patch.json --preview
node yoyo.mjs apply-patch scratch/run-example/motion.json scratch/run-example/patch.json -o scratch/run-example/edited.json
node yoyo.mjs validate scratch/run-example/edited.json
```

确认预览的 changedKeys 只涉及 steps 和可能变化的 source，动作的 frames 应保持不变。该操作不会修改工程或修正几何问题。

若明确发现球轴舍入误差，可用 `node yoyo.mjs normalize-axes scratch/run-example/motion.json -o scratch/run-example/normalized.json`。仅修正长度偏差不超过 0.001 的非单位向量。较大偏差、翻转或零向量需回看原片。
