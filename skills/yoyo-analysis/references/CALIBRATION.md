# 1A 标定制作与试算

新片先读[三层输入和双假设示例](CANDIDATES.md)。已有标定目录用 inspect-calibration 查局部。给[时间线](TIMELINE.md)中的每次经过命名，在 case 里按需补[股归属](EVIDENCE.md)和[相对深度](DEPTH.md)。每个假设单独校验和求解。

5A 复用下文的采样和观测表规则。配重轨迹、手指和绳路按 [5A 标定](FREEHAND.md) 填写。

容器报告非整数帧率时，若解码时间戳全片等间隔，按实测间隔确定原始帧率。变帧率素材仍使用容器平均值。以 observe 的采样结果为准。

已有匹配标定时，复制到工作目录，复查有争议的原片和相邻帧后再改。新片可用以下命令提取分析画面，目标目录必须尚不存在。

```text
node yoyo.mjs observe practice.mp4 "scratch/run-example/frames"
```

`frames/observations.json` 只含 `sha256`、采样 `fps` 和空白 `observations`。按 `stride = max(1, round(原始 fps / 30))` 取帧，采样帧 i 对应原始帧 i × stride。帧号从 0 起，区间包含两端。分析画面最长边至多 1280 像素，左上为原点，向右、向下为正。局部放大后把坐标还原。重复曝光保留各自时间戳，共用可见观测。

**先记录画面。** 每帧一项 `{"frame":0,"status":"partial","lines":{"upper":[[110,80],[130,150]]}}`。每条绳芯折线至少两点，遮挡处分开，拖影边缘不算两股。逐帧替换 `pending`，不从回投反推观测。

| status | 用法 |
| --- | --- |
| `visible` | 全部可见边均已描出。在 constraints.json 指定正数 `limitPx` 或按帧给 `limits`（如 `[[3,5],[4,7]]`，覆盖默认值，帧号递增），观测行另填 `masks`（遮挡圆 `[x,y,r]` 的列表，可空）。双向检查漏边与遮挡外多余线段 |
| `partial` | 至少一条可辨折线，只检查这些线到回投的距离 |
| `uncertain` | 归属存疑或模糊，保留能辨认的线，允许空对象 |
| `not_visible` | 确认不可见，`lines` 为空对象 |

**再补齐求解输入。** 除尺度、长度与模式放在 constraints.json 外，下表字段都在 hypotheses.json。另须填写 observationsSha256 和 cases。关键帧用递增的整数帧号，示例只说明格式。

| 字段 | 内容 |
| --- | --- |
| `name`、`division` | 片名、`"1A"`。系绳端从首条绳路读取 |
| `ball` | 实测值放在逐帧观测行，格式为 `[x,y,评分]`。假设用 `[帧,x,y,评分]` 补缺或修正候选，遮挡估计评分为 0 |
| `grips` | 关键帧列表，每行 `[帧,Rx,Ry,Lx,Ly]`。跟踪关节中心，系绳手取中指 10，另一手取食指 7。交叉时仍按 R、L 排列。绳在指面的出线位置另用 support 标注 |
| `pixelsPerMeter`、`cordLength` | 用清晰球径和肩宽交叉估计像素/米。对多个拉紧帧按材料经过顺序累加各段三维长度，再加已知卷绕量，估算整绳米数（大于 0，至多 5 米）。双股分别计长 |
| `lengthMode` | 可选。默认 `adaptive` 以放出长度为上限，未被解释的余量单列。仅在全绳路线和尺度可信时使用 `fixed` 强制等长。命令行参数优先于标定 |
| `depth` | 每项如 `{"frame":0,"shoulderYawDeg":28,"rightZ":0.43,"leftZ":0.32,"ballZ":0.49}`，正角表示右肩更靠近镜头，Z 用米 |
| `axle` | 如 `{"axis":[0,0,1],"evidence":"首尾清晰帧端面近圆","turns":[]}`。实际填写帧号和依据。连续独立曝光支持转向才加 `{"start":10,"end":16,"axis":[1,0,1],"evidence":"杯口持续转向右侧"}`，区间递增且不重叠 |
| `timeline` 或 `routes` | 优先用事件时间线，也可直接给路线键。按原片观察选择 R10 或 L10 起绳，全片固定。第 0 帧起按材料顺序列出 2–64 个节点，整条路线延续到下一项。相邻帧最多增减一次接触 |
| `steps` | 如 `[{"startFrame":0,"title":"放球","note":"右中指系绳，左手张开。"}]`，从 0 开始 |

