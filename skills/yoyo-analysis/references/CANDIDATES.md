# 从原片提取候选轨迹

在仓库根目录创建工作目录。将示例中的 `scratch/run-example` 换成命令打印的相对路径，`practice.mp4` 换成原片。选择支持标定的组别，提取候选需要本地模型。

```text
node yoyo.mjs scratch
node yoyo.mjs models --check
node yoyo.mjs observe practice.mp4 scratch/run-example/frames --candidates -d 1A
```

输出目录必须尚不存在。命令保留采样画面和逐帧 `pending` 的 `observations.json`，另写 `candidates.json`，不读取仓库中的既有标定。只取画面与空表时省去 `--candidates -d 1A`，无需推理模型。

## 先观察再核对

1. 按采样画面记录绳芯、遮挡和接触变化，保留原片方向。独立记录后再读取候选，避免把算法估计当作画面证据。
2. 检查 `sha256`、`fps`、`division` 和 `gripJoints`。系绳端判断来自起手估计，若与原片不一致，需要按正确关节重新定位两侧握点。交叉和转身时保留骨架身份。
3. 先看 `reviewQueue` 给出的独立曝光，再检查其余帧。高评分也可能跟错对象。确认后才能使用候选坐标。遮挡、插值或画面外估计的球和配重评分应为 0。手上配重及短暂重合尤其需要核对。
4. 逐帧完成观测状态、真实绳路和其余[标定字段](CALIBRATION.md)。不得把空观测批量改成不可见。生成正式标定后再校验、重建和[验收](DIAGNOSTICS.md)。

## 字段与队列

坐标以采样画面左上角为原点，单位像素。所有轨迹保留每个零基采样帧，即便画面重复。

| 字段 | 含义 |
|---|---|
| source | 固定为 estimate，所有位置均为待核实候选 |
| ball、weight | 逐帧 [x,y,评分]，仅配重组有 weight。0 表示估计位置 |
| gripJoints、grips | 关节名按 R、L 排列。位置为 [帧,Rx,Ry,Lx,Ly]。系绳指取 10，其他手取 7，配重组两侧都取 7 |
| gripConfidence | 每帧 [右侧评分,左侧评分]，位置经滤波，评分为 0 的点缺少可靠的直接检测 |
| exposureFrames | 逐帧指向本次独立曝光在采样序列中的首帧。重复曝光共用候选位置，保留各自帧号，需回看原片确认 |
| reviewQueue | 按触发原因数量降序列出 frame 和 reasons，同分按帧号升序。ballLow 与 weightLow 表示评分小于 0.6，RGripLow 与 LGripLow 表示小于 0.5。ballJump 与 weightJump 表示相邻采样位移超过当前肩宽估计的一半。这些提示只用于排序 |

## 同一份观测，两种解释

先查观测与候选。以下三帧示例用于说明数据关系，实际标注覆盖整片。用 [setObservations](PATCHES.md) 逐段填入原片所见，新文件另存。观测表只含 sha256、fps、observations。pending 行的 lines 是空对象，不能用于正式求解。

```text
node yoyo.mjs inspect-calibration scratch/run-example/frames/observations.json --candidates scratch/run-example/frames/candidates.json --frames 0:2
node yoyo.mjs inspect-calibration scratch/run-example/reviewed.json
```

例如第 1 帧的观测行如下。像素原点在分析画面左上角。线名不需要暗示它属于哪一股。球和配重有直接观测时用 [x,y,评分]，评分大于 0 且不超过 1。

```json
{"frame":1,"status":"partial","lines":{"upper":[[135,280],[162,341]]},"note":"指尖左侧有短线，右侧被遮挡"}
```

将 reviewed.json 的 baseSha256 填到下方 hypotheses.json。它绑定观测文件原始字节，和原片摘要不同。顶层写共同估计和[事件时间线](TIMELINE.md)。free 沿用直连。pickup 只替换第 1 帧，第 2 帧自动恢复。若需要另一种解释，增加同级 case，所有分支都从共同输入开始。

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

在 constraints.json 里指定相同的物理条件和验收策略。这里将 upper 留出，仅检查回投。先确定留出集，再根据其他证据构造假设。看过留出线才形成的假设不能据此声称通过了独立验证。

```json
{
  "pixelsPerMeter":400,"cordLength":1.1,"lengthMode":"adaptive","limitPx":6,
  "lines":[{"frame":1,"line":"upper","use":"review"}]
}
```

- case 的 evidence 必填。edits 依次应用，assignments 在最终路线上解析。可独立给出 depthOrder、phases、axle、steps，后三者替换对应的共同设置。只写一个 case 时默认选它。多个 case 用 selected 指定默认项，命令行 --hypothesis 优先。
- takeCandidates 只写核对过的轨迹。候选的握点关节必须与该假设首条路线相符。ball、weight 修订行统一用 [帧,x,y,评分]，grips 用 [帧,Rx,Ry,Lx,Ly]。重复曝光要逐帧确认。球、配重的实测位置不能被假设覆盖。
- 未取候选的球或配重，逐帧用观测值或假设位置补齐，遮挡估计评分为 0。握点可只给关键帧。全手工时省略 takeCandidates 和 --candidates。配重组另见 [5A](FREEHAND.md)。
- 如果三份输入及被选用的 candidates.json 已同目录且文件名标准，可直接用该目录。否则按下列命令组装。compile-calibration 校验指定假设并保留全部分支，输出目录须尚不存在。不会修改 selected。

```text
node yoyo.mjs compile-calibration scratch/run-example/reviewed.json scratch/run-example/hypotheses.json scratch/run-example/constraints.json --candidates scratch/run-example/frames/candidates.json -o scratch/run-example/project
node yoyo.mjs validate-calibration scratch/run-example/project --video practice.mp4 --hypothesis free
node yoyo.mjs validate-calibration scratch/run-example/project --video practice.mp4 --hypothesis pickup
node yoyo.mjs analyze practice.mp4 -d 1A --calibration scratch/run-example/project --hypothesis free -o scratch/run-example/free.json
node yoyo.mjs analyze practice.mp4 -d 1A --calibration scratch/run-example/project --hypothesis pickup -o scratch/run-example/pickup.json
node yoyo.mjs review practice.mp4 scratch/run-example/free.json --calibration scratch/run-example/project --hypothesis free --report scratch/run-example/free-review.json
node yoyo.mjs review practice.mp4 scratch/run-example/pickup.json --calibration scratch/run-example/project --hypothesis pickup --report scratch/run-example/pickup-review.json
node yoyo.mjs compare-reviews scratch/run-example/free-review.json scratch/run-example/pickup-review.json --frames 0:2
```

按[诊断说明](DIAGNOSTICS.md)查看边界和全片。检查误差时先看 edgeWindow.target，wholePath 只能说明整绳投影位置。不要自动把误差较小的解释当成唯一真值。
