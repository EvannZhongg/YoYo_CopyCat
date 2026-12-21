# 分段标注与局部修改

已有标定时先读摘要，再读闭区间。帧号从 0 开始。在项目根目录用 `node yoyo.mjs scratch` 创建独立目录，替换示例中的 scratch/run-example，使用实际的基准路径和未占用的输出文件名。

```text
node yoyo.mjs inspect-calibration original.json
node yoyo.mjs inspect-calibration original.json --frames 10:25 --fields timeline,observations,tracks,guides,constraints
node yoyo.mjs timeline-schema
node yoyo.mjs patch-schema
```

摘要给出当前文件的 baseSha256、状态计数、支点序列段数、路线键和球或配重的零评分帧。窗口的 timeline 按支点顺序分段，boundaries 是相邻的外部帧。tracks 包括两侧插值键，ball 和 weight 每行首项为帧号。请求 guides 时，已用的具名折点和区间内有坐标但尚未引用的 unusedGuides 分开列出。constraints 内的收放按区间终点，步骤按起点。窗口省略三维求解网格。

## 一次写出一个完整区间

下例是给标定的补丁。摘要替换为目标 JSON 原始字节的摘要。起帧状态由 visits 给出。保持的接触只写一次。每次经过用唯一 id，即使同指回股、同轴再搭也要分别命名。

```json
{
  "version":"yoyo-patch/1",
  "baseSha256":"<基准文件摘要>",
  "operations":[{
    "op":"setTimeline","start":10,"end":25,
    "visits":[{"id":"tie","ref":"R10"},{"id":"end","ref":"Y0"}],
    "events":[
      {"frame":12,"action":"pickup","id":"index","between":["tie","end"],"ref":"L7"},
      {"frame":16,"action":"pickup","id":"mount","between":["tie","index"],"ref":"Y0"},
      {"frame":18,"action":"slide","id":"index","ref":{"type":"support","joint":"L7","along":0.5,"side":"front","evidence":"18 帧左食指前缘折返"}},
      {"frame":21,"action":"release","id":"mount"},
      {"frame":23,"action":"release","id":"index"}
    ],
    "shape":[
      {"start":23,"end":23,"between":["tie","end"],"via":[{"type":"releaseGuide","anchor":"L7"}]}
    ]
  }]
}
```

- 新片制作时用完整的 timeline 对象，去掉 op，从 0 到末帧，交给 [compile-calibration](CANDIDATES.md)。5A 的首个 ref 为 CW。
- 已有标定的 setTimeline 完整替换闭区间，结束后自动恢复原来的有效路线，包括没有显式键的情况。区间内未写 shape 的股没有额外折点。保留原本的遮挡、绕臂、交点等信息，若只想修一点请用下述局部操作。
- visits 按绳序列出端点和每次经过的手指、球轴、arm。ref 用标定简写、[完整 support](CALIBRATION.md#指面标注) 或对应实体名。id 存入标定 routes[].ids。arm 可用于定位导向点，不参与 straightSpans 的物理股编号。
- 若原标定未指定 id，窗口用 start、end 表示两端。中间经过点在首段为 v1、v2 等，后续段带原段起帧前缀。例如从第 70 帧起发生搭线，在第 75 帧查询时会看到 f70_v1。请直接引用窗口返回的 id，支点顺序改变后分段修改。
- events 可省略。时间必须晚于初始帧且非递减。pickup 在两个相邻 id 之间新增一次经过，搭轴也用 pickup。release 当帧起移除。slide 只允许同一手指，参数保持到下次修改，滑移请补可辨关键帧。每帧至多一次搭脱，一个 id 每帧只能操作一次。脱离后再搭需新 id。
- shape 可省略。between 两项为相邻的经过 id，方向沿材料顺序。via 中只能有已定义的导向点名和 releaseGuide。同一股的区间不可重叠。折点坐标用 guides 轨迹，普通投影交叉不应共用名字。
- 形状变化频繁时，先读出区间 timeline，将其某段直接加 op 用作补丁。跨越特殊约束时核对 constraints。修改支点后同步复核 lineHints 的股归属与 straightSpans。

## 局部操作

以下是分别可用的 operations 数组元素。单帧改动将 start、end 设为同一帧。

```json
[
  {"op":"setObservations","rows":[{"frame":12,"status":"partial","lines":[[[135,280],[162,341]]]}]},
  {"op":"setTracks","ball":[[12,162,341,0.84]],"grips":[[12,121,210,135,280]],"guides":{"peak":[[12,146,265]]}},
  {"op":"setSupport","start":12,"end":14,"id":"index","support":{"type":"support","joint":"L7","along":0.25,"side":"auto","evidence":"12–14 帧转折随指移动，前后被挡"}},
  {"op":"setShape","start":12,"end":12,"between":["index","end"],"via":["peak"]}
]
```

- setObservations 可用于空观测表或标定，按 frame 替换整行，保留未改帧。可同时指定 [lineHints](EVIDENCE.md)。未处理的 pending 禁止正式求解。
- setTracks 只改指定轨迹行，ball、weight 用 [帧,x,y,评分]，grips、depth、guides 按[标定格式](CALIBRATION.md)提供完整关键帧行，帧号严格递增。关键帧新增或替换会改变两侧插值，需要时在区间外补边界键。
- setSupport 只修改指定的一次支撑，setShape 只改指定的一股，via 为空列表表示移除该股导向点。其余变化自动保留。若 id 来自另一批改动，重新查询后再用。
- 预览列出原始键变化，包含为了恢复原状态而补的键。修改会在全部操作结束后校验。跨帧平滑、深度和避让会影响其他帧。定稿前要整段重解并复核。

```text
node yoyo.mjs apply-patch original.json scratch/run-example/patch.json --preview
node yoyo.mjs apply-patch original.json scratch/run-example/patch.json -o scratch/run-example/revised.json
node yoyo.mjs validate-calibration scratch/run-example/revised.json --video practice.mp4
```

用同一份标定运行 analyze 和 [review](DIAGNOSTICS.md)。用以下命令在原标注旁查看同一窗口的误差、余量、直股结果和支点异常。报告须来自该标定的同一份原始字节，motionSha256 指明验收的回放。

```text
node yoyo.mjs inspect-calibration scratch/run-example/revised.json --frames 10:25 --review scratch/run-example/review.json
```
