# 5A 配重与单绳标定

从[采样与逐帧观测](CALIBRATION.md)生成空表。先独立追踪球杯与配重，按连续运动核对身份。握持、遮挡、出画时保留估计位置，评分写 0。重复曝光保留原有帧号。不要把第二个球杯算作配重。

| 字段 | 5A 约束 |
| --- | --- |
| division | 固定为 `5A` |
| ball、weight | 各自逐帧提供 `[x,y,评分]`，两表等长，评分范围 0–1。输出分别为 `confidence[0]`、`weightConfidence` |
| depth | 每个关键帧均给出 frame、shoulderYawDeg、rightZ、leftZ、ballZ 和 weightZ。转身角度连续展开，深度以肩中点为原点，单位米。球和配重各自保留标注的运动极值，绳长不可达时球深度可在估计值附近修正 |
| grips | 按 `[帧,Rx,Ry,Lx,Ly]` 跟踪两侧食指 7。手离绳后仍跟踪，交叉或转身时沿肘腕确认身份。实际接触以 routes 为准 |
| routes | 从 CW 到 Y0，配重仅出现一次。每次搭轴按材料顺序保留中间 Y0。相邻帧最多增减一处接触 |
| phases | 与 1A 相同。松开配重时若球轴没有放绳，继续 normal。仅在明确发球或收球时改卷绕量 |

其余共用字段有 sha256、name、fps、pixelsPerMeter、cordLength、axle、observations、steps，以及可选的 guides、curves、paired、elbows 和 handYaw。1A 的绕臂转搭、实测绳路及绕指回股专用参数不用于 5A。

例如配重端脱手，另一手保留双股支撑，随后接回，可依次记录以下路线。仅在双手确实均已脱离、且没有中间搭轴时使用 `["CW","Y0"]`。

```json
[
  {"startFrame":0,"nodes":["CW","R7","Y0","L7","Y0"]},
  {"startFrame":8,"nodes":["CW","Y0","L7","Y0"]},
  {"startFrame":14,"nodes":["CW","R7","Y0","L7","Y0"]}
]
```

在项目根目录运行下列命令，使用技能准备步骤中的变量。

```powershell
& $py -X utf8 yoyo.py validate-calibration "$out\calibration.json" --video $video
if ($LASTEXITCODE) { throw "标定无效" }
& $py -X utf8 yoyo.py analyze $video -d 5A --calibration "$out\calibration.json" -o $motion
if ($LASTEXITCODE) { throw "求解失败" }
& $py -X utf8 review.py $video $motion --calibration "$out\calibration.json" --substeps 16 --report "$out\review.json"
```

按[诊断说明](DIAGNOSTICS.md)分别核对球和配重、手指交接、绳路及球槽。配重扫掠检查覆盖头部和球体，手掌夹持仍需回看原片。单目推断的轴向、遮挡层次和配重自旋均不能从几何通过推定为真实。
