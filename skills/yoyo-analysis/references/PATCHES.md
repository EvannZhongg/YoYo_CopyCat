# 增量修订

优先查看[分段标注与局部修改](TIMELINE.md)。setObservations 单独用于观测表，setTracks 按帧号覆盖轨迹。setTimeline、setSupport、setShape 分别用于整段动作、一次指面支撑和一股绳形。只需改一段时，闭区间操作会恢复下一帧原本生效的路线。使用 `--preview` 代替 `-o` 可先检查变化范围。

`node yoyo.mjs patch-schema` 输出补丁结构。针对动作运行 summarize，针对标定目录或观测表运行 inspect-calibration。复制结果中的 baseSha256，文件一旦变化即重新读取。下列占位符需换为对应命令返回的 64 位小写摘要。

```json
{
  "version":"yoyo-patch/1",
  "baseSha256":"<目标的 baseSha256>",
  "operations":[{"op":"updateStep","index":2,"title":"左食指托绳","note":"左食指从下方挑起靠近身体的一股绳。"}]
}
```

updateStep 支持动作或标定，index 从 0 开始。title 和 note 至少提供一项。动作修改后 source 置为 agent。

标定可用 `setRoute` 插入或替换完整路线，持续到下一条路线。按[指面标注](CALIBRATION.md#指面标注)修订一个支点时保留同路的其他支点、导向点和球轴。只改一帧时，在下一帧恢复原路线。按顺序执行全部操作后统一校验。下例是 `operations` 中的一项。

```json
{"op":"setRoute","startFrame":46,"nodes":["R10","Y0",{"type":"support","joint":"L7","along":0.25,"side":"front","evidence":"46 帧回股覆盖左食指近镜头一侧"},"Y0"]}
```

```text
node yoyo.mjs apply-patch scratch/run-example/motion.json "scratch/run-example/patch.json" -o "scratch/run-example/edited.json"
node yoyo.mjs validate "scratch/run-example/edited.json"
```

修改几何时用 inspect-calibration 返回的 baseSha256。该摘要绑定所有输入和假设名。补丁会追加到对应 case 的 edits，输出到新目录，观测和约束字节不变。选择非默认假设时在查看、修改、校验、分析和复核命令中加同一个 --hypothesis 名称。

```text
node yoyo.mjs apply-patch scratch/run-example/project "scratch/run-example/route-patch.json" -o "scratch/run-example/revised-project"
node yoyo.mjs validate-calibration "scratch/run-example/revised-project" --video practice.mp4
```

随后按[标定文档](CALIBRATION.md)传入原片和修订标定重新运行 analyze，再用同一份标定运行 review。只改步骤文案不能修正碰撞、接触或球位。

若明确发现球轴舍入误差，运行 `node yoyo.mjs normalize-axes 输入 -o 新文件`。仅处理未通过单位向量检查且长度偏差不超过 0.001 的球轴，较大偏差、翻转或零向量需回看原始依据。
