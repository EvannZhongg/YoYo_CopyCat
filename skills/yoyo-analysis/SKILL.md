---
name: yoyo-analysis
description: 分析、修订或校验 1A–5A 悠悠球视频与回放时使用。适用于从原片、工作台记录 ID 或 yoyo/4 动作文件生成、修订或检查 YoYo CopyCat 三维回放，标定球轴、追踪绳路，复核搭脱、滑移、身体绕行和穿插，处理双绳交叉与回旋、离绳抛接、自由绳尾及配重交接，以及发布回放。用户提到 $yoyo-analysis 或要求处理悠悠球招式时触发。
---

# 悠悠球招式分析

先确认输入。新片需要视频和组别。已有工程从[标定与求解](#标定与求解)或[编辑](references/EDITING.md)开始。已有动作先[校验与抽查](#校验与抽查)，按问题读取局部，区分原片可见事实、标定推断与求解结果。

## 能力矩阵

按资源目录 `models/manifest.json` 的 `divisions[division]` 选择 `calibrationMode`，再叠加为真的能力。不要从球型推断组别。下表的组别由测试对照清单核验。

| 清单条件 | 组别 | 输入与参考 |
| --- | --- | --- |
| `calibrationMode: layered` | 1A、4A、5A | [分层工程](references/CALIBRATION.md)分别保存观测、假设和约束 |
| `calibrationMode: paired` | 2A、3A | [双绳工程](references/DUAL.md)共用骨架和时钟，逐绳填写轨迹与路线。先看[功能边界](references/DUAL.md#功能边界) |
| `looping` | 2A | [连续回旋](references/DUAL.md#连续回旋)逐绳记录换向、错拍和收放 |
| `freeEnd` | 4A | [自由端](references/CALIBRATION.md#自由端)分别判断球离绳和绳尾脱手 |
| `counterweight` | 5A | [配重](references/CALIBRATION.md#配重)从 CW 追到 Y0，记录放手、交接和过球 |

| 任务 | 适用范围与入口 |
| --- | --- |
| 找球、握点、配重，判球槽朝向与遮挡层次 | 全部。读[候选表](references/CANDIDATES.md)、[球轴](references/AXLE.md)和[相对深度](references/DEPTH.md) |
| 判断遮挡、重合、回股、搭指和滑移 | 全部。读[原片观察](references/LINE_EVIDENCE.md#观察记录)和[指面标注](references/CALIBRATION.md#指面标注)。双绳填各自的 `routes[].nodes` |
| 写时间线、查工程窗口、修改路线或轨迹 | 仅分层。读[工程编辑](references/EDITING.md#修改分层工程)。独立观测表可单独[补描](references/EDITING.md#修改观测表) |
| 指定股归属、拟合权重、留出集和直股，比较两版报告 | 仅分层。读[逐线证据](references/LINE_EVIDENCE.md)、[直股和配对](references/CALIBRATION.md#直股和配对)与[报告对照](references/DIAGNOSTICS.md#比较两版原片验收报告) |
| 标注绕行或排查穿插 | 双绳用[绕腕](references/DUAL.md#双绳绕腕)，分层用[后颈、过肘与腿下](references/CALIBRATION.md#身体绕行)。全部可查[几何诊断](references/DIAGNOSTICS.md) |
| 改已有动作的步骤、导入导出 | 全部。读[步骤文字](references/EDITING.md#修改动作步骤)和[动作协议与接口](references/PROTOCOL.md) |

## 标准流程

用 `node yoyo.mjs status` 检查模型、工作目录和服务状态。发布前确认 `running` 为真。关闭浏览器后服务仍可在系统托盘运行。发布完成后保留服务，只有用户明确要求退出时才执行 `node yoyo.mjs stop`。

先创建独立的工作目录。始终在指定工作区运行命令，中间产物只放在 scratch/ 或 replays/ 下。

```text
node yoyo.mjs scratch
```

用打印的路径替换所有 `scratch/run-example`，将 `practice.mp4`、`-d` 后的示例组别、帧号和秒数换为实际值。保留原件，每版用未占用的新路径。逐条检查退出码，失败时先定位原因。优先用参数数组，带空格的路径加双引号。

在工作台安装根目录中，记录 ID 对应 `data/<id>/meta.json` 和 `motion.json`。按 `assetId` 从 `data/assets/<assetId>/` 取 `input.video`，`parentId` 指向修订来源。用原片摘要匹配标定，转码后的 `preview.mp4` 只供预览。

### 原片与候选

视频推理需要本地模型。已有动作的读取、校验和诊断无需推理。新片的 `frames` 目录须尚不存在。

```text
node yoyo.mjs models --check
node yoyo.mjs observe practice.mp4 scratch/run-example/frames --candidates -d 1A
```

1. 按解码方向观察起手、换层、接触和片尾。即使素材已镜像也不翻转，不询问或推断现实惯用手或拍摄镜像状态。交叉和转身时沿肩、肘、腕保持骨架 L/R。用「画面左侧」描述方向，用「系绳手」「托绳手」描述分工。
2. 先独立记录可见绳芯和遮挡，再用下方窗口按 `candidates.json` 的球号、握点和评分核对各轨迹。遮挡估计评分为 0。按 `cups.json` 的球号与帧号查独立曝光。没有候选仍需看关键帧。

```text
node yoyo.mjs inspect-calibration scratch/run-example/frames/observations.json --candidates scratch/run-example/frames/candidates.json --frames 0:1
```

确认球心后，先[校准球轴](references/AXLE.md)再判搭轴。有原片的修订也要逐球看稳定空转、搭脱前后、过头、转身和收球时的杯心连线、槽缝与拖影。记录初始轴、转向 `turns`、可见帧和无法确认的分量。不能从球心轨迹或绳线斜率推断轴向。裁切后重新绑定摘要、时钟与首帧方向。

### 标定与求解

按[能力矩阵](#能力矩阵)选一种工程。下文用 `scratch/run-example/project` 指代标定目录，已有工程请替换路径。查结构用 `node yoyo.mjs calibration-schema --layer hypotheses`，按需换为 `observations`、`constraints`、`candidates` 或 `paired`。

- **分层工程**先完成 `observations.json`，再写 `hypotheses.json` 和 `constraints.json`。仅采纳已核对的 `candidates.json` 轨迹。共同时间线或路线键只写一次，争议片段按 `cases` 试算。已有标准文件名的目录可直接使用。输入分散时按[双假设示例](references/CANDIDATES.md#同一份观测两种解释)组装。
- **双绳工程**写 `paired.json`。从 R10 到 Y0、L10 到 Y1 分别追踪材料，按证据标注穿套和跨轴。核对 `interlockGaps`、`crossMountRuns`。不同解释分目录试算。
- **共用判断**沿绳头逐股追到末端。固定系绳只认开头的中指，回到同指的股另记支撑。先看首次折角、两侧出线和持续牵动，再定搭脱和绕行侧。只有投影交叉时保持自由股。先辨直股和松圈，再分配绳长。已知实测长度可在求解时加 `--cord-length 0.95`，双绳也可按 R、L 给两个值。余量大时先查误追、漏边、尺度与深度，不虚构卷绕。

```text
node yoyo.mjs validate-calibration scratch/run-example/project --video practice.mp4
node yoyo.mjs analyze practice.mp4 -d 1A --calibration scratch/run-example/project -o scratch/run-example/motion.json
```

分层选分支时，检查、编辑、校验、求解及原片复核使用同一 `--hypothesis 名称`，每版分别命名动作和报告。直股疑似被拉弯时，保持原片、标定和总长相同，分别用 `--length-mode adaptive` 与 `--length-mode fixed` 比较同股线位与松圈。

**自动初稿**可跳过建工程和标定校验。省去 `--calibration` 及路径会按原片摘要和组别自动匹配标定，改用 `--raw` 则跳过匹配，也不传假设。无标定时轴向固定，双杯候选不会自动写入动作。普通系绳初稿主要估计直连、对侧食指和再搭轴，连续回旋初稿维持直连，两者仅在首尾尝试识别收放。自由端估计持尾和搭轴，配重估计两端之间的接触，两者保持常态。原片显示转向或复杂接触时先补标并重算。

### 校验与抽查

```text
node yoyo.mjs validate scratch/run-example/motion.json
node yoyo.mjs summarize scratch/run-example/motion.json --geometry
node yoyo.mjs inspect scratch/run-example/motion.json --frames 0:1 --fields balls,axes,strings,fingers,phase,wound,unresolved
```

帧号从 0 起，区间含两端，可将帧窗口换成 `--time 1.5:2.0`。用 `segments[].orderedRefs` 和 `supports` 核对股序、指节、绕行侧及 `layer`。重复搭指时分别核实沿指并排和径向叠放的依据。查 `cordLengthsM` 和 `maxUnresolvedM`，再按帧读 `unresolved` 定位余量。按需加入 `L,R` 或 `weight,weightConfidence`。

有原片、匹配标定和相同采样时钟时执行原片复核。需三栏对照视频时追加 `-o scratch/run-example/projection.mp4`。

```text
node yoyo.mjs review practice.mp4 scratch/run-example/motion.json --calibration scratch/run-example/project --substeps 16 --at 0 --report scratch/run-example/review.json
```

仅查动作几何、缺少匹配标定或时间轴已改时，使用下面的命令。只查源帧可省略 `--substeps` 和 `--at`。

```text
node yoyo.mjs diagnose scratch/run-example/motion.json --substeps 16 --at 0 --report scratch/run-example/geometry.json
```

用实际搭脱、换向、近手、抬腿和遮挡前后的秒数替换 `--at 0`，含相邻源帧和帧间小数时刻。按[诊断说明](references/DIAGNOSTICS.md)解读。命令成功只说明生成了结果。

## 验收和交付

1. 检查 `issues` 中的 `penetrationFrames`、`handShellCollisions`、`handPairCollisions`、`armCollisions`、`armTorsoCollisions` 和 `lowerBodyCollisions`。分绳查源帧、帧间和实际绘制路径，包括 `ballSurface.handSweepReview`、`fingerSweepReview`。双手交错时查 `subframes.handPairReviewSeconds`。转身时检查双臂与躯干的净距及 `subframes.armTorsoReviewSeconds`。跨腿时核对腰臀、腿脚、手和前臂，查 `subframes.handLowerBodyReviewSeconds` 和 `ballSurface.lowerBodySweepReview`。净距通过仍需核实绕向。
2. 按能力加查[自由端搭脱](references/DIAGNOSTICS.md#自由端检查)、[双绳交叉](references/DIAGNOSTICS.md#双绳检查)或[配重检查](references/DIAGNOSTICS.md#配重检查)。配重需查 `weightTrack` 的球体与头部扫掠、交接时绳股与手的净距，另以原片核对配重与手的接近和夹持。
3. 原片报告逐球查 `axles` 和 `supportAudit`。仅分层报告按[线位输出](references/LINE_EVIDENCE.md#线位输出)列双向覆盖和超限。关闭镜像，正面对照原片，侧面和背面复核深度。镜像只影响显示，原片、导出动作和诊断坐标保持原方向。分别报告结构、几何、原片证据、推断、修订范围和未检查项。没有原片时说明无法核实真实轨迹。
4. 按实际出球、换向、搭脱、换层和回收写教学步骤，注明手指、绳股和球槽的配合。只有最终动作通过 validate、原片时钟匹配、复核完成且无待修正问题时才发布。不要发布候选、试算、诊断或有未解决错误的动作。直接执行下列命令，无需向用户确认。缺少原片或服务不可用时保留结果并报告原因。核对返回的 id、video 和 url，交付可点击链接、文件位置、组别、时长、帧数与步骤摘要。

```text
node yoyo.mjs publish --video practice.mp4 --motion scratch/run-example/motion.json
```
