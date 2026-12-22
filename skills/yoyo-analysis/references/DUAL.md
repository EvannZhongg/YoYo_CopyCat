# 3A 双球分析

两根绳共用原片、时钟和人体骨架。全程保持轨迹 0 为 R10 → Y0，轨迹 1 为 L10 → Y1。按画面方向跟随肩、肘、腕，双球交叉时沿入线和出线跟踪，不能按每帧的左右或高低重新编号。不要镜像。

## 从原片建立标定

以下以 3A 为例。运行 scratch 后把 run-example 换成实际目录，视频名按需替换。输出与不同试算版本分别保存。

~~~text
node yoyo.mjs scratch
node yoyo.mjs models --check
node yoyo.mjs observe practice.mp4 scratch/run-example/frames --candidates -d 3A
node yoyo.mjs inspect-calibration scratch/run-example/frames/observations.json --candidates scratch/run-example/frames/candidates.json --frames 0:1
node yoyo.mjs calibration-schema --layer paired
~~~

按[候选说明](CANDIDATES.md)分段核对 `tracks[k].samples` 和 R10、L10。把修正后的两条轨迹分别填到下表的 `ball`，遮挡估计用零分。按 `cups.json` 的 `ball` 与 `frame` 查原片，先定轴再判断跨轴。看起手、两次放绳、手或头遮挡、交会、侧身、片尾及前后独立曝光。沿每只手的系绳端分别追踪。每球放大检查杯缘、轴槽和圆面，参见[球轴识别](AXLE.md)。无可靠证据的交叉保留自由股，不凭相交像素添加搭轴。

在 scratch/run-example/paired.json 写一份对象。帧号从 0 起，像素按原片左上角为原点，深度以朝向镜头为正。字段类型、长度及范围用上面的 schema 核对。

| 共用字段 | 记录方式 |
| --- | --- |
| sha256、division、fps、name | 原视频摘要、组别、抽样帧率、动作名。使用原件，按抽取时间轴编号 |
| pixelsPerMeter、lengthMode | 以已知尺寸估计像素每米。默认 adaptive 按画面，固定整绳约束用 fixed |
| grips | 每行 [帧号, R10 横坐标, R10 纵坐标, L10 横坐标, L10 纵坐标]。手腕交叉时加密 |
| depth | 每行 [帧号, 肩转角度数, R10 深度, L10 深度, Y0 深度, Y1 深度]，深度单位米。交会前后分别标明近球 |
| depthOrder | 已知两球前后顺序时，按下面的区间标记约束 Y0 相对 Y1 的深度 |
| crossMounts | 跨轴时必填。先按原片写出每段持续跨轴的 start、end、evidence，再核对两条路线。区间含两端 |
| interlocks | 两绳相互穿套的共享折返。可与跨轴、搭指同时存在 |
| tracks | 两项，按 R、L 顺序填写下表。两球球心观测必须等长 |
| steps | 从第 0 帧开始，按事件依次写 startFrame、title、note。说明哪只手放绳、哪股跨轴、何时离开、球如何换层 |

