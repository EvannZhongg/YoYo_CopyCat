# 从原片证据到可复核的动作

一个原片可以有多种合理的搭绳解释。最有用的检验是固定原片、描线、尺度、材料长度与留出集，只改有争议的经过，再检查两侧边界和整片。单机位通常不能唯一确定深度、绕行面和球槽内的真实绕法。

## 共用观测和复核

各组使用同一条 `observe --candidates` 流程。先读[候选与观测](../skills/yoyo-analysis/references/CANDIDATES.md)，独立看原片，再按球号核对 `tracks[k].samples`。重复曝光保留逐帧位置，共享首帧索引。`cups.json` 仅记录有双杯候选的独立曝光，每条以 `ball`、`frame` 定位。

确认球心后，先按[球轴识别与校准](../skills/yoyo-analysis/references/AXLE.md)记录每颗球的初值和转向，再判搭轴。完成标定后按同一份原片执行 `validate-calibration`、`analyze` 和 `review`。逐球核对 `axles[].mismatchedFrames` 和 `axles[].cupProjection`。前者检查回放与计划的一致性，后者检查独立曝光中双杯方向与回放轴的投影夹角。投影不可比或误差超过 15° 时回看原片。

## 双绳标定

2A 和 3A 按[双球分析步骤](../skills/yoyo-analysis/references/DUAL.md)制作 `paired.json`。两颗球共用原片摘要、采样帧率、尺度、双手握点、深度关键帧和教学步骤。`tracks[0]` 从 R10 到 Y0，`tracks[1]` 从 L10 到 Y1。双球交会时用 `depthOrder` 标出 Y0 相对 Y1 的前后顺序。每项提供 start、end、relativeTo（Y1）、side（front 或 back）、minGapMm 和 evidence，帧号含两端。球心深度与交叉处的绳股深度分别复核。两条轨迹的 `ball` 帧数相同，每条独立填写 `axle`、`cordLength`、`phases` 和 `routes`。换层时沿绳追踪同一颗球，只有确认搭上对侧球轴才把它写成中间节点。每段路线用 `evidence` 记录依据和不确定处。

