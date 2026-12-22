---
name: yoyo-analysis
description: 分析 1A–5A 悠悠球视频，生成、修订或校验 YoYo CopyCat 的 yoyo/3 回放。根据原片、记录 ID 或动作文件追踪球位与绳路，排查绳与手指、胸肩、腰臀和双腿的穿插。为 2A、3A 分别跟踪双球与双绳，复核连续回旋、错拍收放和跨轴搭脱。为 4A 分开判断球的离绳、接绳和自由端交接。为 5A 分别跟踪球与配重，复核放手、换手、过球与接回。逐球核对候选轨迹、双杯方向与分段球轴，复核搭脱、滑移及身体绕行。
---

# 悠悠球招式分析

将原片可见事实、回放中的接触、求解器估计的遮挡深度分开说明。先读摘要和目标区间，再决定是否需要推理或完整诊断。

| 任务 | 按需读取 |
| --- | --- |
| 2A 连续回旋、错拍收放与绕臂 | [逐绳复核回旋](references/DUAL.md#2a-连续回旋) |
| 2A、3A 绕腕和绳股穿掌 | [双绳绕腕](references/DUAL.md#双绳绕腕)与[掌面诊断](references/DIAGNOSTICS.md#掌面与手腕) |
| 2A、3A 双球交叉、独立出球、跨球搭轴与双绳验收 | [双球分析](references/DUAL.md) |
| 4A 离绳、持尾与甩尾、抬腿穿绳 | [离绳分析](references/OFFSTRING.md) |
| 5A 配重离手、过球、交接与扫掠 | [配重与单绳标定](references/FREEHAND.md) |
| 新片提取球、配重、握点候选和补标 | [候选与观测表](references/CANDIDATES.md) |
| 有原片时识别双杯、斜轴、水平动作和转向 | [球轴识别与校准](references/AXLE.md) |
| 按事件标注搭脱、滑移、松圈，或只改几帧 | [时间线与局部编辑](references/TIMELINE.md) |
| 指定某条线的股归属、拟合权重或留出复核 | [逐线证据](references/EVIDENCE.md) |
| 标注球相对握点、配重或另一颗球的深度 | [相对深度](references/DEPTH.md) |
| 导入导出、坐标和整绳约束 | [动作协议与 API](references/PROTOCOL.md) |
| 逐帧标注、改变接触、重解 1A、4A 或 5A | [标定格式](references/CALIBRATION.md) 与 [指面标注示例](references/CALIBRATION.md#指面标注) |
| 比较两个解、检查穿插、抽检某秒 | [几何诊断与原片验收](references/DIAGNOSTICS.md) |
| 绕颈方向错误、跨肩穿模、漏掉绕肘 | [身体绕行标注](references/CALIBRATION.md#身体绕行) 与 [回放检查](references/DIAGNOSTICS.md#身体绕行) |
| 重叠、绕臂、回股或遮挡争议 | [线位复核细则](references/LINE_REVIEW.md) |

## 准备

在含 `yoyo.mjs` 的项目或解压目录运行。准备 Node.js 22.12+ 和 uv，入口自动配置 Python 3.12。单独安装的技能也使用项目内的入口和同版本脚本。视频推理需要本地模型，读取动作、校验和诊断无需权重。

```text
node yoyo.mjs scratch
```

这条命令新建目录并打印相对路径。将本文和参考文档中的 `scratch/run-example` 替换为实际输出，`practice.mp4` 换成原片。已有动作直接替换示例动作路径。相对路径以项目根目录为准。逐条执行并检查退出码，失败即停。优先用参数数组，终端中带空格的路径用双引号，无需激活环境、设置变量、管道或重定向。

保留原件与不同候选，使用新路径写入结果。记录 ID 对应 `data/<id>/meta.json` 和 `motion.json`。有 assetId 时在 `data/assets/<assetId>/` 找 input.video 和 preview.mp4，parentId 指向修订来源。用原片摘要匹配标定，预览经过缩放转码，不能代替原片。

## 视频生成

只需视频和组别。始终按解码画面分析，即使素材本身已经镜像，也保留它的方向。不要询问或推断表演者现实中的惯用手、出球手或拍摄镜像状态，不翻转视频、坐标、球轴或手指引用。

观察起手、接触、换层及片尾。按原片中的骨架连续跟踪 L/R，交叉和转身时沿肩、肘、腕确认同一只手。步骤中用「画面左侧」描述方向，用「系绳手」「托绳手」等描述分工。5A 从配重 CW 沿绳追到 Y0，按可见接触记录手指和脱手区间。标定时先标注原片，再看候选回投。示例组别按需替换。

### 确认球心后，先校准球轴再判搭轴

每次有原片的分析或修订都检查球轴，即使已有标定、自动回放通过校验或用户只指出搭脱问题。先读[球轴识别与校准](references/AXLE.md)。按原片逐球放大起手、稳定空转、搭脱前后、过头、转身和收球，记录能看到两杯的帧、看不清的区间和持续转向。不能从球心轨迹、绳线斜率或组别直接认定轴朝向镜头。

1. 各组共用[候选与观测](references/CANDIDATES.md)。下方命令的 `-d` 取实际组别。先独立观察，再按 `candidates.json` 的 `tracks[].ball` 核对球心和握点。按同一球号查 `cups.json` 的独立曝光，核对杯心连线、槽缝和拖影。没有候选仍要看关键帧。
2. 制作标定时，每球写明初始轴、`turns` 和依据。分层工程写在 `hypotheses.json` 的 `axle`，双绳工程写在 `paired.json` 的 `tracks[k].axle`。裁切后重新绑定摘要、时钟与首帧方向。
3. 有标定时，校验并重建，用 [review](references/DIAGNOSTICS.md) 按球号检查 `axles[].mismatchedFrames` 和 `axles[].cupProjection`。逐段复核球槽入口与回股，注明未确认的分量与时段。

```text
node yoyo.mjs models --check
node yoyo.mjs observe practice.mp4 scratch/run-example/frames --candidates -d 1A
```

需要初稿或已有匹配的标定时，执行 `node yoyo.mjs analyze practice.mp4 -d 1A -o scratch/run-example/motion.json`。当原片显示斜轴或转向而初稿未体现时，先完成分段标定与复核再交付。

默认按原片摘要和组别匹配标定，1A、4A 系绳端由首条绳路确定。无标定时 analyze 使用固定球轴，只能作为初稿。observe 的双杯候选不会自动写入动作。用 `--raw` 跳过标定，或用 `--calibration 标定目录` 试算独立标定，两者互斥。自动 1A、3A 主要判断直连、对侧食指搭绳和再搭轴。自动 2A 保留中指到本球的直连。这三组仅在片头片尾尝试识别收放，片中[连续回旋](references/DUAL.md#2a-连续回旋)要逐绳标定。自动 4A 从连续曝光估计持尾与搭轴，保持常态和零卷绕，按[离绳分析](references/OFFSTRING.md)复核自由端、抛接和卷绕。自动 5A 在配重与球之间估计接触并约束整绳，收放保持常态。配重误追、脱手和接回需按[5A 标定](references/FREEHAND.md)复核。

## 选择标定方式

- **双绳工程（2A、3A）**。按[双球分析](references/DUAL.md)复核 R10 → Y0、L10 → Y1，交叉时沿各自材料追踪。共享骨架和时间轴，逐绳标注搭脱与收放。用 `depthOrder` 记录两球前后，`interlocks` 记录穿套，`crossMounts` 配合各绳路线记录跨轴。核对 `interlockGaps` 和 `crossMountRuns`。用 `review --report` 配合 `--at` 同查原片与帧间，双绳报告没有逐线验收。
- **分层工程（1A、4A、5A）**。按下表保存观测、假设和约束。4A 球轴只作可选中间支点，绳尾松开时使用 [FREE](references/OFFSTRING.md)。配重另见[离手标定](references/FREEHAND.md)。

### 制作或修订分层标定

| 层 | 文件 | Agent 要回答的问题 |
| --- | --- | --- |
| 观测 | observations.json | 哪些像素看得清？标出绳芯、遮挡、球与配重，保留疑点 |
| 推断 | hypotheses.json | 怎样解释这些画面？共享时间线或路线键，每种搭线解释写一项 cases |
| 约束 | constraints.json | 采用什么尺度、材料长度、线位容差、留出集和直股约束？ |
| 求解 | motion.json | 由 analyze 生成可播放的 yoyo/3，另用 review 核对 |

只查一层结构用 `node yoyo.mjs calibration-schema --layer hypotheses`，按需替换为 observations、constraints 或 candidates。

1. 新片按[观测与双假设示例](references/CANDIDATES.md)先描线，再核对候选。已有工程用 inspect-calibration 读局部。观测行的 lines 是线名到像素折线的映射。改判接触时保留观测原件。
2. 按[时间线](references/TIMELINE.md)给每次经过命名。4A 绳尾在手指和自由点之间切换时用 `routes` 记录各段。共同部分只写一次，存疑区间在各 case 的 edits 中用 setTimeline、setSupport 或 setShape 表达。明确某条线的股归属时，在该 case 中用 assignments 引用线名与两个支点名。只在有遮挡依据时加 depthOrder。
3. 用 compile-calibration 将三个文件组装成目录，或直接使用已按固定文件名放好的目录。依次对每个假设运行 validate-calibration、analyze 和 review，三条命令使用同一 `--hypothesis 名称`，每版输出独立。compare-reviews 比较修改区间与边界的 edgeWindow，股归属改变时只看整绳误差。复核搭脱、余量和穿指后再决定 selected。

## 分清系绳、搭绳和擦过

从绳头逐股追到末端。4A 单独核对球槽是否搭上和末端是否仍在指面。固定系绳时只有开头的 R10 或 L10 是系绳端，配重从 CW 起绳。其余手指接触都要绕指面，包括同一根系绳指上的回股。先跟踪绳在遮挡两侧的出线口和转折，再判断哪一指托起了哪一股。只有投影交叉时保留自由绳段。

双绳把中间手指支点写入各自的 `routes[].nodes`。分层工程在 timeline 的 visits、pickup 或 slide 的 `ref` 中为每次搭线写 [support](references/CALIBRATION.md#指面标注)，用 `joint` 与 `along` 定位，`side` 指定绳经过的指面，`evidence` 写可见依据。看不清绕行侧用 `auto`，看不清是否搭线则分别试算并注明疑点。脱绳后移除该支点。由求解器生成接触坐标和绕行弧，勿把关节中心直接填进动作文件。

发现绳从指下突然翻到指上时，先查搭指前的自由股、首次折角、持续接触和脱指。能确认从下方接入时写 `side: "down"` 并说明依据。用 `diagnose` 的 `supportTurns` 筛查持续指面转动，抽查 `player[].supportOffsets`。对照标定节点、求解点与实际绘制绳，分别判断提前搭指、支点翻转和插值偏移。没有穿指也可能绕错一侧。

## 绕腕、绕头、过肘与腿下穿绳

1. 先定位用户给出的秒数。用 `--at` 保留小数时刻，查看前后两帧和整段进入、保持、退出动作。原片只描可见绳芯，标清两侧出线、肘外缘折返及所属绳股。关闭镜像，以骨架侧和画面侧分别说明方向。
2. 双绳工程在 `tracks[k].bodyWraps` 中标记[腕部绕行](references/DUAL.md#双绳绕腕)，将名称按材料顺序放入同轨迹的 `routes[].nodes`。逐绳复核入线、出线、被绕手侧和包角。分层工程读[时间线](references/TIMELINE.md)的 timeline 和 guides 窗口。只有像素点或球的前后关系时，检查是否漏标了身体绕行。后颈、肘部和大腿绕行在分层工程的 hypotheses.json 声明 [bodyWraps](references/CALIBRATION.md#身体绕行)，用 shape 的 via 指定绳股。绕颈核对进入侧和越顶高度，过肘核对手臂侧与入线方向。腿下穿绳时按 `legLifts` 复核抬腿和落脚，再看绳从哪侧进入及抽出。遮挡处注明推断依据，不能用增大绳长或放宽误差代替核对。
3. 分开核对走向与穿插。背面观察后颈连续性，侧面复核胸肩、过肘和腿下深度。检查绳经过腰臀和双腿时的最小净距，尤其是转身和落脚阶段。对照源帧、帧间绳路及球槽补偿后的绘制路径。走向不符时查绕行标注，接触处净距为负时查姿态和几何约束，仅绘制路径异常时查球槽补偿。[诊断字段与示例](references/DIAGNOSTICS.md#身体绕行)给出判断依据。交付时分别说明几何结果和原片可见程度。
4. 手从腿下接绳或经过腰臀时，在源帧和 `--at` 采样里分左右检查手、前臂与下半身的净距。结合原片区分贴靠和穿插，单独记录姿态疑点。

## 先判断直股，再分配绳长

1. 先核对球、手和配重的位置与置信度。高速段回看前后独立曝光，遮挡估计写 0。保持原片坐标，避免用绳长补偿错跟。
2. 双绳按轨迹填写局部 `guides` 和共享穿套点。本球经手指折返本球时，按[绕指双股](references/DUAL.md#绕指双股)填写各自的 `fingerReturns`。分层工程在 `observations[].lines` 分开画各条可见绳芯。沿材料顺序识别相邻支点。清楚的直股可用 [straightSpans](references/CALIBRATION.md#直股和配对) 指定。真实翻圈保留弧顶和两侧导向点，重合股保持各自的经过顺序。局部可见标为 partial。
3. 各组默认按画面求解，标定可指定模式。已知总长时用 `--cord-length 0.95`，2A、3A 可按右、左给两个值。用 `summarize` 查看 `cordLengthsM`、`maxUnresolvedM`，再用 `inspect --fields balls,strings,wound,unresolved` 定位余量大的帧。逐股复核漏边、摄像尺度、支点和深度，不把未知余量填成卷绕量。
4. 怀疑直线被拉弯时，保持原片、标定和整绳长度相同，分别加 `--length-mode adaptive` 与 `--length-mode fixed` 输出到不同文件。按[诊断说明](references/DIAGNOSTICS.md)比较同股线位、帧间、球槽和真实松圈。使用过的标线只能说明拟合程度。

## 读取与修订

```text
node yoyo.mjs validate scratch/run-example/motion.json
node yoyo.mjs summarize scratch/run-example/motion.json --geometry
node yoyo.mjs inspect scratch/run-example/motion.json --frames 40:55 --fields balls,fingers,phase
node yoyo.mjs inspect scratch/run-example/motion.json --time 1.5:2.0 --fields L,R,axes
```

范围包含两端，帧号从 0 开始。摘要的 `segments` 按接触顺序、指面标注和收放状态分段。看 `orderedRefs` 追踪每一股，查同序的 `supports` 确认各绳的指节、位置与绕行侧。`--geometry` 增加源帧检查。用 `inspect --fields fingers` 查看接触坐标、相对指骨的偏移和穿透明细，必要时加 `strings` 展开全部折点。

- **修订标定**。按[时间线](references/TIMELINE.md)读取目标假设的局部窗口，预览补丁后另存工程。用新目录重新分析和复核。原片补描只改[观测表](references/CANDIDATES.md)，再核对引用和摘要。
- **只改已有动作的步骤文字**。对 motion.json 使用 [updateStep](references/PATCHES.md)，校验并核对动作的 frames 保持不变。要让下次求解也采用新文案，另行修订假设中的步骤。

## 验收和交付

校验最终文件。对照 `issues.penetrationFrames`、`issues.handShellCollisions`、`issues.armCollisions` 和 `issues.lowerBodyCollisions`，对回旋换向、搭脱、回股和高速遮挡区间按[诊断说明](references/DIAGNOSTICS.md)检查帧间与实际绘制绳。近手或绕腕时，即使采样点无碰撞，也要查看 `ballSurface.handSweepReview` 和 `ballSurface.fingerSweepReview`，加密采样核对换侧是否连续。分绳核对[掌面与手腕](references/DIAGNOSTICS.md#掌面与手腕)的源帧、帧间和实际绘制路径。涉及跨腿时，结合原片核对绳股经过腿前、鞋底和腿后的先后顺序与绕行方向。查看 `subframes.handLowerBodyReviewSeconds` 和源帧手、前臂净距，复核只在两帧之间发生的穿插。分别报告结构、几何及线位覆盖，列出原片证据、不确定区间、修订范围和未检查项。按实际出现的出球、回旋换向、搭脱、换层或回收划分教学步骤，注明手指、绳股与球槽的配合。给出文件位置、组别、时长、帧数和步骤摘要。没有原片时明确无法验证真实轨迹。

复核时关闭「镜像」，用正面视角对照原片。镜像仅改变模型及其接触提示，原片、步骤文字、导出文件和诊断坐标始终保持原方向，无须另存镜像回放。

按用户指定位置交付，否则放入独立的 `replays/<片名>/<版本>/`。仅用户要求导入时创建记录。确认原记录有预览且时间轴一致才使用 original 参数。核对新 ID 和视频标志，可用 `/?clip=新ID&t=秒数&view=hands` 定位。
