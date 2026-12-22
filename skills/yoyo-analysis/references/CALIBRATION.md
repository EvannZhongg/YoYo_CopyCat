# 1A、4A、5A 分层标定与试算

新片按[从提取到双假设试算](CANDIDATES.md)操作。已有工程先[读局部窗口](TIMELINE.md)。本页按文件列出写入位置，4A 另看[离绳与甩尾](OFFSTRING.md)，5A 另看[配重与脱手](FREEHAND.md)。字段放错层会被拒绝。inspect-calibration 的窗口合并了多层信息，不能原样写回源文件。

## observations.json

顶层只有原片 `sha256`、采样 `fps` 和逐帧数组 `observations`。以 observe 实际输出为准。帧号从 0 开始，区间包含两端，重复曝光也占一帧。坐标用分析画面像素，左上为原点，向右、向下为正。局部放大后把坐标还原。

每帧一项 `{"frame":0,"status":"partial","lines":{"upper":[[110,80],[130,150]]}}`。每条绳芯折线至少两点，遮挡处分开，拖影边缘不算两股。逐帧替换 `pending`，不从回投反推观测。

| status | 用法 |
| --- | --- |
| `visible` | 全部可见边均已描出。在约束层设置像素容差，观测行另填 `masks`（遮挡圆 `[x,y,r]` 的列表，可空）。双向检查漏边与遮挡外多余线段 |
| `partial` | 至少一条可辨折线，只检查这些线到回投的距离 |
| `uncertain` | 归属存疑或模糊，保留能辨认的线，允许空对象 |
| `not_visible` | 确认不可见，`lines` 为空对象 |

实测球心 `ball` 和配重中心 `weight` 写在对应观测行，格式为 `[x,y,评分]`，评分大于 0 且不超过 1。遮挡时省略该点，把估计位置写入推断层。可用 `note` 记录拖影和遮挡。未审阅的帧保留 `pending` 和空的 `lines: {}`，正式求解前须逐帧复核。

## hypotheses.json

