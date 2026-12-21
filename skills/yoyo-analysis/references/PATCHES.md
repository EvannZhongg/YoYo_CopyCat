# 增量修订

`yoyo.py patch-schema` 输出补丁结构。针对动作运行 summarize，针对标定运行 validate-calibration。复制结果中的 baseSha256，文件一旦变化即重新读取。下列占位符需换为 64 位小写摘要。

```json
{
  "version":"yoyo-patch/1",
  "baseSha256":"<目标 JSON 的 SHA-256>",
  "operations":[{"op":"updateStep","index":2,"title":"左食指托绳","note":"左食指从下方挑起靠近身体的一股绳。"}]
}
```

updateStep 支持动作或标定，index 从 0 开始。title 和 note 至少提供一项。动作修改后 source 置为 agent。

标定可用 `setRoute` 插入或替换完整路线，持续到下一条路线。按[指面标注](CALIBRATION.md#指面标注)修订一个支点时保留同路的其他支点、导向点和球轴。只改一帧时，在下一帧恢复原路线。按顺序执行全部操作后统一校验。下例是 `operations` 中的一项。

```json
{"op":"setRoute","startFrame":46,"nodes":["R10","Y0",{"type":"support","joint":"L7","along":0.25,"side":"front","evidence":"46 帧回股覆盖左食指近镜头一侧"},"Y0"]}
```

```powershell
& $py -X utf8 yoyo.py apply-patch $motion "$out\patch.json" -o "$out\edited.json"
& $py -X utf8 yoyo.py validate "$out\edited.json"
```

修改几何时用标定文件的摘要生成补丁。下面的 `$calibration` 指向原标定，`$video` 指向配套原片。

```powershell
& $py -X utf8 yoyo.py apply-patch $calibration "$out\route-patch.json" -o "$out\revised-calibration.json"
if ($LASTEXITCODE) { throw "标定修订失败" }
& $py -X utf8 yoyo.py validate-calibration "$out\revised-calibration.json" --video $video
if ($LASTEXITCODE) { throw "标定与原片不匹配" }
```

随后按[标定文档](CALIBRATION.md)传入原片和修订标定重新运行 analyze，再用同一份标定运行 review.py。只改步骤文案不能修正碰撞、接触或球位。

若明确发现球轴舍入误差，运行 `yoyo.py normalize-axes 输入 -o 新文件`。仅处理未通过单位向量检查且长度偏差不超过 0.001 的球轴，较大偏差、翻转或零向量需回看原始依据。
