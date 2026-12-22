# 从原片提取候选轨迹

在仓库根目录创建工作目录。将示例中的 `scratch/run-example` 换成命令打印的相对路径，`practice.mp4` 换成原片。将 `-d` 后的值换成实际组别（1A–5A）。提取候选需要本地模型。

```text
node yoyo.mjs scratch
node yoyo.mjs models --check
node yoyo.mjs observe practice.mp4 scratch/run-example/frames --candidates -d 1A
```

输出目录必须尚不存在。命令保留采样画面和逐帧 `pending` 的 `observations.json`，另写 `candidates.json`，不读取仓库中的既有标定。只取画面与空表时省去 `--candidates -d 1A`，无需推理模型。

## 先观察再核对

带候选的 observe 还会写出独立的 `cups.json`。确认球位后执行[双杯识别与球轴校准](AXLE.md)，在搭轴判断前完成。该文件只提供待核实的二维方向，按 `samples[].ball` 对应球号逐帧核对，不能直接当作球轴计划。

1. 按采样画面记录绳芯、遮挡和可见转折，保留原片方向。独立记录后再读取候选，避免把算法估计当作画面证据。
2. 检查 `sha256`、`fps`、`division` 和 `gripJoints`。单球系绳端来自起手估计，若与原片不一致，需要按正确关节重新定位两侧握点。交叉和转身时保留骨架身份。
3. 先看 `reviewQueue` 给出的独立曝光，再检查其余帧。高评分也可能跟错对象。确认后才能使用候选坐标。遮挡、插值或画面外估计的球和配重评分应为 0。手上配重及短暂重合尤其需要核对。
4. 双绳按[双球分析](DUAL.md)将复核修正后的 `tracks[k].samples` 写入 `paired.json` 的 `tracks[k].ball`，两手握点写入 `grips`。空表可用于查询候选，无需编译分层工程。分层工程逐帧完成观测与描线，在假设中用 `takeCandidates` 选取轨迹，其中 `ball` 取 `tracks[0].samples`。不得把空观测批量改成不可见。两种工程都要校验、重建和[验收](DIAGNOSTICS.md)。

录屏先找有效画面的边界，黑边内侧可能已经截断球路。球出画后仍能看见两手间的绳股，候选有时会沿绳追到手指或袖口，即使高分也需用球色、杯缘及前后曝光核实。红球尤其要排除肤色、衣服印花和录屏标志。对出画帧保留可见绳芯，球位按出入画的速度和出线方向估计，评分填 0。误追期间的双杯候选也应重新核对。

## 字段与队列

坐标以采样画面左上角为原点，单位像素。所有轨迹保留每个零基采样帧，即便画面重复。

| 字段 | 含义 |
|---|---|
| source | 固定为 estimate，所有位置均为待核实候选 |
| tracks | 按球号连续排列。每项 `ball` 为从 0 开始的整数，`samples` 为逐帧 [x,y,评分]。单球仅 Y0，双球按 R10 → Y0、L10 → Y1 固定身份。0 分表示估计位置 |
| weight | 仅配重组有此逐帧轨迹，格式同 `samples` |
| gripJoints、grips | 关节名按 R、L 排列。位置为 [帧,Rx,Ry,Lx,Ly]。系绳指取 10，其他手取 7，配重组两侧都取 7 |
| gripConfidence | 每帧 [右侧评分,左侧评分]，位置经滤波，评分为 0 的点缺少可靠的直接检测 |
| exposureFrames | 逐帧指向本次独立曝光在采样序列中的首帧。重复曝光共用候选位置，保留各自帧号，需回看原片确认 |
| reviewQueue | 按触发原因数量降序列出 frame 和 reasons，同分按帧号升序。Y0Low、Y1Low 与 weightLow 表示评分小于 0.6，RGripLow 与 LGripLow 表示小于 0.5。Y0Jump、Y1Jump 与 weightJump 表示相邻采样位移超过当前肩宽估计的一半。这些提示只用于排序 |

## 同一份观测两种解释

以下分层工程示例假定整片只有三帧，不能把示例内容直接套到实际视频。先对原片独立描线。检查空表时取得 `baseSha256`，这时它只用作补丁基准。仅在核对候选时加 `--candidates scratch/run-example/frames/candidates.json`。

```text
node yoyo.mjs inspect-calibration scratch/run-example/frames/observations.json --frames 0:2
```

把下面内容写入 `scratch/run-example/observations-patch.json`。把占位符替换为上一步返回的摘要。setObservations 按帧号替换整行，修订已有行时保留仍有效的球心、配重、遮挡圆和备注。线名描述位置即可，暂不指定股归属。

```json
{
  "version":"yoyo-patch/1",
  "baseSha256":"<frames/observations.json 的 baseSha256>",
  "operations":[{
    "op":"setObservations",
    "rows":[
      {"frame":0,"status":"partial","lines":{"edge":[[125,280],[150,327]]}},
      {"frame":1,"status":"partial","lines":{"upper":[[135,280],[162,341]]},"note":"指尖左侧有短线，右侧被遮挡"},
      {"frame":2,"status":"uncertain","lines":{},"note":"拖影重叠，无法分离绳芯"}
    ]
  }]
}
```