## 指面标注

先定位搭线前、受力转折、滑移和脱线后的独立曝光。识别绳从哪一面绕过时，查看指缘遮挡、两侧出线方向及手指运动是否带动绳股。只在投影中重合的一帧不足以确认搭绳。被遮挡的两段可见绳芯分开描，保留缺口。

| 字段 | 标注方法 |
| --- | --- |
| `type` | 固定为 `support`，用于路线中每一次手指承托，包括回到系绳指的另一股。5A 的手指也按此标注 |
| `joint` | 骨架侧 L 或 R 加关节号。拇、食、中、无名、小指从指根到指尖分别是 1–4、5–8、9–12、13–16、17–20。腕点 0 不能作支点 |
| `along` | 从该关节朝同指下一关节的比例，范围 0–1。L6 和 L7 之间的中点写 L6、0.5。恰在指尖 L8 写 L8、0。指尖 4、8、12、16、20 都只能取 0 |
| `side` | 绳经过的指面，按未开镜像时的世界坐标。朝镜头 `front` (+Z)，背向镜头 `back` (−Z)，画面左 `left` (−X)、右 `right` (+X)、上 `up` (+Y)、下 `down` (−Y)。方向与 L/R 及绳运动方向无关。只有接触可辨时填 `auto`，实际偏移由几何估计 |
| `evidence` | 非空。列帧号、能看到的转折和遮挡、估计的细节。仅深度不确定时保留支点并注明，是否接触都不确定时分别试算有支点和无支点两版 |

例中右中指系绳，左食指第一次接触时靠近第二关节，绳随后往指尖滑。第 15 帧脱离后还有短暂弯折。实际标注按画面填写，不沿用示例帧号。

```json
[
  {"startFrame":0,"nodes":["R10","Y0"]},
  {"startFrame":12,"nodes":["R10",{"type":"support","joint":"L6","along":0.75,"side":"front","evidence":"12 帧绳芯遮住左食指，转折随指上移"},"Y0"]},
  {"startFrame":13,"nodes":["R10",{"type":"support","joint":"L7","along":0,"side":"front","evidence":"13 帧转折滑到末节起点"},"Y0"]},
  {"startFrame":14,"nodes":["R10",{"type":"support","joint":"L7","along":0.5,"side":"auto","evidence":"14 帧两边仍受力，指腹处遮挡，前后不清"},"Y0"]},
  {"startFrame":15,"nodes":["R10",{"type":"releaseGuide","anchor":"L7"},"Y0"]},
  {"startFrame":16,"nodes":["R10","Y0"]}
]
```

