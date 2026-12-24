# 编辑与补丁

先按[标准流程](../SKILL.md#标准流程)准备独立输出目录。所有组别共用下表。

| 目标 | 读取 `baseSha256` | 操作与输出 |
| --- | --- | --- |
| 独立观测表 | `inspect-calibration` 读取文件 | 仅 [setObservations](#修改观测表)，另存观测表。所有组别均读取该表 |
| 分层工程 | `inspect-calibration` 读取目录和目标假设 | [路线与轨迹操作](#修改分层工程)或 `updateStep`。追加到该 case 的 `edits`，另存目录，保留观测与约束字节 |
| 任意组别的动作文件 | `summarize` 读取动作 | 仅 [updateStep](#修改动作步骤)，另存动作并将 `source` 置为 `agent` |

## 修改观测表

下面与[双假设示例](CANDIDATES.md#同一份观测两种解释)共用三帧输入。按[原片与候选](../SKILL.md#原片与候选)查询 `frames/observations.json`，把窗口改为 `--frames 0:2`。不查候选时去掉 `--candidates` 和路径。取该表的摘要。

把下面内容写入 `scratch/run-example/observations-patch.json`。把占位符替换为上一步返回的摘要。setObservations 按帧号替换整行，修订已有行时保留仍有效的球心、配重、遮挡圆和备注。线名描述位置即可，暂不指定股归属。

```json
{
  "version":"yoyo-patch/2",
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

按[预览和另存](#预览和另存)把观测表保存成 `scratch/run-example/reviewed.json`。重新读取全表摘要。

```text
node yoyo.mjs inspect-calibration scratch/run-example/reviewed.json
```

长片可分批补标。每轮以最新文件和对应摘要为基准，输出到新路径。全片摘要中 `pending` 为空数组后，将**最终观测表的 baseSha256** 写入 `hypotheses.json` 的 `observationsSha256`。原片 sha256 和起始空表的摘要都不能用于这个字段。后续编译必须使用取摘要的同一份文件，重新格式化也会改变摘要。

修改后复查全部 case 的线名、股归属与约束。分层工程补描须另存并重新组装。

## 修改分层工程

先读摘要，再读零基闭区间。选择非默认分支时，读取、预览、另存、校验、求解和复核都带相同的 `--hypothesis 名称`。

```text
node yoyo.mjs inspect-calibration scratch/run-example/project
node yoyo.mjs inspect-calibration scratch/run-example/project --frames 10:25 --fields timeline,observations,tracks,guides,constraints
node yoyo.mjs timeline-schema
```

摘要给出包含假设名和所有输入摘要的 baseSha256、状态计数、支点序列段数、路线键和球或配重的零评分帧。每项 tracks[k] 的 timeline 按支点顺序分段，boundaries 是相邻的外部帧。共享插值键和 legLifts 在顶层，tracks[k].ball 和 weight 每行首项为帧号。observations 返回原片行，lineRules 列出按最终路线解析的[逐线规则](LINE_EVIDENCE.md#股归属与权重)。请求 guides 时，窗口分别列出已用像素折点 guides、已用身体绕行 bodyWraps 和区间内有坐标但未引用的 unusedGuides。顶层 constraints 汇总共享设置，tracks[k].constraints 汇总本绳设置，其中收放按区间终点，步骤按起点。写回时查[分层字段表](CALIBRATION.md)。窗口省略三维求解网格。

### 一次写出一个完整区间

所有路线操作及 setTracks 均须指定零基 cord。局部 id 只在本绳内解析。setTracks 的 grips、depth、weight 为共享数据。下例是给标定目录的补丁。摘要替换为 inspect-calibration 的 baseSha256。明确指定分支时，读取和应用都带相同的 --hypothesis 名称。起帧状态由 visits 给出。保持的接触只写一次。每次经过用唯一 id，即使同指回股、同轴再搭也要分别命名。

```json
{
  "version":"yoyo-patch/2",
  "baseSha256":"<目标的 baseSha256>",
  "operations":[{
    "op":"setTimeline","cord":0,"start":10,"end":25,
    "visits":[{"id":"tie","ref":"R10"},{"id":"end","ref":"Y0"}],
    "events":[
      {"frame":12,"action":"pickup","id":"index","between":["tie","end"],"ref":"L7"},
      {"frame":16,"action":"pickup","id":"mount","between":["tie","index"],"ref":"Y0"},
      {"frame":18,"action":"slide","id":"index","ref":{"type":"support","layer":0,"joint":"L7","along":0.5,"side":"front","evidence":"18 帧左食指前缘折返"}},
      {"frame":21,"action":"release","id":"mount"},
      {"frame":23,"action":"release","id":"index"}
    ],
    "shape":[
      {"start":23,"end":23,"between":["tie","end"],"via":[{"type":"releaseGuide","anchor":"L7"}]}
    ]
  }]
}
```

- 固定端点的新片可用完整的 timeline 对象，去掉 op 和 cord，从 0 到末帧，放到 [hypotheses.json](CALIBRATION.md) 的 tracks[k]。配重的首个 ref 为 CW。自由端的球轴可在两端之间拾取或释放。绳尾要从手指换为 FREE 或从 FREE 换回手指时，改用 [routes 路线键](CALIBRATION.md#自由端)。
- 已有标定的 setTimeline 完整替换闭区间，结束后自动恢复原来的有效路线，包括没有显式键的情况。区间内未写 shape 的股没有额外折点。保留原本的遮挡、绕臂、交点等信息，若只想修一点请用下述局部操作。
- visits 按绳序列出端点和每次经过的手指、球轴、arm。ref 用标定简写、[完整 support](CALIBRATION.md#指面标注) 或对应实体名。编译器保留每次经过的 id。arm 可定位导向点，不作为物理股的端点。
- 若原标定未指定 id，窗口的绳头用 `start`，轴端或 FREE 用 `end`，持尾指用 `tip`。中间经过点从 `v1` 起。接触顺序变化后，中间点和持尾指带原段起帧前缀。例如第 70 帧搭轴并持尾，第 75 帧查询同段时可见 `f70_v1`、`f70_tip`。请直接引用窗口返回的 id，支点顺序改变后分段修改。
- events 可省略。时间必须晚于初始帧且非递减。pickup 在两个相邻 id 之间新增一次经过，搭轴也用 pickup。release 当帧起移除。slide 只允许同一手指，参数保持到下次修改，滑移请补可辨关键帧。每帧至多一次搭脱，一个 id 每帧只能操作一次。脱离后再搭需新 id。
- shape 可省略。between 两项为相邻的经过 id，方向沿材料顺序。via 中只能有已定义的导向点名和 releaseGuide。同一股的区间不可重叠。折点坐标用 guides 轨迹，普通投影交叉不应共用名字。
- [身体绕行](CALIBRATION.md#身体绕行)与像素折点共用 via。例如在 hypotheses.json 中定义 nape 后，把 `{"start":20,"end":35,"between":["tie","end"],"via":["nape"]}` 放到 shape。这里 tie 和 end 是本段相邻的经过 id。若中途搭指，按新的相邻关系拆开区间，保留同一绕行名称。绕行本身不增加手指支点。`setShape` 可以更换引用，绕行定义和证据在 hypotheses.json 里修改。
- 形状变化频繁时，先读出区间 timeline，将其某段加 op 和 cord 用作补丁。跨越特殊约束时核对 constraints。修改支点后同步复核 assignments 的股归属与 straightSpans。

### 局部操作

以下是分别可用的 operations 数组元素。单帧改动将 start、end 设为同一帧。

```json
[
  {"op":"setTracks","cord":0,"ball":[[12,162,341,0.84]],"grips":[[12,121,210,135,280]],"guides":{"peak":[[12,146,265]]}},
  {"op":"setSupport","cord":0,"start":12,"end":14,"id":"index","support":{"type":"support","layer":0,"joint":"L7","along":0.25,"side":"auto","evidence":"12–14 帧转折随指移动，前后被挡"}},
  {"op":"setShape","cord":0,"start":12,"end":12,"between":["index","end"],"via":["peak"]}
]
```

- 原片补描见[独立的观测补丁](#修改观测表)，不能混在工程补丁中。
- setTracks 可修改假设中的估计轨迹，不能覆盖实测球心和配重。ball、weight 用 [帧,x,y,评分]，grips、depth、guides 按[标定格式](CALIBRATION.md)提供完整关键帧行，帧号严格递增。关键帧新增或替换会改变两侧插值，需要时在区间外补边界键。
- setSupport 只修改指定的一次支撑，setShape 只改指定的一股，via 为空列表表示移除该股导向点。其余变化自动保留。若 id 来自另一批改动，重新查询后再用。
- 预览列出当前假设编译后的键变化，包含为了恢复原状态而补的键。修改会在全部操作结束后校验。跨帧平滑、深度和避让会影响其他帧。定稿前要整段重解并复核。

已有路线键需要整键替换时才用 `setRoute`，保留对应的经过 id。修改持续到下一条路线键。改工程中的教学文字也可用下方 `updateStep`，索引以所选假设生效的步骤为准。修改共同字段或绕行定义时直接编辑新工程的对应层。

## 修改动作步骤

适用于所有组别。取[动作摘要](../SKILL.md#校验与抽查)的 `baseSha256`。新动作不会改变工程，下次求解也需要新文案时请改标定中的步骤。

将下例保存为 scratch/run-example/patch.json。填入上一步的摘要，并根据实际步骤选择从 0 开始的 index。title 和 note 至少提供一项。

```json
{
  "version":"yoyo-patch/2",
  "baseSha256":"<动作的 baseSha256>",
  "operations":[{"op":"updateStep","index":0,"title":"左食指托绳","note":"左食指从下方挑起靠近身体的一股绳。"}]
}
```

## 预览和另存

用 `node yoyo.mjs patch-schema` 查结构。单份 `yoyo-patch/2` 只针对一个目标。换文件、改输入或换假设后重新取摘要。下例针对分层目录，观测表与动作文件按表替换参数。先预览 `changedKeys`，核对无误后直接将同一补丁写入未占用的路径。

```text
node yoyo.mjs apply-patch scratch/run-example/project scratch/run-example/patch.json --preview
node yoyo.mjs apply-patch scratch/run-example/project scratch/run-example/patch.json -o scratch/run-example/revised-project
```

| 目标 | 输入、补丁、输出，均相对 `scratch/run-example/` | 复核 |
| --- | --- | --- |
| 观测表 | `frames/observations.json`、`observations-patch.json`、`reviewed.json` | 核对变更帧和完整观测表的摘要 |
| 分层目录 | `project`、`patch.json`、`revised-project` | 按[标准流程](../SKILL.md#标定与求解)改用新目录重解和验收 |
| 动作文件 | `motion.json`、`patch.json`、`edited.json` | 仅 `steps` 和可能的 `source` 变化。校验新文件并确认 `frames` 未变 |

重解后可在原标注旁查看同一窗口的误差、余量、直股和支点异常。报告须来自同一输入和假设，`motionSha256` 标识验收的回放。

```text
node yoyo.mjs inspect-calibration scratch/run-example/revised-project --frames 10:25 --review scratch/run-example/review.json
```

若明确发现球轴舍入误差，可用 `node yoyo.mjs normalize-axes scratch/run-example/motion.json -o scratch/run-example/normalized.json`。仅修正长度偏差不超过 0.001 的非单位向量。较大偏差、翻转或零向量需回看原片。
