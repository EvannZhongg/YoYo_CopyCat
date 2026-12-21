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

## 从观测表和计划编译标定

先按需读取局部候选与观测。将帧号改为片内区间。

```text
node yoyo.mjs inspect-calibration scratch/run-example/frames/observations.json --candidates scratch/run-example/frames/candidates.json --frames 43:48
```

用 [setObservations 补丁](PATCHES.md) 逐段填入原片观测。每轮保存为新文件，用最新摘要编辑下一段。观测表只含 sha256、fps、observations，允许尚未审阅的帧为 pending 且 lines 为空。正式编译要求全部采样帧都有已审阅状态。

另建 plan.json，填入[标定](CALIBRATION.md)中除 sha256、fps、observations 外的字段。可用覆盖第 0 帧至最后一帧的 timeline 对象代替 routes。确认整条候选轨迹后，才把相应字段名填入 takeCandidates。下列三帧示例仅说明格式，实际数字按原片填写。

```json
{
  "division":"1A",
  "name":"托绳",
  "pixelsPerMeter":400,
  "cordLength":1.1,
  "axle":{"axis":[0,0,1],"turns":[],"evidence":"0–2 帧端面持续朝向镜头"},
  "takeCandidates":["ball","grips"],
  "ball":[[1,340,420,0]],
  "grips":[[2,230,340,450,310]],
  "depth":[{"frame":0,"shoulderYawDeg":0,"rightZ":0.3,"leftZ":0.4,"ballZ":0.4}],
  "timeline":{
    "start":0,"end":2,
    "visits":[{"id":"tie","ref":"R10"},{"id":"end","ref":"Y0"}],
    "events":[{"action":"pickup","frame":1,"id":"left","ref":"L7","between":["tie","end"]}]
  },
  "steps":[{"startFrame":0,"title":"左手托绳","note":"观察左食指接绳时刻。"}]
}
```

- 已选轨迹直接采用候选表。需要修正时在计划同名字段提供按帧递增的覆盖行，ball 或 weight 用 [帧,x,y,评分]，grips 用 [帧,Rx,Ry,Lx,Ly]。无需修正时省略该字段。修改只影响指定帧，重复曝光需逐帧确认。保留候选原文件以便复查。
- 未选择的轨迹使用正式标定格式，ball 和 weight 仍须逐帧填写 [x,y,评分]，grips 可填关键帧。若候选 gripJoints 与首条路线要求不符，不选 grips，重新提供正确握点。只手工标注时省略 takeCandidates 和命令行的 `--candidates`。
- 5A 可选 weight，需提供配重深度。参考 [FREEHAND](FREEHAND.md)。计划不可覆盖原片摘要或观测表，候选的 source、评分提示及队列不写入正式标定，球和配重的评分随坐标保留。

把已审阅的观测表路径替换到以下命令中。编译会执行完整的标定校验。再用原片核对采样时间轴，然后按[标定制作与试算](CALIBRATION.md)继续。

```text
node yoyo.mjs compile-calibration scratch/run-example/reviewed.json scratch/run-example/plan.json --candidates scratch/run-example/frames/candidates.json -o scratch/run-example/calibration.json
node yoyo.mjs validate-calibration scratch/run-example/calibration.json --video practice.mp4
```