- `along` 和 `side` 随整条路线保持，到下一项才更新。滑动时按可辨位置补关键帧。同指跨关节仍是一处支撑。两股绕过同一指时按先后各写一次，分别给出位置和绕行面。中途经过球轴时保留中间的 Y0。
- `side` 选的是垂直于指骨的截面上的半侧。方向与指骨平行时无法定义绕行面。例如食指竖直、绳芯在指前时选 `front`。绳向指尖滑动用 `along` 表达。
- 标定中简写 `"L7"` 表示 L7、`along=0`、`side=auto`。精细标注用完整对象，把推断依据留在标定中。解算后的 [动作文件](PROTOCOL.md#十指接触) 存三维绳芯坐标和绕行采样点，不能直接复制标定节点。
- 脱绳即删除支点。仍有可见弯折时可用 `releaseGuide` 估计自由点，或用下文的具名折点描述。绳已拉直时直接连向下一支点。复核 `fingers.contacts` 的经过顺序和偏移，检查整段绳的[净距与帧间穿插](DIAGNOSTICS.md#手指与绳股)。

## 其他约束

straightSpans、traced、paired、armSide 属于 constraints.json。phases、fingerReturns、guides、curves、guideDepthMm、姿态及绕臂经过属于 hypotheses.json。

- **直股**。`straightSpans` 每项如 `{"start":201,"end":201,"between":["mount","right"],"evidence":"手与球之间的上股在衣服前清晰可见"}`。例中若路线为 `CW Y0 R7 L7 Y0`，第 0 股是 CW 到 Y0，第 1 股是 Y0 到 R7，例中这两次经过的 id 分别是 mount 和 right。只适用于特定分支时加 `hypothesis` 指定 case 名。只数系绳端、手指支点、配重和球轴，重复经过照常计数。贴指圆弧不增加股数。起止帧均计入，区间内路线要一致。目标股不得夹带导向点或释放点，不与实测、绕臂转搭、绕指回股区间重叠。该项适用于确认无中间弯折的股。若与其他约束冲突则重新查看原片。
- **自动匹配**。按画面模式仅对 visible 或 partial 的连续直线尝试自动锁定。要求线长至少 40 px，自身弦偏和折返各不超过 2 px，与唯一一股支点弦相距不超过 5 px（visible 还受像素容差限制），且覆盖至少 45%。候选重合或有中间导向点时保留自由形状。人体避让可使自动匹配的直股局部偏转，需复核。明确的松圈或折点应写入路线，避免把局部直段误判为整股绷紧。
- **收放与交接**。`phases` 从 0 起，每项如 `{"endFrame":0,"phase":"normal","woundM":0}`，后续状态描述截至这一帧的区间，卷绕量线性插值，末项后恢复常态。轴到指再回轴时可写 `fingerReturns`，每项含 `start,end,joint,side,evidence`，路线以 `Y0 R8 Y0` 等收尾，避开描线及绕臂区间。`fingerReturns.side` 描述球槽出股方向，沿轴向与径向的叉积取 1，反向取 −1。手指绕行面另在 `support.side` 中填写。
- **折点与松圈**。`guides` 按名称给出 `[[帧,x,y],…]`，在 `routes` 中引用。共享三维折点才重用名称，投影相交则各自独立。`curves` 列出松圈控制点名称。`traced` 每行 `[起帧,止帧,允许位移像素]`，实测区间不混用自动曲线、绕臂和释放点。可在 `guideDepthMm` 写 `[[帧,{"点名":相对球心Z毫米}]]`，只用于实测区间的自由点。
- **配对**。`paired` 每行 `[起帧,止帧]`，全段为 `visible`，逐帧折线名称、条数、顺序、方向、点数和遮挡圆一一对应。换层或遮挡突变就断开。配对只提供帧间插值参考。
- **局部姿势**。`handYaw`、`elbows` 按 L/R 分别列出 `[帧,度]`、`[帧,x,y,权重]`。`fingerPoses` 每项含 `digit`（如 `LThumb`）、`evidence` 和 `keys`。每行 `[帧,指根,第二点,第三点,指尖]` 的四点均为相对手腕的三维毫米坐标，仅用于该段未挂绳的手指。
- **绕臂**。`behind` 每行 `[起帧,止帧,手侧]` 指定球在臂后。`armContact` 用 `[帧,从肘到肩的比例,袖面偏转度]` 定义托绳侧的 `arm` 点。`armSide` 用 `[起帧,止帧,三维避让向量,额外间距米数]`。`armTransfers` 每项按 `start < lift < contact < release` 给出开始、提绳、触轴、脱臂的帧号。以 R10 起绳为例，触轴前后路线由 `R10 arm L7 Y0` 变为 `R10 Y0 L7 Y0`。

用 `node yoyo.mjs calibration-schema --layer constraints` 只查看约束结构，另可指定 observations、hypotheses 或 candidates。省略 --layer 查看工程结构。下例使用默认假设。多分支时给校验、分析及复核命令都加相同的 `--hypothesis 名称`。省去 `--video` 只检查字段、引用和区间。

```text
node yoyo.mjs validate-calibration scratch/run-example/project --video practice.mp4
node yoyo.mjs analyze practice.mp4 -d 1A --calibration scratch/run-example/project -o scratch/run-example/motion.json
```

随后按[诊断说明](DIAGNOSTICS.md)复核。绳长不可达、接触跳变或线位超限时，依次检查尺度和球心、出线位置、漏边、接触顺序与收放。保留真实遮挡和测量容差，不靠虚构卷绕、放宽阈值或调整球轴消除报错。可复用的定稿存入 `calibrations/<原片小写 SHA-256>/`，保留既有版本，避免未经核对替换同源标定。回到上面的检查步骤，用定稿重新分析并验证。