[2A 连续回旋](../skills/yoyo-analysis/references/DUAL.md#2a-连续回旋)按每只手的实际放出、回卷和再次放出分别写 `phases`。先确认绳段缩短是否由卷绕引起，排除前后摆动、遮挡和绕臂。片尾仍在回旋时保留截断状态。

2A、3A 的[绕腕](../skills/yoyo-analysis/references/DUAL.md#双绳绕腕)在对应的 `tracks[k].bodyWraps` 中命名，按材料顺序插入 `routes[].nodes`。`side` 取被绕的手侧，绕腕位置和进出角随帧号插值。球在手臂后方的遮挡另记 `behind`。在入腕、贴腕和脱离时对照[掌面诊断](../skills/yoyo-analysis/references/DIAGNOSTICS.md#掌面与手腕)和前臂净距。

有跨轴证据时，先独立标出两球间持续跨轴的区间，再填写每条绳的路线。顶层 `crossMounts` 每项含 `start`、`end` 和非空 `evidence`，从 0 编号，含两端。区间内至少有一根绳经过对方球轴。换股时先搭上再松开，确保每个帧间隔有一根绳持续跨轴。确认完全脱开时留出无跨轴的帧，再另起一段。区间外若有跨轴，校验也会报错。`validate-calibration` 和 `diagnose` 的 `crossMountRuns` 可对照两条绳的实际分工。各绳自己的搭指、离指和本球回股单独记录。

若本球搭到横股后由食指托起两股，在对应的 `tracks[k].fingerReturns` 标出保持区间。该段路线末尾连续经过本球轴、手指、本球轴。首次搭指时若尚未搭轴，先单独标支点。见[绕指双股](../skills/yoyo-analysis/references/DUAL.md#绕指双股)。

按画面模式下，双绳各自的 `guides` 像素折点在重采样和平滑时保持位置。在两条绳弯尚未拉紧时，按出入股的遮挡关系填写各自的 `guideDepthMm`。每行给出帧号和局部导向点相对本球球心的偏移量（毫米，正值朝镜头），未标注的点沿投影绳路插值。明确穿套时用顶层 `interlocks` 给出名称、像素时间线、上侧交叉的前股和证据。两条路线只在该时间线区间内各引用一次同名穿套点，不能再定义同名局部导向点。在绳股暂时重叠、局部离轴或脱指时，沿相邻帧跟踪同一处共享折返。持续相扣就保留同一名称并注明遮挡，确认脱出后才结束这段标记。核对 `validate-calibration` 列出的所有 `interlockGaps` 及前后帧。示例见[两绳穿套](../skills/yoyo-analysis/references/DUAL.md#区分普通交叉与两绳穿套)。

先运行 `node yoyo.mjs scratch`。把下面的 `scratch/run-example` 换成返回目录，`practice.mp4` 换成原片。下例用 3A，处理 2A 时将两处 `-d 3A` 换成 `-d 2A`，并在标定中写 `"division":"2A"`。从抽帧目录的 `observations.json` 读取摘要和帧率。用候选时需本地模型，按下方示例分段查询。

```text
node yoyo.mjs observe practice.mp4 scratch/run-example/frames --candidates -d 3A
node yoyo.mjs inspect-calibration scratch/run-example/frames/observations.json --candidates scratch/run-example/frames/candidates.json --frames 0:1
node yoyo.mjs calibration-schema --layer paired
```

将复核后的 `tracks[k].samples` 填入对应的 `tracks[k].ball`，逐球填 `axle`，标定保存到 `scratch/run-example/paired.json`。校验和分析都传入所在目录。双绳标定每个目录保存一种解释，试算不同解释时使用独立目录。

```text
node yoyo.mjs validate-calibration scratch/run-example --video practice.mp4
node yoyo.mjs analyze practice.mp4 -d 3A --calibration scratch/run-example -o scratch/run-example/motion.json
node yoyo.mjs validate scratch/run-example/motion.json
node yoyo.mjs review practice.mp4 scratch/run-example/motion.json --calibration scratch/run-example --substeps 8 --at 0 --report scratch/run-example/review.json
```

把 `--at 0` 改为交叉、搭脱或收球的秒数。按[双绳几何检查](finger-contact.md#如何复核)核对各球与各绳，再在工作台关闭镜像，对照原片确认球位与股序。双绳工程没有逐线观测，`coverage.verificationStatus` 为 `unavailable`。只看几何时可独立运行 `diagnose`。

## 1A、4A、5A 分层标注

[4A 离绳](../skills/yoyo-analysis/references/OFFSTRING.md)沿用分层工程，分别标注球的搭脱和绳尾的松开、接回。托绳时以指面为末端，脱手时以 `guides.FREE` 给出绳尾像素位置。球在空中时仍逐帧记录球心和轴向。

以下分层工程支持 `--hypothesis` 选取解释、`review` 回投原片和 `compare-reviews` 对比报告。

原流程已经有独立的 observe 和候选提取，但编译后只保存一个标定对象。直接在这个对象上修订有三个问题。

- 描线靠数组下标对应拟合参数，股归属又靠整数对应当帧路线。前方少搭一次，后面所有股序都会改变，旧整数仍可能合法。
- 候选、手工实测和遮挡补点进入相同的逐帧轨迹。只看求解输入难以还原哪些值来自原片。
- 同一条标线换了归属，原复核摘要也会变，导致两版整绳投影无法直接比较。

现在使用下列文件。前三层是可追溯的输入，求解时在内存中生成一份选定假设的完整计划。播放器只读最后一层。

| 文件 | 记录什么 | 改判右食指是否搭线时 |
| --- | --- | --- |
| `observations.json` | 原片摘要、采样帧率、逐帧可见程度、具名绳芯、遮挡圆、实测球与配重、备注 | 原样保留 |
| `hypotheses.json` | 观测文件摘要、共同时间线与姿态估计、各解释的依据和局部差异 | 新建一个 case，改变争议区间的经过与标线归属 |
| `constraints.json` | 比例尺、整绳长度、长度模式、线位容差、权重与留出、直股、配对与特殊限制 | 保持共同规则。某种搭线独有的直股用 hypothesis 限定 |
| `motion.json` | yoyo/3 骨架、双手、球和配重、球轴、绳芯路径、指面支点、收放、余量与步骤 | 每个解释完整重算并单独命名 |

可选的 `candidates.json` 是模型建议。只有 takeCandidates 选中的轨迹才参与求解。候选可以被稀疏修订覆盖，实测球和配重位置优先。零分估计只能放在假设或候选中。复核报告独立于四层，重算后应重新生成。

## Agent 何时读哪些内容

1. 从 [Skill](../skills/yoyo-analysis/SKILL.md) 判断工作类型。新片读[候选与观测](../skills/yoyo-analysis/references/CANDIDATES.md)，已有工程读 [局部窗口](../skills/yoyo-analysis/references/TIMELINE.md)，已有动作可直接 summarize、inspect、diagnose。看原片时保持解码方向，先描线再查看估计。
2. inspect-calibration 读取观测表，优先处理 pending、低置信与重复曝光边界。填写具名短线，遮挡两侧各一条。只在可观察的事实发生纠正时修订这一层。观测原始字节的 SHA-256 写入 hypotheses 的 observationsSha256。改动观测后须重新核对引用。
3. 对同一段建立最小差异。共享 visits、events 和 shape，把分歧放入 cases 中的 edits。每次经过单独命名，含同指回股和多次经过 Y0。用 `frame + line` 找像素证据，用 `between` 指定沿材料方向的两个经过。无法判断就省略归属。见[完整双假设示例](../skills/yoyo-analysis/references/CANDIDATES.md#同一份观测两种解释)。
4. 对每个要试的假设运行 validate-calibration，再执行 analyze 和 review。检查局部窗口及首尾相邻帧。保留失败假设与错误原因，修订时只改对应层。compare-reviews 只比较同原片、同组别、同采样轴的报告。

## 求解器实际做了什么

| 阶段 | 数据与约束 | 核心代码 |
| --- | --- | --- |
| 采样和跟踪 | 统一时间轴和分析像素系。自动路径从姿态和像素推测轨迹与接触。标定路径仍从原片提取身体和手部关键点 | analysis/sampling.py、analyze.py、cups.py |
| 编译与校验 | 先应用选定假设的区间修改，再按最终路线解析股。arm 可作形状锚点，导向点、释放点、贴指弧不增加物理股序。校验端点、接触顺序、每帧最多一次搭脱、支点身份、区间互斥及深度条件 | analysis/project.py、timeline.py、calibration_spec.py |
| 三维重建 | 以肩中心为原点，像素按比例换算为米，Y 翻转，+Z 朝向镜头。插值深度、握点和导向点，结合手型先验与手臂可达性拟合骨架。球轴由独立观测确定 | analysis/calibration.py、rig、physics/axle.py |
| 深度、碰撞和接触 | 按身体绕行标注生成后颈、肘外侧或大腿下方的绳弧，避开头颈、胸肩、手臂、腰臀和双腿，检查相对深度，处理松圈、绕臂、脱线、回股和实测曲线。各组用 `behind` 标注球在手臂或头后的区间。在骨架允许的深度内检查配重和球的帧间扫掠。达到几何限值仍须核对原片 | physics/collision.py、reach.py、armcord.py、torso.py |
| 整绳和指面 | phase_schedule 统一卷绕。先按材料预算处理直股、松弛和特殊路径，再用动力学调整自由点、拟合手指和绕行弧。相邻帧按经过身份保留绕行先验 | physics/cord.py、length.py、dynamics.py、fingers.py、surface.py |
| 输出与验收 | 结构校验、源帧回投、播放器插值、实际绘制球槽分别检查。播放端恢复省略的时间、轴和腕点，匹配共同支点再插值自由段 | motion.py、checks、web/motion.js、cord.js、groove.js |

这是原片驱动的运动重建。默认 adaptive 下，整绳长度等于卷绕量、三维中心线弧长与未解释余量之和。fixed 需用完放出长度。余量本身不能确定遗漏的绳段在哪里。求解器没有根据张力反推球的完整加速度或自旋。

## 如何读失败

遇到绕头、绕肘或腿下穿绳，先在原片找入线和出线，再在对应股上标注 [bodyWraps](../skills/yoyo-analysis/references/CALIBRATION.md#身体绕行)。碰撞检查只能排除穿模，颈前和颈后都可能有足够净距。绕颈时逐帧查看中面交点的方向。穿腿时结合抬腿和落脚时序核对大腿下方的进出线。按[身体绕行诊断](../skills/yoyo-analysis/references/DIAGNOSTICS.md#身体绕行)同时检查源帧、帧间和实际绘制路径的净距。仅有局部描线时，保留遮挡假设的证据和不确定性。

| 现象 | 优先检查 |
| --- | --- |
| 原片、帧率或观测摘要不符 | 文件来源、采样及修订记录，禁止直接换摘要沿用未核对的引用 |
| 标线名不存在、between 不相邻 | 该帧原始线名和最终 visits，检查提前搭线或延后释放 |
| 超预算、深度或特殊约束冲突 | 先看球和握点是否跟错，再看尺度、漏股、绕行和卷绕时序 |
| 整绳误差小，指定股误差大 | 可能命中了另一股。复核折返、重叠和遮挡顺序 |
| 源帧通过但播放穿插 | 加密 substeps，检查接触边界、指面和球槽。离散采样不能证明连续无碰撞 |
| 对照报告出现 assignmentsDiffer | 使用整绳回投误差筛查可疑帧，无法据此确认股归属 |

visible 要求完整描线、遮挡圆列表与正容差。partial 和 uncertain 的误差只作提示。review 用途的线不参与拟合，只有事先留出且没有据此调整其他输入时，才可用作独立检查。详见[逐线证据](../skills/yoyo-analysis/references/EVIDENCE.md)。

## 一次受控试算

对「绕臂、铁塔与三角」的 180 帧样片，[假设文件](../calibrations/2438113e5d5fa0fcd999b0e7a113d00692dcbefd883e05670dc11e0e89c72674/hypotheses.json)保留默认解释 main，另有对照解释 late。只将第 70–73 帧改成 R10 经 L7 到 Y0，L7 到 Y0 之间保留 toss，第 74 帧恢复原路线。该试验相当于推迟 R7 搭线。两版都用 1.16 米、338 像素/米、adaptive，按每个帧间隔八等分复核。

| 指标 | main | late |
| --- | ---: | ---: |
| 第 70–73 帧，每帧最差描线误差的均值 | 5.211 px | 7.323 px |
| 第 73 帧标线 s2 到整绳的误差 | 3.897 px | 14.676 px |
| 全片可做双向线位检查的帧数 | 34 / 180 | 34 / 180 |
| 双向检查超限帧数 | 0 | 0 |

原解释的局部拟合较好。争议区间有一帧 partial、三帧 uncertain，没有可直接比较的共同直股，且描线参与了拟合。两版均通过全片可做双向检查的 34 帧，这个结果无法验证第 70 帧是否真的搭上右食指。

### 复现对照

需要本地模型和对应的实拍样片。运行 `node yoyo.mjs scratch` 后，将下方 scratch/run-example 替换为实际目录。以 practice.mp4 代表同一原片。入口根据原片摘要自动找到标定目录。先用 `node yoyo.mjs calibration-schema --layer hypotheses` 查看假设字段，其他层可将参数换为 observations、constraints 或 candidates。

```text
node yoyo.mjs analyze practice.mp4 -d 1A --hypothesis main -o scratch/run-example/main.json
node yoyo.mjs analyze practice.mp4 -d 1A --hypothesis late -o scratch/run-example/late.json
node yoyo.mjs review practice.mp4 scratch/run-example/main.json --hypothesis main --substeps 8 --report scratch/run-example/main-review.json
node yoyo.mjs review practice.mp4 scratch/run-example/late.json --hypothesis late --substeps 8 --report scratch/run-example/late-review.json
node yoyo.mjs compare-reviews scratch/run-example/main-review.json scratch/run-example/late-review.json --frames 70:73
```