```text
node yoyo.mjs apply-patch scratch/run-example/frames/observations.json scratch/run-example/observations-patch.json --preview
node yoyo.mjs apply-patch scratch/run-example/frames/observations.json scratch/run-example/observations-patch.json -o scratch/run-example/reviewed.json
node yoyo.mjs inspect-calibration scratch/run-example/reviewed.json
```

长片可分批补标。每轮以最新文件和对应摘要为基准，输出到新路径。全片摘要中 `pending` 为空数组后，将**最终观测表的 baseSha256** 写入 `hypotheses.json` 的 `observationsSha256`。原片 sha256 和起始空表的摘要都不能用于这个字段。后续编译必须使用取摘要的同一份文件，重新格式化也会改变摘要。

顶层写共同估计和[事件时间线](TIMELINE.md)。free 沿用直连。pickup 只替换第 1 帧，第 2 帧自动恢复。若需要另一种解释，增加同级 case，所有分支都从共同输入开始。

```json
{
  "observationsSha256":"<已复核观测表的 baseSha256>",
  "division":"1A",
  "name":"托绳",
  "axle":{"axis":[0,0,1],"turns":[],"evidence":"0–2 帧端面持续朝向镜头"},
  "takeCandidates":["ball","grips"],
  "ball":[[1,340,420,0]],
  "grips":[[2,230,340,450,310]],
  "depth":[{"frame":0,"shoulderYawDeg":0,"rightZ":0.3,"leftZ":0.4,"ballZ":0.4}],
  "timeline":{"start":0,"end":2,"visits":[{"id":"tie","ref":"R10"},{"id":"end","ref":"Y0"}]},
  "steps":[{"startFrame":0,"title":"送球","note":"观察左食指与绳的距离。"}],
  "selected":"free",
  "cases":{
    "free":{"evidence":"第 1 帧右侧被挡，可能只有投影交叉"},
    "pickup":{
      "evidence":"第 1 帧线端在食指附近，尝试短暂托绳",
      "edits":[{"op":"setTimeline","start":1,"end":1,"visits":[
        {"id":"tie","ref":"R10"},{"id":"index","ref":"L7"},{"id":"end","ref":"Y0"}]}],
      "assignments":[{"frame":1,"line":"upper","between":["index","end"],"evidence":"沿食指向球心方向延伸"}]
    }
  }
}
```

在 constraints.json 里指定相同的物理条件和验收策略。这里将 upper 留出，仅检查回投。该例的解释参考了这条线，误差只能用于复核。做独立验证须事先划定留出集，并依据其他证据形成假设。

```json
{
  "pixelsPerMeter":400,"cordLength":1.1,"lengthMode":"adaptive","limitPx":6,
  "lines":[{"frame":1,"line":"upper","use":"review"}]
}
```

- case 的 evidence 必填。edits 依次应用，assignments 在最终路线上解析。可独立给出 depthOrder、phases、axle、steps，后三者替换对应的共同设置。只写一个 case 时默认选它。多个 case 用 selected 指定默认项，命令行 --hypothesis 优先。
- 上述示例使用候选。takeCandidates 只写核对过的轨迹。候选的握点关节必须与该假设首条路线相符。ball、weight 修订行统一用 [帧,x,y,评分]，grips 用 [帧,Rx,Ry,Lx,Ly]。重复曝光要逐帧确认。球、配重的实测位置不能被假设覆盖。
- 未取候选的球或配重，逐帧用观测值或假设位置补齐，遮挡估计评分为 0。握点可只给关键帧。全手工时省略 takeCandidates 和 --candidates。离绳组另见 [4A](OFFSTRING.md)，配重组另见 [5A](FREEHAND.md)。
- 如果三份输入及被选用的 candidates.json 已同目录且文件名标准，可直接用该目录。否则按下列命令组装。compile-calibration 校验指定假设并保留全部分支，输出目录须尚不存在。不会修改 selected。

```text
node yoyo.mjs compile-calibration scratch/run-example/reviewed.json scratch/run-example/hypotheses.json scratch/run-example/constraints.json --candidates scratch/run-example/frames/candidates.json -o scratch/run-example/project
node yoyo.mjs validate-calibration scratch/run-example/project --video practice.mp4 --hypothesis free
node yoyo.mjs validate-calibration scratch/run-example/project --video practice.mp4 --hypothesis pickup
node yoyo.mjs analyze practice.mp4 -d 1A --calibration scratch/run-example/project --hypothesis free -o scratch/run-example/free.json
node yoyo.mjs analyze practice.mp4 -d 1A --calibration scratch/run-example/project --hypothesis pickup -o scratch/run-example/pickup.json
```

接着按[报告对照说明](DIAGNOSTICS.md#比较两版原片验收报告)为两份动作分别运行 review，再对两份报告运行 compare-reviews。检查误差时先看 edgeWindow.target，wholePath 只能说明整绳投影位置。不要自动把误差较小的解释当成唯一真值。