| 单条轨迹字段 | 记录方式 |
| --- | --- |
| ball | 每帧 [球心横坐标, 球心纵坐标, 置信度]。出画或完全被挡仍填估计值，置信度为 0 |
| axle | 分球写 axis、evidence、turns。每段转向写 start、end、axis、evidence，注明哪些帧被遮挡、哪些分量为推断 |
| cordLength、phases | 各自的整绳米数和从第 0 帧起的卷绕关键点。每项写 endFrame、phase、woundM。按[收放约束](PROTOCOL.md)记录 normal、throw、return，允许两手不同步。末尾仍悬球时不补收球 |
| routes | 每项写 startFrame、nodes、evidence，首项从 0 起。沿同一根材料从中指到本球依次列出支点和导向点，每根绳相邻帧至多增减一个接触，保持其余接触顺序 |
| fingerReturns | 可选。标出本球绕指回股的起止、关节、出槽方向及依据，见下方[绕指双股](#绕指双股) |
| guides | 可选。导向点名称映射到 [帧号, 横坐标, 纵坐标] 行，按同名节点插入绳路。只在有折返或松圈依据时使用 |
| guideDepthMm | 可选。逐帧指定本轨迹局部导向点相对本球球心的深度差，例如 `[[24, {"inbound": -30, "returning": 12}]]`。正值靠近镜头。只填本帧路线引用的局部点，未填的点按相邻支点插值。不可单独指定共享穿套点 |
| behind | 可选。每行 [首帧, 末帧, 遮挡物] 包含两端。head、R、L 描述本球位于头或相应手臂后方，绳线绕臂需另行核查 |

例如第二根绳从 L10 经过对侧食指、折向第一颗球的球槽、最后到 Y1 时，nodes 可以写成下列形式。先在不同帧逐个建立支点，脱离时移除相应项。中间再次遇到本球或同一指节也应保留。沿指段的位置和绕行侧见[指面标注](CALIBRATION.md#指面标注)。

~~~json
["L10", {"type":"support","joint":"R7","along":0.5,"side":"auto","evidence":"第 75 帧食指处有折角，手套遮挡绕行侧"}, "Y0", "Y1"]
~~~

## 绕指双股

同一条绳从本球槽到食指再返回本球槽时，在该轨迹的 `routes` 末尾依次写本球、手指支点、本球。先从下方搭指、随后才落轴时，保留落轴前的单次搭指阶段。把双股实际存在的帧区间写入这条轨迹的 `fingerReturns`。例如第 1 号球在第 42–50 帧经过 R7，路线末尾为 Y1 → R7 → Y1。

~~~json
{"fingerReturns":[{"start":42,"end":50,"joint":"R7","side":-1,"evidence":"落轴后可见两条短股，出槽顺序由相邻清晰帧估计。"}]}
~~~

起止都包含在内。`side` 为 1 时，去股位于球轴向量与指向支点的径向向量叉积一侧，−1 表示反向。`support.side` 单独指定绕行指面。区间内同绳不能叠加其他回股标记。若中间还有实测折点，保留各自的导向点。投影落在杯缘内时先复核指位、球轴和遮挡。两手同时托起双股时分别填写两条轨迹，沿出槽、绕指、回槽检查源帧和帧间。`cordPair` 检查不同绳之间的距离，同绳两股仍需单独对照。

## 沿球间短股检查整段跨轴

先查起始帧、结束帧和每次换股前后。两球靠拢、短股被球杯挡住、一道竖股分成两道斜股时，把两手到各球的出线与两球间的回股分开追踪。沿材料顺序判断哪根绳经过了对方球轴。只有像素交叉时不写跨轴。单绳搭上本球后折返也不算跨轴。

例如第 40 至 64 帧保持球间连接，最初由橙绳承担，第 51 帧青绳接入，第 54 帧橙绳离轴。把下列片段放在顶层，另在各自 `routes` 中按表写接触，保留其他真实节点。

~~~json
{"crossMounts":[{"start":40,"end":64,"evidence":"40 帧橙股在 Y1 转折。51–53 帧球间两股可见，54 帧后青股经 Y0 回到 Y1，65 帧两股分别向外摆开。"}]}
~~~

| 帧号 | 橙绳 | 青绳 | crossMountRuns 中的 cords |
| --- | --- | --- | --- |
| 40–50 | R10 → Y1 → Y0 | L10 → Y1 | [0] |
| 51–53 | R10 → Y1 → Y0 | L10 → Y0 → Y1 | [0,1] |
| 54–64 | R10 → Y0 | L10 → Y0 → Y1 | [1] |
| 65 起 | R10 → Y0 | L10 → Y1 | [] |

- 同段内逐帧至少有一根绳经过对方球轴，相邻两帧必须有一根相同的绳持续跨轴。换股先接入、再脱离。两根绳分别只改一个支点仍可能造成整体断开。核对夹在两个非空段之间的 `[]`，即使只持续一帧。各绳的长度余量不能证明球间连接还在。
- 看到脱出再搭时分成两段，留出实际无跨轴的帧。连续区间不可重叠或首尾紧接。没有可辨的交接时刻时回看独立曝光，注明不确定性，保留不同假设供试算，避免为通过校验虚构双搭。`interlockGaps` 只检查两绳穿套。
- 接近手套时，区分直股从指下掠过、真正压出折角和球翻过手指后落到横股。入线下方可辨时用 `down`，实际绕侧被挡时才用 `auto`。同一支点保持时不靠删掉再补回支点改变绕向。抽查首次折角之前、当时、之后及两帧之间的 `supportOffsets`。

## 先确认球和绳股分别在哪一侧

先沿系绳手确认球的身份。正面对着选手时，选手右手 R 通常在画面左侧。若可见右手球从左手球后方摆过，标出有依据的区间。例如下面的对象可作为 depthOrder 中的一项。

~~~json
{"start":43,"end":48,"relativeTo":"Y1","side":"back","minGapMm":50,"evidence":"右手球掠过左手长股背面，按约一个球径估计最小纵深差。"}
~~~

start 和 end 均含在内。front 表示 Y0 较近，back 表示 Y0 较远。minGapMm 约束球心沿镜头方向的最小距离，默认 1 毫米。手套遮挡或球出画时标清估计依据。球心无需在图像上重叠，约束也会生效。若两个球扫过同一画面区域，在持续重叠期间不能互换前后顺序。

分别检查交会前、交会中和绕指后的源帧与帧间时刻。用 `diagnose --at` 对照 `cordPair.ballDepthDeltaMm` 和 `crossings[].depthDeltaMm`。球心前后顺序不能直接推出交点处哪根绳在前，须根据该段实际入线和出线核实。

## 区分普通交叉与两绳穿套

重合像素只能给出二维位置。若两股只在投影中相交，保留各自的路线，确有折返才写局部 guides。同名局部导向点不会绑定深度。若两条入线都在同一处折返、交点随两侧牵引一起移动，沿材料顺序追踪两处交叉，判断相对前后是否反转。检查相扣前、保持、松开后的独立曝光，无法确认的先后次序必须在 evidence 中注明。

从最清晰的交点往前追到第一次掠过、搭指、靠拢和共同折返。检查接入前后的最小净距和折点位置，尤其检查两帧之间是否先弹开再相扣。尚未收紧时按各股轨迹记录局部导向点。若一股已穿过另一条张开的绳弯，按遮挡证据用 guideDepthMm 分别保留入股和回股的深度，在路线的 evidence 中注明推断。核查形成穿套前的每次交叉，避免闭合时让两根实体绳互相穿透。已经共同折返时持续绑定，避免等到两股重新分开可见才建立穿套。

确认穿套的区间用顶层 interlocks 记录，每个事件给一个独立名称。下例仅展示标定片段。

~~~json
{
  "interlocks": [{
    "name": "middle",
    "pixels": [[70,662,261],[71,653,264],[72,651,261]],
    "upperFront": "R",
    "evidence": "两束回股在画面中央共同移动，上侧交叉的前后次序为估计。"
  }]
}
~~~

- pixels 行依次为帧号、横坐标、纵坐标。首末行之间含两端，每条绳在自己的 nodes 里各经过一次该名称，例如 ["R10","middle","Y0"] 和 ["L10","middle","Y1"]。区间外从两条路线移除，保留其他真实搭点。此名称不能同时用作局部 guides。
- 确认入套后，分别追踪手间的共同折返、球槽回股和绕指支点。局部离轴或脱指时只移除对应节点。若交点在重叠或遮挡后沿原方向继续移动，期间没有可见的穿出动作，保留同一名称跨过遮挡，在 evidence 中写明判断依据和估计范围。可用前后清晰帧插值，弯曲或变速时补关键帧。看见脱出、重新入套时才分成两段。
- upperFront 按系绳手选择上侧交叉靠近镜头的一股，R 对应 Y0，L 对应 Y1。下侧交叉的顺序相反。求解会在共同折返点形成一对互穿的绳弯，独立核算两根绳的长度。只标出有依据的区间，避免所有交叉都强制相扣。
- 选择源帧和帧间小数秒一同检查。例如 `node yoyo.mjs diagnose scratch/run-example/motion.json --at 2.366667 2.38 2.4 --report scratch/run-example/crossing.json`。核对 [cordPair](DIAGNOSTICS.md) 中的绳间净距、投影交点和各点前后次序，结合工作台放大并转动模型。对绳长预算不足、绕壳或绕指改动了穿套位置的时刻单独复核。未建模摩擦或张力。

## 重新求解与验收

~~~text
node yoyo.mjs validate-calibration scratch/run-example --video practice.mp4
node yoyo.mjs analyze practice.mp4 -d 3A --calibration scratch/run-example -o scratch/run-example/motion.json
node yoyo.mjs validate scratch/run-example/motion.json
node yoyo.mjs review practice.mp4 scratch/run-example/motion.json --calibration scratch/run-example --substeps 16 --at 0 --report scratch/run-example/review.json
~~~

双绳 validate-calibration 输出的 interlockGaps 列出两次相扣之间完全没有穿套标记的区间。startFrame 和 endFrame 从 0 开始，包含两端。逐段对照原片确认脱出和再入套的依据。没有标记或仅有一段时列表为空，仍需检查起止位置。两根绳共用一根手指时，复核指节上两股的相对位置，避免两股沿同一条绕指弧重叠。

把 --at 后的秒数换成出手、交叉、搭脱及高速段的复查时刻。使用 --cord-length 覆盖整绳长度时，一个值供两绳共用，或按 R、L 顺序给两个值，例如 `--cord-length 0.82 0.85`。确认标定后将 paired.json 存到 calibrations/<sha256>/ 下，工作台分析同一原片时自动匹配。仅在用户要求时按[导入流程](PROTOCOL.md)创建记录。新片可用 POST /api/analyze 提交 video 和 division，再从 GET /api/jobs/{id} 核对记录、时长及预览。

1. 检查两球 confidence 和 axes，尤其是在两手重合时。检查 ballSweep 的最小球间距、两根绳各自的接触变化和材料余量。复核球槽前后的股是否属于正确的绳。
2. 按[几何诊断](DIAGNOSTICS.md)检查源帧、帧间和绘制路径，逐绳读 player 和 ballSurface.pairs，包含两颗球与两根绳的四种组合。绘制弧长变化与 unresolved 分开报告。余量大时先检查误追、漏标、尺度、松圈和深度。
3. 关闭镜像，正面对照原片，侧面检查前后层次。橙绳连蓝球，青绳连紫球。检查 `axles` 中两球的计划偏差和双杯角度。`review -o` 的三栏为原片、Y0 绳回投、Y1 绳回投。双绳没有逐线观测，`coverage.verificationStatus` 为 `unavailable`。仅查几何可直接用 `diagnose`。几何通过不能证明线位、交叉顺序或绳间无碰撞。列出估计区间和未检查项。
