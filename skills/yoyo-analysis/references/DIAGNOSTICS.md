# 诊断与验收

先用 `& $py -X utf8 yoyo.py validate $motion` 检查待复核文件。按任务选择检查，输出使用新文件名。

**仅凭动作 JSON 检查几何。** 第一个命令适用于全部组别，检查源帧、逐球位移、十指接触与绳臂间距。第二个命令用于 1A、5A 快速交接或穿插复核，同时检查帧间与指定秒数。按任务选一条，替换示例时刻。

```powershell
& $py -X utf8 "$skill\scripts\diagnose.py" $motion --report "$out\geometry.json"
& $py -X utf8 "$skill\scripts\diagnose.py" $motion --substeps 32 --at 0.05 --report "$out\playback.json"
```

**用原片验收 1A、5A 线位。** 原片、标定、回放共用采样时间轴。高帧率原片自动按分析步长抽帧。标定由原片摘要匹配，试算时在下方命令中明确传入同一份候选标定。插帧或修改时间轴后使用纯几何检查。

```powershell
& $py -X utf8 review.py $video $motion --calibration "$out\calibration.json" --substeps 32 --report "$out\review.json" -o "$out\projection.mp4"
```

使用默认标定时省去 `--calibration` 及路径。视频输出 `-o` 可省略，三栏依次为原片、观测和回投。两种工具在 1A、5A 下均支持 `--substeps 2…128` 和 `--at 秒数 [秒数…]`。使用 `--at` 时加 `--report`，时间不超过 `frames[-1].t`，即使 `duration` 更长也一样。`player[].between` 和 `fraction` 给出相邻帧号和插值比例。

### 定位直股扭曲

先看 `review.py` 的 `straight.review`，按帧和从绳头起的股序查找，均从 0 开始。即使一条线落在另一股附近，也要看同股的结果。

| 观察结果 | 复核方向 |
| --- | --- |
| `chordErrorPx` 小，`deviationPx`、`extraMm` 大 | 标线贴合支点连线，但求解出的该股弯曲并且额外占用长度。对照严格守恒和按画面两次求解 |
| `pathErrorPx` 小，`spanErrorPx` 大 | 整根最近点可能命中了另一股。检查接触顺序或同轴往返，不用整绳最近点单独判定直股 |
| `ambiguous`、`guideBend`、`loop`、`contact` 或没有匹配 | 复查连续曝光、是否有遗漏导向点、真实松圈和重合股。没有唯一对应时不自动认定拉紧 |
| 只有两帧之间弯曲 | 用 `--at` 查对应时间的 `player`，区分插值、手指避让与球槽表面绕行 |

`straight.matched` 按帧、按股去重。偏弦统计只包含符合条件的唯一匹配，不计手动注明但无唯一线位的股。该检查不影响 `coverage`。同一批标线参与了拟合，结果不能当作独立真值。

`ropes[].pathRangeMm` 记录重建弧长范围，`unresolvedMm` 给出未解释余量的中位数、最大值和对应帧。`sourceFrames[].unresolved`、`player[].length`、`player[].exposed`、`player[].unresolved` 用米。按画面时 `subframes.maxLengthErrorMm` 只统计超过放出上限的量，严格守恒时统计双向误差。球和配重最大步长旁的 `stepConfidence` 是两端置信度，低分跳变先核对输入轨迹。

### 按顺序定位问题

1. **先对时间和球心。** 在几何检查结果中看 `ballTracks` 的 `between`、`maxStepMm`、`zeroConfidenceFrames`，核对首尾、出入画、重复帧和高速段。5A 另看 `weightTrack`，其中 `head`、`ball` 给出相邻帧线性扫掠的配重到头部、球体包围球净距。负值需要复核，`reviewIntervals` 存起帧号。高评分也可能错跟。回投按球心对齐，线位吻合仍需单独核对球心。
2. **从肩到指尖。** 对齐肩中心，查看正面肘腕和手掌，侧面查前臂穿躯干、球穿手。用 `rig.shinMm`、左右手的 `knuckleSpacingMm`、`fingerLengthErrorMm`、`tipStepMm` 检查骨长、指根和相对手腕的跳变。优先修正尺度、手侧、肘腕和掌向，再调指节。出画脚步采用站姿估计。
3. **沿整绳追踪。** 对照 `fingerTimeline.digits` 和 `events`，逐次核实拾取、支撑、滑移、释放。查看 `sourceFrames` 中的 `fingers.contacts`。查两手不同出线口、三角短边、松圈弧顶、入槽股与球后股。交叉或近距本身不足以新增接触。跨过 180° 时检查绕轴是否突然换边。
4. **检查穿插。** `fingerReview` 为未挂指，`otherStrandReview` 为挂指靠近其他绳段。8 毫米是指骨与绳中心线的复核阈值。另查 `subframes` 同名项和 `transitionReview`。源帧与帧间分开计数。检查绳臂净距、`ballSurface.failedSeconds`、球壳与轴承净距。负值提示穿插，轴承允许相切。`substeps=N` 每段取 N−1 个内点，无法排除采样之间的碰撞。若 `subframes.minArmClearanceMm` 为负，在一个 `--at` 后列出多个时刻，加密抽检可疑区间，在 `player[].armClearanceMm` 定位具体手臂和时间。
5. **同时检查平滑和保真。** 用 `& $py -X utf8 quality.py $before $motion` 比较同片、同时间轴的两版。看每根 `ropes` 的 `turnsOver140`、`secondDifferenceMm` 和接触稳定时的 `stableSecondDifferenceMm`。二阶差分按三帧共同放出的弧长采样，也受真实加速影响。保留有证据的翻绳与接触，优先调整自由绳段。分别核对 `subframes.maxLengthErrorMm` 与 `ballSurface.maxAbsDrawnLengthDeltaMm`、`worstDeltaAt`，后者包含绘制时绕开球壳产生的额外路径。
6. **有标线才验收线位。** 确认 `axle.mismatchedFrames` 为空。记录双向覆盖 `checked/frames`，看 `failed`、每条标线到回投的偏差 `edges`、遮挡外多余线段的偏差 `extra` 和 `player[].passed`。`null` 表示未判定。`reviewQueue` 的弱对比只用于排序。命令成功退出仍可能有超限和穿插。投影误差只度量对标注的拟合。


两条命令共用 `sourceFrames`、`ropes` 和几何指标。原片报告的 `coverage.verificationStatus` 只描述双向线位复核。全片通过为 `passed`，部分覆盖且没有超限为 `partial`，完全未判定为 `unchecked`，存在任何超限为 `failed`。引用结论时给出 `fullyChecked/totalFrames`，另列 `partial`、`uncertain`、`not_visible` 的数量。几何检查不生成原片验收结论。
