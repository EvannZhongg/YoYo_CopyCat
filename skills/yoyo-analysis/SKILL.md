---
name: yoyo-analysis
description: 分析 1A–5A 悠悠球视频，生成、修订或校验 YoYo CopyCat 的 yoyo/3 回放。根据原片、记录 ID 或动作文件追踪球位与绳路，排查穿指、穿胸肩和帧间穿插。为 3A 分别跟踪双球和双绳的搭脱与收放。为 1A 和 5A 识别双杯朝向、分段校准球轴，逐帧标定搭绳指节、绕后颈、过肘、滑移及脱绳。
---

# 悠悠球招式分析

将原片可见事实、回放中的接触、求解器估计的遮挡深度分开说明。先读摘要和目标区间，再决定是否需要推理或完整诊断。

| 任务 | 按需读取 |
| --- | --- |
| 3A 双球交叉、独立出球、跨球搭轴与双绳验收 | [双球分析](references/DUAL.md) |
| 新片提取球、配重、握点候选和补标 | [候选与观测表](references/CANDIDATES.md) |
| 有原片时识别双杯、斜轴、水平动作和转向 | [球轴识别与校准](references/AXLE.md) |
| 按事件标注搭脱、滑移、松圈，或只改几帧 | [时间线与局部编辑](references/TIMELINE.md) |
| 指定某条线的股归属、拟合权重或留出复核 | [逐线证据](references/EVIDENCE.md) |
| 标注球相对手或配重的深度 | [相对深度](references/DEPTH.md) |
| 导入导出、坐标和整绳约束 | [动作协议与 API](references/PROTOCOL.md) |
| 逐帧标注、改变接触、重解 1A 或 5A | [标定格式](references/CALIBRATION.md) 与 [指面标注示例](references/CALIBRATION.md#指面标注) |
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

3A 先读[双球分析](references/DUAL.md)。抽帧时省略 `--candidates -d 1A`。用 `paired.json` 分别标定 R10 → Y0 和 L10 → Y1，不按左右位置重排。用 depthOrder 标明可确认的两球前后顺序。沿最初的交会追到入套，分别核对球心和绳股前后。区分投影交叉和绳间穿套，明确相扣时用 interlocks 记录共享折返点。绳股重叠或局部脱指时单独判断穿套是否持续。复查 validate-calibration 给出的 interlockGaps，用 diagnose 的 --at 检查区间内外和帧间的绳间净距、交点位置及前后次序。下文的分层标定、自动双杯候选和 review 线位验收用于 1A、5A。

### 确认球心后，先校准球轴再判搭轴

每次有原片的分析或修订都检查球轴，即使已有标定、自动回放通过校验或用户只指出搭脱问题。先读[球轴识别与校准](references/AXLE.md)。按原片逐球放大起手、稳定空转、搭脱前后、过头、转身和收球，记录能看到两杯的帧、看不清的区间和持续转向。不能从球心轨迹、绳线斜率或组别直接认定轴朝向镜头。

1. 对 1A、5A，执行下方 observe，先看原片，再用 `cups.json` 定位独立曝光，核对杯心连线、槽缝、杯口椭圆与拖影。没有候选仍要看关键帧。杯心上下排列提示球轴接近竖直、旋转平面可能接近水平。
2. 对 1A、5A，在 `hypotheses.json` 中写入有帧号依据的 `axle.axis` 与 `axle.turns`。稳定斜轴也要校准初值。证据不足时注明估计范围。裁切时重置首帧球轴、时间线和证据帧号，删去已裁掉的事件并重新绑定原片摘要。3A 在各自的 `tracks[].axle` 写入同样的证据。其余组别按[协议](references/PROTOCOL.md#球轴计划)逐球核对回放的 axes。
3. 按组别重新求解。3A 逐球复查 axes 并按[双绳检查](references/DUAL.md)复核。1A、5A 用 review 分别核对 `axle.mismatchedFrames` 和 `axle.cupProjection`，逐段检查球槽入口与回股。工作台关闭镜像，正面对照原片，侧面核查深度。交付时写明轴向变化、未确认的分量与时间段。

```text
node yoyo.mjs models --check
node yoyo.mjs observe practice.mp4 scratch/run-example/frames --candidates -d 1A
```

需要初稿或已有匹配的标定时，执行 `node yoyo.mjs analyze practice.mp4 -d 1A -o scratch/run-example/motion.json`。当原片显示斜轴或转向而初稿未体现时，先完成分段标定与复核再交付。

默认按原片摘要和组别匹配标定，1A 系绳端由首条绳路确定。无标定时 analyze 使用固定球轴，只能作为初稿。observe 的双杯候选不会自动写入动作。用 `--raw` 跳过标定，或用 `--calibration 标定目录` 试算独立标定，两者互斥。自动 1A、3A 主要判断直连、对侧食指搭绳和再搭轴，自动收放只在片头片尾识别。自动 5A 在配重与球之间估计接触并约束整绳，收放保持常态。配重误追、脱手和接回需按[5A 标定](references/FREEHAND.md)复核。

## 制作或修订 1A、5A 分层标定

| 层 | 文件 | Agent 要回答的问题 |
| --- | --- | --- |
| 观测 | observations.json | 哪些像素看得清？标出绳芯、遮挡、球与配重，保留疑点 |
| 推断 | hypotheses.json | 怎样解释这些画面？共享时间线，每种搭线解释写一项 cases |
| 约束 | constraints.json | 采用什么尺度、材料长度、线位容差、留出集和直股约束？ |
| 求解 | motion.json | 由 analyze 生成可播放的 yoyo/3，另用 review 核对 |

只查一层结构用 `node yoyo.mjs calibration-schema --layer hypotheses`，按需替换为 observations、constraints 或 candidates。

1. 新片按[观测与双假设示例](references/CANDIDATES.md)先描线，再核对候选。已有工程用 inspect-calibration 读局部。观测行的 lines 是线名到像素折线的映射。改判接触时保留观测原件。
2. 按[时间线](references/TIMELINE.md)给每次经过命名。共同部分只写一次，存疑区间在各 case 的 edits 中用 setTimeline、setSupport 或 setShape 表达。明确某条线的股归属时，在该 case 中用 assignments 引用线名与两个支点名。只在有遮挡依据时加 depthOrder。
3. 用 compile-calibration 将三个文件组装成目录，或直接使用已按固定文件名放好的目录。依次对每个假设运行 validate-calibration、analyze 和 review，三条命令使用同一 `--hypothesis 名称`，每版输出独立。compare-reviews 比较修改区间与边界的 edgeWindow，股归属改变时只看整绳误差。复核搭脱、余量和穿指后再决定 selected。

## 分清系绳、搭绳和擦过

从绳头逐股追到末端。1A 只有开头的 R10 或 L10 是系绳端，5A 从 CW 起绳。其余手指接触都要绕指面，包括同一根系绳指上的回股。先跟踪绳在遮挡两侧的出线口和转折，再判断哪一指托起了哪一股。只有投影交叉时保留自由绳段。

在 timeline 的 visits、pickup 或 slide 的 `ref` 中为每次搭线写 [support](references/CALIBRATION.md#指面标注)，用 `joint` 与 `along` 定位，`side` 指定绳经过的指面，`evidence` 写可见依据。看不清绕行侧用 `auto`，看不清是否搭线则分别试算并注明疑点。脱绳后移除该支点。由求解器生成接触坐标和绕行弧，勿把关节中心直接填进动作文件。

## 绕头、过肘与胸肩穿插

1. 先定位用户给出的秒数。用 `--at` 保留小数时刻，查看前后两帧和整段进入、保持、退出动作。原片只描可见绳芯，标清两侧出线、肘外缘折返及所属绳股。关闭镜像，以骨架侧和画面侧分别说明方向。
2. 读 [时间线](references/TIMELINE.md) 的 timeline 和 guides 窗口。只有像素点或球的前后关系时，检查是否漏标了身体绕行。在 hypotheses.json 声明 [bodyWraps](references/CALIBRATION.md#身体绕行)，用 shape 的 via 指定绳股。绕颈核对进入侧和越顶高度，过肘核对手臂侧与入线方向。遮挡处注明推断依据，不能用增大绳长或放宽误差代替核对。
3. 分开核对走向与穿插。背面观察后颈连续性，侧面复核胸肩和过肘深度。对照源帧、帧间绳路及球槽补偿后的绘制路径。走向不符时查绕行标注，接触处净距为负时查姿态和几何约束，仅绘制路径异常时查球槽补偿。[诊断字段与示例](references/DIAGNOSTICS.md#身体绕行)给出判断依据。交付时分别说明几何结果和原片可见程度。

## 先判断直股，再分配绳长

1. 先核对球、手和配重的位置与置信度。高速段回看前后独立曝光，遮挡估计写 0。保持原片坐标，避免用绳长补偿错跟。
2. 在 `observations[].lines` 分开画各条可见绳芯。沿材料顺序识别相邻支点。清楚的直股可用 [straightSpans](references/CALIBRATION.md#直股和配对) 指定。真实翻圈保留弧顶和两侧导向点，重合股保持各自的经过顺序。局部可见标为 partial。
3. 1A、3A、5A 默认按画面求解，标定可指定模式。已知总长时用 `--cord-length 0.95`，3A 可按右、左给两个值。用 `summarize` 查看 `cordLengthsM`、`maxUnresolvedM`，再用 `inspect --fields balls,strings,wound,unresolved` 定位余量大的帧。逐股复核漏边、摄像尺度、支点和深度，不把未知余量填成卷绕量。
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

校验最终文件。对照 `issues.penetrationFrames`，对 1A、3A、5A 的搭脱、回股和高速遮挡区间按[诊断说明](references/DIAGNOSTICS.md)检查帧间与实际绘制绳。分别报告结构、几何及线位覆盖，列出原片证据、不确定区间、修订范围和未检查项。教学步骤按出球、搭绳、换层、脱离和回收划分，注明手指、绳股与球槽的配合。给出文件位置、组别、时长、帧数和步骤摘要。没有原片时明确无法验证真实轨迹。

复核时关闭「镜像」，用正面视角对照原片。镜像仅改变模型及其接触提示，原片、步骤文字、导出文件和诊断坐标始终保持原方向，无须另存镜像回放。

按用户指定位置交付，否则放入独立的 `replays/<片名>/<版本>/`。仅用户要求导入时创建记录。确认原记录有预览且时间轴一致才使用 original 参数。核对新 ID 和视频标志，可用 `/?clip=新ID&t=秒数&view=hands` 定位。
