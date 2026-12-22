# 诊断与验收

先用 `node yoyo.mjs validate scratch/run-example/motion.json` 检查待复核文件。按任务选择检查，输出使用新文件名。

**仅凭动作 JSON 检查几何。** 两个命令均适用于全部组别。第一个命令检查源帧、逐球位移、十指接触与绳对身体各部位的净距。第二个命令还检查帧间与指定秒数，适合复核快速交接或穿插。按任务选一条，替换示例时刻。

```text
node yoyo.mjs diagnose scratch/run-example/motion.json --report "scratch/run-example/geometry.json"
node yoyo.mjs diagnose scratch/run-example/motion.json --substeps 32 --at 0.05 --report "scratch/run-example/playback.json"
```

**[4A 离绳](OFFSTRING.md)。** 在接绳、离绳和绳尾松开或接回的前后分别抽样。用 `inspect --fields balls,strings,fingers,phase,wound,unresolved` 复核球心、Y0 访问、末指和绳长。对照 `player` 的实际绘制绳和 `ballSurface` 的净距。球离绳期间继续看球位，末端手指离开后核对自由绳尾轨迹。

**2A、3A 双绳。** [双球分析](DUAL.md)中，`player` 每个时刻有两行，按 `cord` 区分。核对 `ballSweep` 及 `ballSurface.pairs` 四种组合。样本数包含两根绳，不能当作视频帧数。对 [2A 连续回旋](DUAL.md#2a-连续回旋)，在每次换向前后比对两条绳各自的 `phase`、`wound` 和 `unresolved`。

对照 `validate-calibration` 与 `diagnose` 的 `crossMountRuns`。每段 `startFrame` 至 `endFrame` 含首尾，`cords` 列出经过对方球轴的绳序，0 对应 R10，1 对应 L10，空数组表示该段没有跨轴。检查两段之间的空帧及换股时是否有一根绳持续搭轴。与 `interlockGaps` 分开读，只拿到动作文件时也能查跨轴。

加 `--substeps` 后看 `ballSurface.pairs` 里发生跨轴的组合。`crossMountSamples` 统计标有对方轴的源帧及两端都标有该轴的帧间绘制样本。`maxMountClearanceMm` 是这些样本中整根绘制绳到该轴承的最大净距，`worstMountAt` 给出秒数。异常增大时检查轴心访问是否在插值或绕壳时丢失。最靠近球轴的可能是同绳另一股，不能独立证明指定股的搭轴方向。`player[].mountAnglesDeg` 按 Y0、Y1 给出绘制用的有向搭轴角，空值表示没有唯一的中间访问可跟踪。角度可以跨过 360°，并非测得的球体自转角。

双绳的 `--at` 在同一时刻两行共用 `cordPair`，读取其中一行即可。它取实际绕壳绘制路径的全局最近边，`centerDistanceMm` 是中心距，`clearanceMm` 是扣除一根绳径后的净距。净距为负须检查绳管重叠。无有效边时为 null。`ballDepthDeltaMm` 是同一时刻 Y0 球心深度减去 Y1 球心深度，单位毫米。负值表示选手右手球在后方。即使没有绳股交点也要复核球的前后。按第 0 根绳的材料顺序看 `crossings`，其中 `depthDeltaMm` 为 Z0 减 Z1，正值表示第 0 根绳在前。`depthAlternates` 表示相邻投影交点发生前后反转。结合 `xyMm` 核实两次交叉是否属于同一处穿套。全局最近边也可能属于其他接触，不能仅凭该值判定穿套或受力。

检查穿套的起止边界时，给 `--at` 传入边界前一帧、边界帧、后一帧及其间的小数秒，包含 `interlockGaps` 内部。沿相邻帧追踪同一对交点，核对手指或球轴的局部搭脱是否误删了共享折返。仅采样已标为相扣的区间会漏掉中途松开的情况。

**用原片复核球轴、支点和几何。** 原片、标定、回放共用采样时间轴。高帧率原片自动按分析步长抽帧。标定由原片摘要匹配，试算时在下方命令中明确传入同一份候选标定。插帧或修改时间轴后使用纯几何检查。

```text
node yoyo.mjs review practice.mp4 scratch/run-example/motion.json --calibration "scratch/run-example/project" --substeps 32 --report "scratch/run-example/review.json" -o "scratch/run-example/projection.mp4"
```

分层工程选分支时追加与 analyze 相同的 `--hypothesis` 名称。使用默认标定时省去 `--calibration` 及路径。视频输出 `-o` 可省略，分层三栏为原片、观测和回投，双绳为原片和两绳各自的回投。`supportAudit.mismatches` 按 `frame`、`cord` 记录支点差异。双绳工程不做逐线验收，`coverage.verificationStatus` 为 `unavailable`，不使用 `compare-reviews`。`diagnose` 和 `review` 均支持 `--substeps 2…128` 和 `--at 秒数 [秒数…]`。使用 `--at` 时加 `--report`，时间不超过 `frames[-1].t`，即使 `duration` 更长也一样。`player[].between` 和 `fraction` 给出相邻帧号和插值比例。

### 球轴是否符合原片

按 `axles[].ball` 区分各球。`mismatchedFrames` 检查所有帧的轴向与标定是否一致。`cupProjection` 用标定球心和尺度在原片重新检测，`measured` 为有候选的独立曝光数。`samples[].errorDeg` 是双杯方向与回放轴 XY 投影的最小夹角，两端等价。投影为零时角度不可比，记为 null。`reviewFrames` 列出无法比较或偏差大于 15° 的候选帧，供优先目检。此阈值不参与验收。没有找到杯对的帧不计入比较，不能据此判断轴向正确。按[球轴复核](AXLE.md)检查稳定段、转向与遮挡。

### 手指与绳股

1. 先查 `supportTurns`。同一根绳持续经过同一手指时，扣除指骨方向的最短旋转后，若接触法线仍转过 90° 以上，记录 `between`、`cord`、`nodes`、`joints` 和 `angleDeg`。同指的多次经过按材料顺序配对，前后次数不同且两端都非零时跳过，另行查原片。首次搭指、脱指也要单独检查。
2. 对转动或搭脱边界传入 `--at`，含两侧源帧和帧间时刻。`player[].supportOffsets` 给出 `held`、`pickup`、`release`，以及同一股的估计弧长占比 `arcFraction`。两端都没有支点时回看 `inspect --fields strings,L,R`。精确源帧只与自身配对。
3. `offsetMm` 是在实际绘制绳上按该比例取点，相对于对应指节截面中心的 XYZ 偏移。Y 正为上，Z 正为朝向镜头。搭脱时采用有支点一侧的弧长比例。球槽绕行、松量和滑移都可能使取样位置偏移。核实接触用源帧支点坐标与穿透检查，避免把采样偏移当成真实接触或间隙。

查看 `ballSurface.fingerSweepReview`。与[掌面换侧](#掌面与手腕)共用相邻绘制绳的中间位置估计，按源帧区间、绳序和手指保留最深项。用 `digit`、`bone` 和 `seconds` 定位。即使支点法线转角很小，也要检查两边出线。加密采样后仍在同一时刻突变时，对照指缘、前后臂遮挡和邻指复核绕向，检查调整前后各一帧。快速滑绳也可能触发提示，勿把估算净距当成单个时刻的实测穿透。

遇到绕指突然变成同侧双股时，即使穿透报告为空，也要逐帧核对入线、出线是否仍分居指骨两侧。短暂折返用 `--at` 抽检跳变前后，检查邻指间隙和绳股顺序。持续托绳时不要用虚构的脱绳、重搭去消除跳变。若原片遮挡，说明保留绕向的连续性依据。

1. 用 `review` 复核时先查 `supportAudit.mismatchedFrames`。如有差异，对照 `supportAudit.mismatches` 的 `expected` 与 `actual`，检查是否选错标定、修改路线后漏了解算。这里比较整绳支点的顺序和指面标注，几何与原片仍需分别复核。
2. 查看 `fingerTimeline.digits` 各指的接触区间。`events` 记录 `pickup`、`slide`、`release`。逐次核对搭、滑、脱。同一指多次经过按材料次序查 `sourceFrames[].fingers.contacts`，`arcMm` 是距离绳头的弧长，`point` 是绳芯坐标（米），`offsetMm` 是相对标注骨段位置的三轴偏移（毫米）。对照 `side`、前后曝光出线口和实际偏移确认绕行面。改变指姿时不要误把世界坐标的前后当作掌心和掌背。
3. 查整条绳的穿透，按下表分开记录。找到异常帧后用 `node yoyo.mjs inspect scratch/run-example/motion.json --frames 40:42 --fields fingers,strings,L,R` 检查具体的指骨和绳段。只豁免本绳系绳端出线的局部段。其余支点自身、两侧绳股、再次回到系绳指的绳段都检查。

| 检查位置 | 字段 | 解释 |
| --- | --- | --- |
| 导出的源帧 | `penetrationReview`、`sourceFrames[].fingers.penetrations` | 全部异常帧和每根绳每指最深穿透。按手指是否挂绳分为 `fingerReview` 与 `otherStrandReview` |
| 帧间 | `subframes.penetrations` | 映射球槽前每个区间、每指最深的样本。另看 `transitionReview` 定位搭脱 |
| 实际绘制 | `ballSurface.penetrations`、`player[].penetrations` | 含球槽绕行，前者包括源帧和帧间样本，后者按 `--at` 指定时刻检查。`failedSeconds` 只反映球壳与轴承 |

若多帧都在同一侧杯缘穿壳，先核对动作的 `division` 与原片组别、球轴朝向。求解与采样按组别从 `models/manifest.json` 取球型，标定工程无需另填球径或槽宽。更换球型参数后要重新求解再复核。

`cord`、`segment` 分别是从 0 开始的绳序和绳段起点下标。`bone` 给出被测指骨两端。`distanceMm` 是指骨轴到整段绳芯的最小距离，减去指半径和绳半径即为 `clearanceMm`。半径从项目根目录的 `models/manifest.json` 读取。`geometry.fingerRadiiMm` 按拇指到小指排列，绳半径是 `cordDiameterMm` 的一半。负净距超过 `fingerTimeline.toleranceMm` 时报告穿透。重采样会改变绳段下标，比较两个版本时按绳序、指名、接触顺序和时间定位。

出现异常先复核球心、指姿、接触前后帧和绳的绕行面。检查脱线后是否误留支点，重合股是否漏记一次经过，再核对弧长、松圈和卷绕量。重新求解后同时查原片回投。即使没有穿透，遮挡处的前后顺序仍需注明证据和不确定性。

### 掌面与手腕

各组按画面插值时，普通绳股与绕腕绳股都会尝试避开掌面。球槽长度补偿会根据两手的掌面、腕部和拇指根部净距限制移动。接触点和剩余绳长可能限制避让，仍需检查实际绘制绳。只在两帧之间相交时，请核对出线和接触的前后顺序，再按原片修正局部握点和深度。

分层标定的 `adaptive` 求解会在通过其他约束的候选手位中优先选取掌面无穿透的姿势。若候选都穿掌，会保留穿透最浅的一项。复核时仍需检查下表各项，特别是双手交叠和松圈掠过手腕的帧间。

逐段检查绳股与腕部、掌面和拇指根部的净距。只豁免本绳在系绳中指关节内连续出线的一小段。第一条长边离开该关节后的部分、回股和另一根绳仍要检查。另查[手指与绳股](#手指与绳股)及前臂净距。

| 检查位置 | 读取结果 |
| --- | --- |
| 源帧 | `summarize --geometry` 的 `issues.handShellCollisions` 列出帧号。`diagnose` 和 `review` 用 `handShellReview` 列出帧号，`sourceFrames[].handShellPenetrations` 给出详情 |
| 帧间中心线 | 加 `--substeps` 后查看 `subframes.handShellPenetrations`，每个区间按绳序和手侧保留穿透最深的内点 |
| 球槽补偿后的绘制绳 | `ballSurface.handShellPenetrations` 同时覆盖源帧和帧间。按 `t`、`between`、`fraction` 定位最深样本 |
| 相邻绘制样本之间 | `ballSurface.handSweepReview` 在两次绘制之间查突然换侧。按 `seconds` 给出的起止时间加密复核 |
| 指定秒数 | 用 `--at` 比对 `player[].cordHandShellPenetrations`（中心线）和 `player[].handShellPenetrations`（实际绘制绳） |

`cord` 为零基绳序，`side` 为被测手的骨架侧。沿第 `segment` 段从起点到终点按 `along` 比例定位。净距 `clearanceMm` 已扣除绳半径，负值超过 `fingerTimeline.toleranceMm` 时报告穿透。重采样后段号会改变，比较时对齐时间、绳序和手侧。只有绘制路径异常时，检查入槽股及长度补偿。中心线也异常时，先看掌向、出线口和[绕腕角度](DUAL.md#双绳绕腕)。没有穿透记录仍需对照原片确认绕向。

换侧复核将相邻两条绘制绳按相对弧长对齐，取全部折点在两次采样间的中点，配合同一时刻的手姿检查。穿入超过一个绳径时，每个源帧区间按绳和手侧保留最深一项。`segment` 和 `clearanceMm` 属于这条估算的中间绳路。快速曲线运动、放绳或滑绳也可能触发提示。提高 `--substeps`，比较前后实际出线、手腕和指根位置，区分正常绕行和两次独立避让把同一股推向手掌两侧的跳变。

### 定位直股扭曲

先看 `review` 的 `straight.review`，按帧和从绳头起的股序查找，均从 0 开始。即使一条线落在另一股附近，也要看同股的结果。

| 观察结果 | 复核方向 |
| --- | --- |
| `chordErrorPx` 小，`deviationPx`、`extraMm` 大 | 标线贴合支点连线，但求解出的该股弯曲并且额外占用长度。对照严格守恒和按画面两次求解 |
| `pathErrorPx` 小，`spanErrorPx` 大 | 整根最近点可能命中了另一股。检查接触顺序或同轴往返，不用整绳最近点单独判定直股 |
| `ambiguous`、`guideBend`、`loop`、`contact` 或没有匹配 | 复查连续曝光、是否有遗漏导向点、真实松圈和重合股。没有唯一对应时不自动认定拉紧 |
| 只有两帧之间弯曲 | 用 `--at` 查对应时间的 `player`，区分插值、手指避让与球槽表面绕行 |

`straight.matched` 按帧、按股去重。偏弦统计只包含符合条件的唯一匹配，不计手动注明但无唯一线位的股。该检查不影响 `coverage`。同一批标线参与了拟合，结果不能当作独立真值。

`ropes[].pathRangeMm` 记录重建弧长范围，`unresolvedMm` 给出未解释余量的中位数、最大值和对应帧。`sourceFrames[].unresolved`、`player[].length`、`player[].exposed`、`player[].unresolved` 用米。按画面时 `subframes.maxLengthErrorMm` 只统计超过放出上限的量，严格守恒时统计双向误差。球和配重最大步长旁的 `stepConfidence` 是两端置信度，低分跳变先核对输入轨迹。

### 身体绕行

分层工程有腿下绕行时，用 `inspect-calibration --fields tracks,guides` 对照 `legLifts` 和 `bodyWraps`，从正面、侧面核对大腿下方的弧形与进出线。检查抬腿、穿绳、抽出与落脚的顺序。腰臀、双腿和鞋共用一项最小净距，单位为毫米，独立于胸肩。下半身没有可测几何时净距为 null，不能据此判定无穿插。

| 检查位置 | 绳与下半身的净距 | 负净距定位 |
| --- | --- | --- |
| 源帧，所有组别 | `sourceFrames[].cordLowerBodyClearanceMm`，全片最小值 `minCordLowerBodyClearanceMm` | `lowerBodyReview` 对应 `summarize --geometry` 的 `issues.lowerBodyCollisions`，均为帧号 |
| 帧间，球槽补偿前 | `subframes.minCordLowerBodyClearanceMm` | `subframes.lowerBodyFailedSeconds` |
| 实际绘制，含源帧和帧间 | `ballSurface.minSurfaceLowerBodyClearanceMm` | `ballSurface.lowerBodyFailedSeconds`，与球壳和轴承的 `failedSeconds` 分开 |
| 指定秒数，逐绳 | `player[].cordLowerBodyClearanceMm` 和 `surfaceLowerBodyClearanceMm` | 用 `--at` 复核负净距时刻和两侧相邻样本 |

手从腿下经过时，另查 `sourceFrames[]` 和 `--at` 的 `player[]`。其中 `handLowerBodyClearanceMm` 包括指段、掌壳、拇指根部、手腕和腕带，`forearmLowerBodyClearanceMm` 包括肘关节与前臂。两项都按骨架侧 `L`、`R` 给出毫米值，双绳同一时刻读取一行即可。负值时从侧面查看相邻姿态和原片遮挡。加 `--substeps` 后，`subframes.minHandLowerBodyClearanceMm` 和 `subframes.minForearmLowerBodyClearanceMm` 分侧汇总帧间最小值，`subframes.handLowerBodyReviewSeconds` 列出手或前臂出现负净距的时刻。正常贴靠也可能触及外包面，这两项只用于复核姿态，不计入绳的失败帧或失败秒数。

抽查用户指出的时刻及邻近点。以下时间仅作示例，换成实际秒数。用相同参数分别检查原版和修订版，给报告使用不同文件名。

```text
node yoyo.mjs diagnose scratch/run-example/motion.json --substeps 32 --at 2.80 3.81 6.39 6.49 --report scratch/run-example/body.json
```

若 `cordTorsoClearanceMm` 为正而 `surfaceTorsoClearanceMm` 为负，优先检查球槽绘制补偿。若只有帧间异常，检查相邻帧的支点增减和绳路插值。若两者都为正但绕行方向错误，回查对应股的入线、出线和假设。

- 在 `sourceFrames[].neckCrossingsMm` 按绳索顺序查看颈高范围内的身体中面交点。沿肩线和颈轴定义的后方向为正，前方为负。数值是相对颈轴的深度，不能当作净距。一根绳可以同时有前股和后股，空数组表示该范围内未检出过中面的绳段。
- 用 `--at` 对照 `player[].surfaceNeckCrossingsMm`、`surfaceNeckClearanceMm` 和 `surfaceTorsoClearanceMm`，后两者是实际绘制路径的颈部、胸肩净距。胸肩包括胸壳、锁骨和肩头。按 `armClearanceMm` 的骨架侧区分上臂和前臂，结合对应股的出入线复核绕肘。
- 加密 `--substeps` 后同时查源帧和帧间的 `minCordNeckClearanceMm`、`minCordTorsoClearanceMm`，以及 `ballSurface` 的 `minSurfaceNeckClearanceMm`、`minSurfaceTorsoClearanceMm` 和 `torsoFailedSeconds`。负净距需要复核。胸壳用保守外包面，不能把负值直接当作原片的穿入深度。

### 按顺序定位问题

1. **先对时间和球心。** 在几何检查结果中看 `ballTracks` 的 `between`、`maxStepMm`、`zeroConfidenceFrames`，核对首尾、出入画、重复帧和高速段。5A 另看 `weightTrack`，其中 `head`、`ball` 给出相邻帧线性扫掠的配重到头部、球体包围球净距。负值需要复核，`reviewIntervals` 存起帧号。高评分也可能错跟。回投按球心对齐，线位吻合仍需单独核对球心。
2. **从肩到指尖。** 对齐肩中心，查看正面肘腕和手掌，侧面查前臂穿躯干、球穿手。用 `rig.shinMm`、左右手的 `knuckleSpacingMm`、`fingerLengthErrorMm`、`tipStepMm` 检查骨长、指根和相对手腕的跳变。优先修正尺度、手侧、肘腕和掌向，再调指节。没有抬腿标定时，出画脚步采用站姿估计。
3. **沿整绳追踪。** 对照 `fingerTimeline.digits` 和 `events`，逐次核实拾取、支撑、滑移、释放。查看 `sourceFrames` 中的 `fingers.contacts`。查两手不同出线口、三角短边、松圈弧顶、入槽股与球后股。交叉或近距本身不足以新增接触。跨过 180° 时检查绕轴是否突然换边。
   - 球搭进松圈时，先从系绳端沿绳找到将要入槽的那一股，在相邻帧跟踪它两端的支点。确认球槽接住该股，剩余松圈在原来的两个支点之间连续扫过。逐帧对照搭线前后弧顶的位置，并在两帧之间抽检，避免松圈瞬间换边。
4. **检查穿插。** 按[手指与绳股](#手指与绳股)、[掌面与手腕](#掌面与手腕)逐项检查，再核对[身体各部位净距](#身体绕行)、`ballSurface.failedSeconds`、球壳与轴承净距。负值提示穿插，轴承允许相切。`substeps=N` 每段取 N−1 个内点，无法排除采样之间的碰撞。若 `subframes.minArmClearanceMm` 为负，在一个 `--at` 后列出多个时刻，加密抽检可疑区间，在 `player[].armClearanceMm` 定位具体手臂和时间。
5. **同时检查平滑和保真。** 用 `node yoyo.mjs quality scratch/run-example/free.json scratch/run-example/pickup.json` 比较同片、同时间轴的两份动作 JSON。看每根 `ropes` 的 `turnsOver140`、`secondDifferenceMm` 和接触稳定时的 `stableSecondDifferenceMm`。二阶差分按三帧共同放出的弧长采样，也受真实加速影响。保留有证据的翻绳与接触，优先调整自由绳段。分别核对 `subframes.maxLengthErrorMm` 与 `ballSurface.maxAbsDrawnLengthDeltaMm`、`worstDeltaAt`，后者包含绘制时绕开球壳产生的额外路径。
6. **有标线才验收线位。** 确认 每球的 `axles[].mismatchedFrames` 为空。记录双向覆盖 `checked/frames`，看 `failed`、每条标线到回投的偏差 `edges`、遮挡外多余线段的偏差 `extra` 和 `player[].passed`。`null` 表示未判定。`reviewQueue` 的弱对比只用于排序。命令成功退出仍可能有超限和穿插。投影误差只度量对标注的拟合。


两条命令共用 `sourceFrames`、`ropes` 和几何指标。原片报告的 `coverage.verificationStatus` 只描述双向线位复核。全片通过为 `passed`，部分覆盖且没有超限为 `partial`，完全未判定为 `unchecked`，存在任何超限为 `failed`。引用结论时给出 `fullyChecked/totalFrames`，另列 `partial`、`uncertain`、`not_visible` 的数量。几何检查不生成原片验收结论。

## 比较两版原片验收报告

compare-reviews 的两个输入都必须是 `review --report` 写出的完整报告。直接传入动作 JSON、diagnose 几何报告或对照视频会失败。两份动作须对应同一原片、组别和时间轴。核对支点时用各自的假设，建议两版使用相同的 --substeps。

以下接续[双假设试算](CANDIDATES.md#同一份观测两种解释)。用 free.json 和 pickup.json 分别生成报告。如果两份报告已生成，直接执行最后一条命令，避免覆盖输出。

```text
node yoyo.mjs review practice.mp4 scratch/run-example/free.json --calibration scratch/run-example/project --hypothesis free --substeps 8 --report scratch/run-example/free-review.json
node yoyo.mjs review practice.mp4 scratch/run-example/pickup.json --calibration scratch/run-example/project --hypothesis pickup --substeps 8 --report scratch/run-example/pickup-review.json
node yoyo.mjs compare-reviews scratch/run-example/free-review.json scratch/run-example/pickup-review.json --frames 0:2 -o scratch/run-example/changes.json
```

按实际争议区间替换帧号，省略 `--frames` 比较全片，省略 `-o` 在终端查看结果。指定 `--frames` 时，lines 和 edgeWindow 只取区间内样本，其余几何和覆盖仍为全片。`edgeWindow.meanWorstEdgePx` 对每个可测帧取所有标线的最大正向误差，再按帧平均。包含无法唯一匹配直股的短线、松圈和局部可见线，按相同股归属比较时排除指定股与实际路线不符的帧。`largestIncreases` 列出误差上升最多的十条标线。直股统计稳定时也应查这里是否漏了长股。重看原片与邻近独立曝光，保留无法确认的部分。

- `before` 和 `after` 包含覆盖率、失败帧、支点不一致数量和前十帧、三层穿指及净距、材料余量。`geometry.minCordLowerBodyClearanceMm` 取源帧和帧间最小值，`minSurfaceLowerBodyClearanceMm` 取实际绘制绳最小值，`lowerBodyFailures` 统计绘制绳出现负净距的不同采样时刻数。先查 `sameSubsteps`，采样密度不同会改变检出的穿插数。支点审计分别相对于各自的参考标定。
- `hypothesis` 是复核所选解释，`sourceSha256.observations` 绑定原始观测表字节。若 `projectionSha256` 一致但指定股归属有变，`lines.status` 为 `assignmentsDiffer`，`edgeWindow.target` 为 `wholePath`，只比较到整绳的距离。使用相同的参考假设重新复核可比较相同归属下的误差。
- `videoSha256` 绑定原片。报告内的 `observationsSha256` 绑定标线、状态、遮挡、容差、指定股序及对应支点顺序、球心 XY 与投影尺度，忽略拟合用途、权重和说明。填写 hypotheses.json 时请使用观测表的 baseSha256，勿复制报告的同名字段。若 `lines.status` 是 `observationsDiffer`，请用同一份参考标定复核两版动作，不比较这两份报告的拟合误差。
- `lines.matched` 只统计同帧、同标线、同股的共同样本。优先使用[指定股](EVIDENCE.md)的源帧误差，其他只取两版均唯一匹配且两端引用相同的直股。没有共同样本时为 `noCommonSpans`。中位数和 P95 的 `delta` 均为后版减前版。`worse` 按误差增幅列出增大至少 2 px 的前十项，此值用于排序复核，不改变验收容差。结合覆盖率查看，避免忽略失去匹配的股。参与求解的线只能衡量拟合，不是独立真值。