| 字段 | 写法 |
| --- | --- |
| `observationsSha256` | 完成补描后，对实际要编译的观测表运行 inspect-calibration，复制其 `baseSha256` |
| `name`、`division` | 片名与组别。1A、4A 从 R10 或 L10 起绳，全片固定。5A 从 CW 起绳。1A、5A 以 Y0 结束，4A 以托绳指面或 FREE 结束 |
| `timeline` | 从 0 到末帧。用 `visits` 按绳序列出初始经过，用 `events` 表达 pickup、slide、release，用 `shape` 描述相邻经过间的临时弯折。每次经过单独命名。见[时间线规则](TIMELINE.md) |
| `bodyWraps` | 可选的[后颈、肘部和大腿绕行](#身体绕行)，在相邻经过之间按名称引用 |
| `legLifts` | 可选的[抬腿关键帧](#身体绕行)，按骨架侧 L、R 分开写 |
| `cases`、`selected` | 至少一个具名解释，每项必填 evidence。用 edits 表达相对共同时间线的差异，按需加 [assignments](EVIDENCE.md)、[depthOrder](DEPTH.md) 或替换 phases、axle、steps。多个解释用 selected 选默认项，或每次指定 --hypothesis |
| `takeCandidates`、`ball`、`weight` | 可选用核对过的[候选轨迹](CANDIDATES.md)。缺失位置或候选修订用 `[帧,x,y,评分]`，遮挡估计评分为 0。已有直接观测的帧不能再写同一目标 |
| `grips` | 关键帧 `[帧,Rx,Ry,Lx,Ly]`，按骨架 R、L 排列。1A、4A 系绳手取中指 10，另一手取食指 7，5A 两手取食指 7。实际接触用 support 表达 |
| `depth` | 关键帧如 `{"frame":0,"shoulderYawDeg":28,"rightZ":0.43,"leftZ":0.32,"ballZ":0.49}`。正角表示右肩更靠近镜头，Z 用米。5A 每项还需 weightZ |
| `axle` | [先核对双杯并校准初值](AXLE.md)。按稳定段和转向段填写 axis、evidence、turns。转向区间递增且不重叠，注明可见帧和估计的前后倾角 |
| `steps` | 如 `[{"startFrame":0,"title":"放球","note":"右中指系绳，左手张开。"}]`，从 0 开始 |

也可用 `routes` 路线键，每项从 startFrame 起生效到下一键之前。它与 timeline 必须二选一。固定端点可用 timeline，4A 松开或接回绳尾时改用 [routes](OFFSTRING.md)。所有关键帧按帧号递增。

## constraints.json

| 字段 | 写法 |
| --- | --- |
| `pixelsPerMeter` | 正数。用清晰球径和肩宽交叉估计像素/米 |
| `cordLength` | 一根绳的材料总长（米），大于 0 且至多 5。用多个拉紧帧核对，按材料顺序累加各段弧长，再加轴上卷绕量。折返重合的两段各计一次，仍只填一个总长 |
| `lengthMode` | 默认 adaptive，放出长度为上限，未解释余量单列。尺度和完整绳路可信时可用 fixed 强制等长。命令行优先 |
| `limitPx`、`limits` | visible 帧须有正的像素容差。limitPx 给默认值，limits 用 `[[帧,容差],…]` 按帧覆盖，如 `[[3,5],[4,7]]`，只指定 visible 帧 |
| `lines` | 按帧和线名设置[拟合权重或留出复核](EVIDENCE.md)。观测行的同名字段保存像素折线 |
| `straightSpans` | 只锁定有依据的直股，使用经过 id 的有序对，见[直股和配对](#直股和配对) |
| `paired` | 可选的逐帧配对区间，用于播放器回投复核 |
| `traced`（1A、4A） | 实测绳路区间，每行 `[起帧,止帧,允许位移像素]`。区间内不能混用自动曲线、绕臂和释放点 |
| `armSide`（1A、4A） | 绕臂避让，每行 `[起帧,止帧,三维避让向量,额外间距米数]` |

## 指面标注

先定位搭线前、受力转折、滑移和脱线后的独立曝光。识别绳从哪一面绕过时，查看指缘遮挡、两侧出线方向及手指运动是否带动绳股。只在投影中重合的一帧不足以确认搭绳。被遮挡的两段可见绳芯分开描，保留缺口。

| 字段 | 标注方法 |
| --- | --- |
| `type` | 固定为 `support`，用于路线中每一次手指承托，包括回到系绳指的另一股。5A 的手指也按此标注 |
| `joint` | 骨架侧 L 或 R 加关节号。拇、食、中、无名、小指从指根到指尖分别是 1–4、5–8、9–12、13–16、17–20。腕点 0 不能作支点 |
| `along` | 从该关节朝同指下一关节的比例，范围 0–1。L6 和 L7 之间的中点写 L6、0.5。恰在指尖 L8 写 L8、0。指尖 4、8、12、16、20 都只能取 0 |
| `side` | 绳经过的指面，按未开镜像时的世界坐标。朝镜头 `front` (+Z)，背向镜头 `back` (−Z)，画面左 `left` (−X)、右 `right` (+X)、上 `up` (+Y)、下 `down` (−Y)。方向与 L/R 及绳运动方向无关。只有接触可辨时填 `auto`，实际偏移由几何估计 |
| `evidence` | 非空。列帧号、能看到的转折和遮挡、估计的细节。仅深度不确定时保留支点并注明，是否接触都不确定时分别试算有支点和无支点两版 |

下面是 hypotheses.json 中的 timeline 值，示例全片 17 帧。第 12 帧拾取，第 13–14 帧沿同一指滑动，第 15 帧脱离并保留一帧自由弯折。第 16 帧自动恢复直连。

```json
{
  "start":0,"end":16,
  "visits":[{"id":"tie","ref":"R10"},{"id":"end","ref":"Y0"}],
  "events":[
    {"frame":12,"action":"pickup","id":"index","between":["tie","end"],
     "ref":{"type":"support","joint":"L6","along":0.75,"side":"front","evidence":"12 帧绳芯遮住左食指，转折随指上移"}},
    {"frame":13,"action":"slide","id":"index",
     "ref":{"type":"support","joint":"L7","along":0,"side":"front","evidence":"13 帧转折滑到末节起点"}},
    {"frame":14,"action":"slide","id":"index",
     "ref":{"type":"support","joint":"L7","along":0.5,"side":"auto","evidence":"14 帧指腹遮挡，前后不清"}},
    {"frame":15,"action":"release","id":"index"}
  ],
  "shape":[{"start":15,"end":15,"between":["tie","end"],"via":[{"type":"releaseGuide","anchor":"L7"}]}]
}
```

- `along` 和 `side` 保持到下一次 slide 或 release。滑动时按可辨位置补关键帧。同指跨关节仍是一处支撑。两股绕过同一指时按先后各写一次，分别给出位置和绕行面。中途经过球轴时保留中间的 Y0。
- `side` 选的是垂直于指骨的截面上的半侧。方向与指骨平行时无法定义绕行面。例如食指竖直、绳芯在指前时选 `front`。绳向指尖滑动用 `along` 表达。
- 标注新支点前，沿同一根材料追到上一帧，确认自由股在哪一侧接近、何时出现折角。`auto` 会参考上一帧同一股的来向并随指骨转动保持连续。若能确定入线侧，显式指定并写明依据。用 [supportTurns 和 supportOffsets](DIAGNOSTICS.md#手指与绳股) 检查搭脱前后的指面方向。
- 标定中简写 `"L7"` 表示 L7、`along=0`、`side=auto`。精细标注用完整对象，把推断依据留在标定中。解算后的 [动作文件](PROTOCOL.md#十指接触) 存三维绳芯坐标和绕行采样点，不能直接复制标定节点。
- 脱绳即删除支点。仍有可见弯折时可用 `releaseGuide` 估计自由点，或用下文的具名折点描述。绳已拉直时直接连向下一支点。复核 `fingers.contacts` 的经过顺序和偏移，检查整段绳的[净距与帧间穿插](DIAGNOSTICS.md#手指与绳股)。

## 直股和配对

- **直股**。沿用上例，若第 12 帧食指到球轴之间整股清晰绷直，可在 constraints.json 的 straightSpans 中写 `{"start":12,"end":12,"between":["index","end"],"evidence":"12 帧食指出线口至球轴连续绷直"}`。只适用于特定分支时加 hypothesis 指定 case 名。编译器按最终绳路计算股序。区间内路线须一致，目标股不能夹带导向点、arm 或释放点，也不能与实测、绕臂转搭或绕指回股区间重叠。
- **配对**。paired 每行 `[起帧,止帧]`，全段为 visible，线名、顺序、方向、点数和遮挡圆逐帧一一对应。换层或遮挡突变就断开。
- **自动匹配**。按画面模式仅对 visible 或 partial 的连续直线尝试自动锁定。要求线长至少 40 px，自身弦偏和折返各不超过 2 px，与唯一一股支点弦相距不超过 5 px（visible 还受像素容差限制），且覆盖至少 45%。候选重合或有中间导向点时保留自由形状。人体避让可使自动匹配的直股局部偏转，需复核。明确的松圈或折点应写入路线，避免把局部直段误判为整股绷紧。

## 特殊动作

分层工程的以下字段写在 hypotheses.json，其中 `guideDepthMm`、`fingerPoses`、`armContact` 用于 1A、4A。各组均可用 `behind` 指定遮挡区间。分层工程中 `fingerReturns` 和 `armTransfers` 要求以球轴结束的固定系绳路线，仅用于 1A。

- **收放与交接**。`phases` 从 0 起，每项如 `{"endFrame":0,"phase":"normal","woundM":0}`，后续状态描述截至这一帧的区间，卷绕量线性插值，末项后恢复常态。轴到指再回轴时可写 `fingerReturns`，每项含 `start,end,joint,side,evidence`，路线以 `Y0 R8 Y0` 等收尾，避开 traced 实测及绕臂转搭区间。`fingerReturns.side` 描述球槽出股方向，沿轴向与径向的叉积取 1，反向取 −1。手指绕行面另在 `support.side` 中填写。
- **折点与松圈**。`guides` 按名称给出 `[[帧,x,y],…]`，在 `timeline.shape[].via` 中引用。共享三维折点才重用名称，投影相交则各自独立。`curves` 列出松圈控制点名称。可在 `guideDepthMm` 写 `[[帧,{"点名":相对球心Z毫米}]]`，只用于实测区间的自由点。
- **反三角等相扣绳形**。在支持 `traced` 的单绳标定中，把可辨认的相扣区间写入 constraints.json 的 `traced`，两次经过同一交汇点时引用同名折点。普通松圈拟合可能把同名折点沿不同支段分别平滑。用 `inspect --fields strings` 确认两次经过的三维坐标完全一致，再核对从交汇点到手指和球槽的各条短边。只在画面上交叉的两段仍要分别标注。
- **局部姿势**。`handYaw`、`elbows` 按 L/R 分别列出 `[帧,度]`、`[帧,x,y,权重]`。`fingerPoses` 每项含 `digit`（如 `LThumb`）、`evidence` 和 `keys`。每行 `[帧,指根,第二点,第三点,指尖]` 的四点均为相对手腕的三维毫米坐标，仅用于该段未挂绳的手指。
- **绕臂**。`behind` 每行 `[起帧,止帧,遮挡物]` 包含两端。遮挡物填 L 或 R 表示该侧手臂，填 head 表示头部。`armContact` 用 `[帧,从肘到肩的比例,袖面偏转度]` 定义托绳侧的 `arm` 点。`armTransfers` 每项按 `start < lift < contact < release` 给出开始、提绳、触轴、脱臂的帧号。以 R10 起绳为例，触轴前后路线由 `R10 arm L7 Y0` 变为 `R10 Y0 L7 Y0`。

### 身体绕行

本节适用于 1A、4A、5A。2A、3A 的 `bodyWraps` 写在每条轨迹中，仅支持[双绳绕腕](DUAL.md#双绳绕腕)。

在 hypotheses.json 的 `bodyWraps` 中命名绕行，再把名称放入对应绳股的 `timeline.shape[].via`，或直接在路线键中引用。以下为三个独立的示例。

```json
{
  "bodyWraps": {
    "nape": {"type":"neck","entry":"R","lift":[[20,1],[24,0],[30,0],[35,1]],"evidence":"绳圈越过头顶，右肩入线，双侧有下垂股"},
    "sleeve": {"type":"elbow","side":"R","entry":"back","evidence":"回股先在右臂后被遮挡，从肘外缘折返"},
    "under": {"type":"thigh","side":"R","entry":"L","along":0.8,"evidence":"右膝抬起，绳从左侧进入，靠近膝盖处被大腿遮挡，另一侧有出线"}
  }
}
```

- 从绳头向绳尾读。颈部的 `entry` 为先经过的骨架侧，随转身变化。`lift` 按帧线性插值，0 为后颈，0.5 为后脑，1 为头顶。只在路线引用该名称的区间生效。俯身导致耳位缩短、原片可支持姿态修正时，才在 neck 中提供可选的 `earCenterMm`。它以肩中心为原点，按躯干向左、向上、向前给出落颈时的双耳中点毫米坐标。头部整体平移，权重随 lift 从 0 到 0.5 线性减至零。同帧只能有一个耳位估计。
- 肘部的 `side` 选择骨架左臂或右臂，`entry` 取 front 或 back，给出朝镜头侧或背镜头侧的初始入线方向。身体导向点可沿表面滑移。`behind` 只设置球的遮挡，`armSide` 只提供避让方向和间隙，均不能指定一股绳经过哪里。
- 抬腿时在同层另写 `legLifts`，按骨架侧各设一项，如 `{"R":{"keys":[[10,0,0,0,0],[16,1,15,85,-5],[23,0,15,0,0]],"evidence":"右膝抬至髋高，胫骨接近竖直，随后落脚"}}`。每行依次为帧号、混合权重、水平朝向、大腿前摆角、小腿前摆角。至少两行，帧号严格递增。权重 0–1 从站姿过渡到指定姿态，首末键外沿用站姿。角度用度，水平 0° 朝镜头，正角转向画面右方。大腿和小腿各自以竖直向下为 0°，沿该朝向前摆为正。
- `thigh` 的 `side` 指绕过哪条腿，`entry` 是沿材料顺序先经过的身体侧，`along` 从髋 0 到膝 1。大腿竖直时无法定向，先核对抬腿时段。仅抬腿不增加绳路节点。能辨认腿下绕行时，再把名称放入对应股，正面和侧面复核进出线与膝位。
- 跨脚入线时先找绳在小腿前、鞋尖下方和踝后各自可见的曝光。用 `legLifts` 对齐膝、踝和鞋底，再用 `guides` 和 `curves` 记录扫过脚部的弧顶。过脚完成后，若能辨认大腿下的进出线，再将路线切至 `thigh`。用相邻帧和侧面视角检查跨越顺序，净距为正也可能绕错侧。
- 名称不得与像素导向点或保留节点重名。同帧不能混用实测绳路或自动曲线，展开后路线最多 64 个节点。注明遮挡处的估计，复核[身体绕行](DIAGNOSTICS.md#身体绕行)。

## 试算

下例使用默认假设。显式选分支时，校验、分析及复核使用同一 `--hypothesis 名称`。省去 `--video` 只检查字段、引用和区间。

```text
node yoyo.mjs validate-calibration scratch/run-example/project --video practice.mp4
node yoyo.mjs analyze practice.mp4 -d 1A --calibration scratch/run-example/project -o scratch/run-example/motion.json
```

随后按[诊断说明](DIAGNOSTICS.md)复核。绳长不可达、接触跳变或线位超限时，依次检查尺度和球心、出线位置、漏边、接触顺序与收放。保留真实遮挡和测量容差，不靠虚构卷绕、放宽阈值或调整球轴消除报错。可复用的定稿存入 `calibrations/<原片小写 SHA-256>/`，保留既有版本，避免未经核对替换同源标定。回到上面的检查步骤，用定稿重新分析并验证。

