# 5A 配重与单绳标定

[候选提取](CANDIDATES.md)使用 `--candidates -d 5A`，球和配重分别核对。可用[时间线](TIMELINE.md)表达配重脱手与再握，CW 始终是端点，搭脱发生在中间经过的手指。配重过球有前后遮挡证据时，用 [depthOrder](DEPTH.md) 的 CW 参照。逐股标线见 [逐线证据](EVIDENCE.md)。

从[采样与逐帧观测](CALIBRATION.md)生成空表。先独立追踪球杯与配重，按连续运动核对身份。握持、遮挡、出画时保留估计位置，评分写 0。重复曝光保留原有帧号。不要把第二个球杯算作配重。

| 字段 | 5A 约束 |
| --- | --- |
| division | 固定为 `5A` |
| ball、weight | 逐帧实测值写在观测行，用 `[x,y,评分]`。候选修正或估计用假设中的 `[帧,x,y,评分]`，遮挡时评分为 0。输出分别为 `confidence[0]`、`weightConfidence` |
| depth | 每个关键帧均给出 frame、shoulderYawDeg、rightZ、leftZ、ballZ 和 weightZ。转身角度连续展开，深度以肩中点为原点，单位米。球和配重各自保留标注的运动极值，绳长不可达时球深度可在估计值附近修正 |
| grips | 按 `[帧,Rx,Ry,Lx,Ly]` 跟踪两侧食指 7。手离绳后仍跟踪，交叉或转身时沿肘腕确认身份。实际接触以 routes 为准 |
| routes | 从 CW 到 Y0，配重仅出现一次。每次搭轴按材料顺序保留中间 Y0。相邻帧最多增减一处接触。5A 没有固定系绳指，所有指节均按[指面标注](CALIBRATION.md#指面标注)处理 |
| phases | 与 1A 相同。松开配重时若球轴没有放绳，继续 normal。仅在明确发球或收球时改卷绕量 |

其余共用字段有 sha256、name、fps、pixelsPerMeter、cordLength、axle、observations、steps，以及可选的 lengthMode、straightSpans、guides、curves、paired、elbows 和 handYaw。直股从 CW 开始编号。对 Y0 到手指再回 Y0 的两股，只有明确归属时才分别指定直股。1A 的绕臂转搭、实测绳路及绕指回股专用参数不用于 5A。

例如配重端脱手，另一手保留双股支撑，随后接回，可依次记录以下路线。示例里 `"R7"` 是标定简写，表示关节 7 附近、绕行侧自动估计。仅在双手确实均已脱离、且没有中间搭轴时使用 `["CW","Y0"]`。

```json
[
  {"startFrame":0,"nodes":["CW","R7","Y0",{"type":"support","joint":"L7","along":0.3,"side":"up","evidence":"0–7 帧双股在左食指上缘折返"},"Y0"]},
  {"startFrame":8,"nodes":["CW","Y0",{"type":"support","joint":"L7","along":0.3,"side":"up","evidence":"8–13 帧左食指仍托住双股"},"Y0"]},
  {"startFrame":14,"nodes":["CW","R7","Y0",{"type":"support","joint":"L7","along":0.3,"side":"up","evidence":"14 帧右手接回时左食指未脱绳"},"Y0"]}
]
```

在项目根目录运行下列命令，替换技能准备步骤中的示例路径，显式选分支时三条命令加同一个 --hypothesis 名称。

```text
node yoyo.mjs validate-calibration "scratch/run-example/project" --video practice.mp4
node yoyo.mjs analyze practice.mp4 -d 5A --calibration "scratch/run-example/project" -o scratch/run-example/motion.json
node yoyo.mjs review practice.mp4 scratch/run-example/motion.json --calibration "scratch/run-example/project" --substeps 16 --report "scratch/run-example/review.json"
```

## 配重过球与换手

先从连续曝光区分配重拖影与绳芯。配重扫出的亮弧只用于定位配重，不能当作绳股描入 observations。握持配重时，CW 仍是绳头，出绳指节另列为支点。脱手后逐项核实保留的支点。指尖退出双股时，若仍有可辨回圈，用自由折点描述，避免直接相邻的两个 Y0 把回圈压成零长。

在配重和球体投影相交前后分别标出 weightZ 与 ballZ。5A 标定求解固定配重轨迹和球心投影，按相对运动检查两次曝光之间的整段扫掠，在球心标注深度 ±80 毫米内约束前后层次。若层次与绳长冲突，先复核两端身份、拖影中心和过球方向。

按[诊断说明](DIAGNOSTICS.md)分别核对球和配重、手指交接、绳路及球槽。检查 weightTrack.ball 和 weightTrack.head 的最小净距与 reviewIntervals。手掌夹持仍需回看原片。单目推断的轴向、遮挡层次和配重自旋均不能从几何通过推定为真实。
