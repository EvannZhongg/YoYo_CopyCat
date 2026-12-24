# 开发与打包

在项目根目录准备 Node.js 22.12+、npm 和 uv。所有平台共用以下命令，首次运行自动创建 Python 3.12 环境。完整实拍测试另需模型权重，见[本地开发](../README.md#local-development)。

```text
node yoyo.mjs setup
node yoyo.mjs build
node yoyo.mjs models --check
node yoyo.mjs test
node yoyo.mjs start
```

模型权重不随仓库提交。下载 OpenMMLab 的 RTMW WholeBody 133（256×192）ONNX SDK 包保存为 `models/rtmw.zip`，或从 [Hugging Face 镜像](https://huggingface.co/CristianLazoQuispe/wholebodypose-weights/resolve/main/rtmpose/rtmw-dw-l-m_simcc-cocktail14_270e-256x192_20231122.onnx) 取 `end2end.onnx` 保存为 `models/end2end.onnx`；`node yoyo.mjs models --check` 会解压并核对 SHA-256。

```text
curl -L -o models/rtmw.zip https://download.openmmlab.com/mmpose/v1/projects/rtmw/onnx_sdk/rtmw-dw-l-m_simcc-cocktail14_270e-256x192_20231122.zip
```

源码默认在终端运行。用 `node yoyo.mjs start --tray` 测试托盘，`--no-browser` 可禁止自动打开浏览器。安装版默认启用托盘，无桌面环境用 `--no-tray`。用 `node yoyo.mjs status` 查看运行状态、托盘和地址，用 `node yoyo.mjs stop` 停止当前安装的服务。关闭网页不结束进程。

修改 `web/` 后重新构建并刷新页面。修改 Python 后重启本地服务。已保存的动作保留生成时的骨架和绳路，需要用原视频重新求解才会更新。实拍回归使用仓库中的原片、对应标定和发行回放。

## 项目结构

[yoyo.mjs](../yoyo.mjs) 负责环境准备、构建和参数转发。所有运行时子命令统一由 `yoyo.py` 解析和执行，包括 `review`、`quality`、`observe` 和 `diagnose`。用 `node yoyo.mjs --help` 查看命令，`node yoyo.mjs scratch` 创建独立输出目录。npm 的 start、build、test 和 package 共用该入口。

| 目录 | 职责 | 主要模块 |
| --- | --- | --- |
| [copycat/](../copycat/) | 动作协议、导入修订、视频资源、配置、更新和播放器采样 | `motion`、`editing`、`assets`、`runtime`、`updates`、`playback` |
| [copycat/analysis/](../copycat/analysis/) | 视频采样、姿态推理、候选、局部标注和标定重建 | `sampling`、`analyze`、`cups`、`draft`、`project`、`timeline`、`window`、`calibration_spec`、`calibration` |
| [copycat/rig/](../copycat/rig/) | 身体骨架、手臂逆运动学和手部姿态拟合 | `skeleton`、`hand` |
| [copycat/physics/](../copycat/physics/) | 球轴、绳路、动力学、可达性和碰撞约束 | `axle`、`cord`、`length`、`dynamics`、`reach`、`collision`、`armcord`、`torso`、`fingers`、`surface` |
| [copycat/checks/](../copycat/checks/) | 几何诊断、球壳和绳线检查、质量指标、原片回投 | `diagnostics`、`ballcheck`、`linecheck`、`straight`、`quality`、`review` |
| [web/](../web/) | 工作台、三维模型、播放器插值和渲染 | `main.js`、`scene.js`、`motion.js`、`cord.js`、`contact.js`、`groove.js` |
| [models/](../models/) | 推理权重和几何参数 | `manifest.json` 提供统一骨架、球型尺寸、配重和组别映射 |
| [calibrations/](../calibrations/) | 按原片摘要查找的标定目录 | 全组别共用的分层多绳工程 |
| `data/` | 本机回放和共享视频 | 每条记录保存 `motion.json`、`meta.json`，通过 `assetId` 关联 `assets/` 下的原片和预览 |

项目内统一使用 `copycat` 包导入，例如 `from copycat.analysis.analyze import analyze`。需要定位仓库中的资源时使用 `copycat.motion.ROOT`。源码入口把工作目录设为项目根目录，发行版 CLI 按调用方工作目录解析参数，外部文件可用绝对路径。

## 全景预览与视频导出

`web/main.js` 将动作交给 `expandMotion()` 和 `studio()`。全景页调用同一套姿态、绳路插值和网格绘制。`studio(..., {panorama:true})` 提供 `renderPanorama(w, h, viewpoint)`，在当前机位采集六个方位，再投影成覆盖 360° × 180° 的等距柱状画面。固定机位的画面中心默认朝向 −Z，+X 朝右，+Y 朝上。载入动作并调用 `show(t)` 后，用 `renderPanorama` 获取绘制好的 canvas。`viewpoint` 接受 `{position: [x, y, z], yaw, pitch}` 或 `{firstPerson: true, yaw, pitch}`。

运行 `node yoyo.mjs panorama-preview`，在终端显示的 Vite 地址后打开 `/panorama.html`，选择一个 `yoyo/4` 动作 JSON 并拖动时间轴。用 `/panorama.html?lang=en` 查看英文界面。全景页由源码开发服务提供。

```text
node yoyo.mjs panorama resources/examples/5A.json -o scratch/panorama.mp4
node yoyo.mjs panorama resources/examples/5A.json -o scratch/preview.mp4 --width 1280 --fps 30 --start 1 --end 2
node yoyo.mjs panorama resources/examples/3A.json -o scratch/3A-first-person.mp4 --first-person
```

`yoyo.py` 负责参数解析和动作校验。导出脚本用独立的本地 Vite 服务打开全景页，通过 Chrome 或 Edge 的无头 WebGL 渲染，并将逐帧画面送入项目自带的 FFmpeg。`--browser msedge` 可显式选择 Edge。默认输出 3840×1920、30 fps 的静音单目 H.264 MP4，像素格式为 `yuv420p`。`--width` 须为 4 的倍数以获得偶数的宽高，按 2:1 计算高度。`--viewpoint X Y Z` 用米设置机位，默认为 `[0, -0.2, 1.5]`。`--yaw` 用角度向右转动画面中心。导出逐帧采样，时刻为 `start + i/fps`，采样至 `end` 之前，新文件写入 `-o` 指定的路径。

`--first-person` 将机位放在双眼中点，左右朝向跟随重建的头部，保持横滚为零，画面中心默认从水平线向下看 45°。缺少有效面部点时使用随躯干拟合的头部位置和朝向。导出时隐藏头壳以免遮挡视线，并保留双手、躯干、球和绳。`--pitch` 可在 −90° 到 90° 之间设置中心视向的俯仰角，负值向下。固定机位的默认俯仰为 0°。

B 站帮助中心说明，全景视频采用等距柱状投影，画面中央为前方，左右边缘在后方相接。带 Spatial Media 元数据的 MP4 或 MOV 可被识别为全景视频，稿件编辑页可调整全景开关。导出器将所选俯仰直接渲染到画面中心，输出仍覆盖完整球面。投稿后可在播放器验证默认视向和全景模式。[B 站帮助中心](https://www.bilibili.com/blackboard/help.html#/?qid=297) · [全景播放指南](https://www.bilibili.com/video/BV1m14y1V7iZ/)

导出器写入两版球面元数据，以便投稿工具和本地播放器读取。[Spatial Media V1](https://github.com/google/spatial-media/blob/master/docs/spherical-video-rfc.md) · [Spatial Media V2](https://github.com/google/spatial-media/blob/master/docs/spherical-video-v2-rfc.md)

## Agent 标注与验证

### 共用的标定流程

[能力矩阵](../skills/yoyo-analysis/SKILL.md#能力矩阵)按 `models/manifest.json` 的 `divisions` 路由。[标准命令](../skills/yoyo-analysis/SKILL.md#标准流程)集中维护，参考页补充各格式的字段和专用操作。`test_skill_examples.py` 核对矩阵、文档链接和标定示例。

`observe --candidates` 按 manifest 的 `calibrationMode` 开放。`extract_pixels` 对独立曝光追踪，再还原采样时钟。`Candidates.tracks` 按零基球号保存 `ball` 和 `samples`，`weight` 单独保存配重。`checked_candidates` 核对摘要、时钟、球号、各轨迹帧数、握点和重复曝光。`inspect-calibration` 可按窗口读取候选。分层工程用 `takeCandidates` 选择已核对的估计，逐绳修订写入各自的 `tracks[k].ball`。

各组别经 `CalibrationPlan` 统一校验步骤、握点、深度时钟和相对顺序，逐球展开 `AxlePlan` 为帧号、球号索引的向量。`RopePlan` 逐绳检查端点、导向点、遮挡、接触顺序和收放。`resolve_depth` 先按每颗球的轮廓和 `behind` 标注计算骨架避让范围，再处理双球或配重约束。配重组将球心深度的 ±80 毫米窗口与骨架范围取交集，再结合 `depthOrder` 选择配重扫掠的前后侧。两端位置变化快，保留深度极值。指面拟合复用手部采样及避让半径，标定时只搜索握点调整，不再单帧移动配重和球心。`validate-calibration` 返回组别、原片摘要、帧数、帧率、球数及标定摘要，双绳另含穿套间隔和跨轴分段。

[双杯方向检测](../copycat/analysis/cups.py)由 observe 和 review 共用。前者按肩宽估计尺度，`cups.json` 以 `ball`、`frame` 标识各独立曝光的候选。后者按标定尺度和球心重测。`axles[k].cupProjection` 只检查可见的二维投影，`mismatchedFrames` 逐帧核对计划。`supportAudit` 按绳检查支点。所有组别均可回投逐线观测，并用 compare-reviews 对比两份报告。没有可双向验收的帧时，coverage.verificationStatus 为 unchecked。

### 双绳关系

[双绳标定流程](annotation-flow.md#双绳标定)使用同一份 Project Schema。CalibrationPlan 按 manifest 的 count 建立 RopePlan。每绳各自展开球轴、接触、几何、观测和收放，骨架、时钟与分支由整个工程共享。标定中的 `crossMounts` 声明持续跨轴的起止和证据。`motion.cross_mount_runs` 从每帧两条材料路径提取对方球轴支点，供标定与回放诊断共用。`CalibrationPlan` 检查声明和实际覆盖相等，拒绝区间内的空帧和相邻帧无共同跨轴绳的换股。`validate-calibration` 与 `diagnose` 返回 `crossMountRuns`，含首尾无跨轴的区间。该字段只描述对方球轴的访问。动作文件仍按原有 `strings` 编码，播放器按材料顺序配对共同球轴支点。

未标定时，`looping` 使 2A 保持从中指到本球的直连，球靠近另一只手时也不自动添加搭指或搭轴。双绳各自调用 `phase_schedule`，仅尝试识别片头出球和片尾回收。标定时由同一函数展开两组 `phases`，支持[连续回旋中的错拍收放](../skills/yoyo-analysis/references/DUAL.md#连续回旋)。

2A、3A 的 `tracks[k].bodyWraps` 还接受 [wrist 绕腕](../skills/yoyo-analysis/references/DUAL.md#双绳绕腕)。`WristWrap` 要求各关键帧的包角同号，绝对值大于零且小于一圈。`CalibrationPlan` 检查名称、时钟和展开后的节点数，并计算穿套点在展开后路线中的位置。`reconstruct_cords` 根据当前前臂姿态调用 `armcord.wrist_arc`，将路线中的名称替换为从入线到出线的三维折线。弧段计入本绳长度，动作文件沿用 `yoyo/4` 的 `strings`。

单绳和双绳标定共用 `ArmPose` 的手掌转角 `handYaw` 和肘部观测 `elbows`。腕弧采样段数和手臂避让半径由清单的 `rig.wristSegments`、`rig.armGuardRadii` 提供。播放器按材料顺序匹配垂直于同侧前臂的完整圆弧，在移动的前臂截面上插值入绳角、包角和半径，避免换位时将弧线拉成穿过手腕的弦。

每条轨迹可用 `fingerReturns` 标记本球绕指回股。`RopePlan` 按绳序检查首尾两次访问的球轴，`fit_return` 先预留两条短股的长度，再对前段调用 `fit_slack`，保留双绳导向点和穿套点。指面求解仍由 `surface.py` 完成。测试见 [双绳标定](../tests/test_paired_calibration.py)，覆盖双侧同时下压时的实际绘制间距。

播放器与离线采样共用 `groove.js`。`mountAt` 计算每绳各球的有向搭轴角及两绳共享球槽的程度。共享时两根绳分别使用球槽的轴向两侧，位移向杯缘逐渐减小，多圈的间隔在径向补偿。此分配是渲染估计，球心和协议绳长保持不变。`diagnose --substeps` 在 `ballSurface.pairs` 给出持续搭轴时的 `crossMountSamples`、`maxMountClearanceMm`、`worstMountAt`。用 `--at` 另查 `mountAnglesDeg` 和 `cordPair`。槽外的绳间碰撞仍需复核。

`reconstruct_cords` 用同一副骨架拟合两手，`resolve_depth` 将 `depthOrder` 的 Y0 相对 Y1 前后约束与球体扫过区域的避让距离合并。无投影重叠时仍保留指定的球心间距。连续重叠区间内排序一致，显式顺序优先于初始深度。逐绳的 `guideDepthMm` 在本球最终深度上定位开放回股，未标注的折点按投影弧长插值。按 case.interlocks 初始化正交的折返绳段。折返的所有采样点共享一个平移变量，通过两根绳的放出长度约束确定可达位置。详见[联合接触](rope-reconstruction.md#联合接触)。回放仍为 `yoyo/4` 的三维折线。浏览器和离线播放器都从成对绳弯的接近方向及距离识别折返段，在插值及球槽补偿时保护这些点。相扣刚形成或正在解除时，保留折点在插值绳路上的位置。按画面重采样从中指引出的绳股时，先对齐两帧中离开系绳点的第一条自由边，再合并后续采样点。双绳 `validate-calibration` 从 `CalibrationPlan.interlocks` 汇总 `interlockGaps`，列出两段相扣之间所有穿套约束均为空的连续区间（零基帧号，含首尾）。这是复查提示，允许真实脱出后再次入套。用 `diagnose --substeps` 和 `--at` 覆盖这些区间及其边界，核对[双绳几何](finger-contact.md#如何复核)。

### 分层工程

[分层标注与实际试算](annotation-flow.md#分层标注)记录各层职责、仿真约束及两个假设的对照。省略 `--layer` 的 `calibration-schema` 与 `/api/calibration-schema` 提供同一份多绳 Project Schema。假设版本为 yoyo-calibration/2，补丁为 yoyo-patch/2。所有目录都经 `project.resolve` 核对摘要并编译所选 case。观测表的 balls 与 depth 的 ballZ 按球号排列。假设和约束分别存储等长的 tracks 数组。每个轨迹补丁的 cord 指向目标下标，经过 id 只在一根绳内有效。case.assignments 在编辑后逐线解析 cord 和可选的 between。图像拟合、留出验收、直股检查与播放器投影使用对应轨迹的球心。对比报告同时记录各绳余量。

`CalibrationSpec` 校验编译结果，`TIED_ONLY` 集中列出配重不支持的轨迹字段。其中袖面锚点和绕臂转搭依赖 `hand`，配重没有这个固定侧别。单绳计划的 `guideDepthMm` 在 `traced` 内限于内部折点。非实测帧只可标当前路线末端 `FREE` 相对球心的毫米偏移。求解器在球体避让后、折点深度插值前应用该估计，绳长与身体避让仍可修正它。其他字段也受模型限制，不能从共用求解代码推断已支持。见[配重字段边界](../skills/yoyo-analysis/references/CALIBRATION.md#配重字段边界)。

1. [候选轨迹](../skills/yoyo-analysis/references/CANDIDATES.md)与自动分析共用 extract_pixels。observe 加 `--candidates -d 1A` 时独立存放逐帧估计和待标观测。inspect-calibration 对观测表按原始字节、对标定目录按各层摘要和所选假设生成 baseSha256，支持查询观测表和标定目录。setObservations 允许逐段填表。compile-calibration 校验所选假设并将输入原样保存为新目录。仅采纳显式选中的候选轨迹，优先保留原片实测值，拒绝未审阅的 pending。
2. [时间线](../skills/yoyo-analysis/references/EDITING.md#修改分层工程)将 visits、events 和 shape 编译为有序路线。显式 ids 区分同指和同轴的多次经过，指面求解在连续命名的帧间沿用同一次经过的绕行先验。未命名的分段窗口给出局部编号。绳形以实际经过之间的自由点表示。arm 在松圈展开时保留袖面锚点，不参与直股编号。apply-patch 使用完整基准摘要并校验整批修改，`--preview` 返回变化的存储键。补丁中 setTimeline 全区间替换，setSupport 和 setShape 只改指定经过或股，setTracks 覆盖轨迹行。关键帧之间会重新插值。
3. depthOrder 将球与握点或配重的有据前后关系转成允许的深度范围，手部拟合完成后再次核实。编译器把 constraints.lines 和所选假设的 assignments 按帧号、线名合成内部 lineHints。只供复核的线不进入拟合。回放仍为 yoyo/4，不向播放器输出标注 id、证据或候选。
4. [验收对照](../skills/yoyo-analysis/references/DIAGNOSTICS.md#比较两版原片验收报告)将报告绑定到原片、采样轴、标定、观测和回放。compare-reviews 支持相同参考下的局部线位与整片几何比较。相邻帧的显示网格仍按播放器的接触匹配规则生成，指定股的源帧误差与播放器整绳误差分开报告。

[4A 离绳](../skills/yoyo-analysis/references/CALIBRATION.md#自由端)按 `freeEnd` 区分绳尾和球轴。自动路径用 `offstring_contacts` 从连续独立曝光估计托绳及搭轴，沿用常态和零卷绕。标定的 `RopePlan` 把末端手指计入接触变化，`FREE` 仅指向松开的绳尾。重建时绳尾深度先沿用最后一个支点。标定和自动路径共用整绳预算与指面求解。绘制时根据中间 Y0 访问处理球槽，离绳后保留独立的球心轨迹。

下列命令可查看结构和定向运行 Python 测试。提交前仍运行完整 `node yoyo.mjs test`，包含 JavaScript 契约。

默认同时运行最多四组测试，受可用逻辑核数限制。实拍标定与自动估计开场共用一个 Python 进程和模型会话。每组默认限时 600 秒，Python 超时时会打印线程堆栈，其他测试组继续运行。`-p` 接受 Python 文件名或模式。`--jobs 1` 可串行复现，`--durations` 会显示 Python 慢用例和最慢测试组。

```text
node yoyo.mjs test --jobs 2 --timeout 900 --durations
node yoyo.mjs calibration-schema --layer constraints
node yoyo.mjs timeline-schema
node yoyo.mjs patch-schema
node yoyo.mjs test -p test_skill_examples.py
node yoyo.mjs test -p test_project.py
node yoyo.mjs test -p test_timeline.py
node yoyo.mjs test -p test_candidates.py
node yoyo.mjs test -p test_line_evidence.py
node yoyo.mjs test -p test_depth_order.py
node yoyo.mjs test -p test_compare_reports.py
node yoyo.mjs test -p test_arm_anchor.py
node yoyo.mjs test -p test_skill_diagnose.py
```

## 绳路因子图

入口为 [cord.constrain](../copycat/physics/cord.py)。[FactorGraph](../copycat/physics/factors.py) 将每个可移动绳结点视为位置变量。固定端、已指定的经过顺序和已解算的指面支点由几何直接确定。重复的实测交点共享一列变量，锁定该交点会一起锁定所有经过。层号属于离散的标定假设，详见[同一根手指第二次搭线](finger-contact.md#同一根手指第二次搭线)。

图中圆形表示可动结点，方框表示因子，虚线连接本次迭代已经确定的输入。图中只展开中间帧的三个结点。每帧每根绳各有一个总长约束。

```mermaid
flowchart LR
    pixel(标线采样点) -.- image[线位]
    prev((前帧插值点)) --- time[惯性与重力]
    next((后帧插值点)) --- time
    shell(指骨或身体表面) -.- gap[净距]
    pins(固定端、球轴与叠层切弧) -.- length[放出绳长]
    image --- a((前一点))
    image --- b((当前点))
    time --- b
    gap --- b
    gap --- c((后一点))
    a --- bend[弯曲]
    b --- bend
    c --- bend
    length --- a
    length --- b
    length --- c
```

| 因子 | 连接的变量或已知量 |
| --- | --- |
| 线位与跟踪 | 观测点连接绳段两端，反向距离连接绳结点和最近标线。按股号限制匹配，留出线只参加复核 |
| 惯性与重力 | 当前结点和前后两帧相同材料距离处的插值位置。只对三帧都已放出的部分生效 |
| 弯曲、伸缩与折返 | 同股的连续三点、相邻两点或折弯两端，支点隔开弯曲约束 |
| 指骨、掌面与身体 | 最近点所在绳段的两个端点和碰撞面的法线。已离开的接触不产生吸引力 |
| 材料 | 同一帧同一根绳的全部可动结点。固定模式用等式，按画面模式只设上界 |

每次迭代以米为单位求位移 Δ。普通因子最小化加权平方误差，接触因子只惩罚不足的净距。设 A 为结点系数，r 为待修偏差，J 为接触法线方向的导数，b 为所缺间隙。局部目标为

```text
min  Σ wᵢ ‖Aᵢ Δ − rᵢ‖² + Σ λⱼ max(0, bⱼ − Jⱼ Δ)²
     L + ∇L · Δ = B    (fixed)
     L + ∇L · Δ ≤ B    (adaptive)
```

L 是当前折线的三维弧长，B 是扣除卷绕后的放出预算。求解器通过舒尔补将各轴耦合，活动集法同时求接触反力和绳长乘子。位移后重新测量真实弧长和线段净距。绳长守恒、接触顺序、层间距仍需通过最终校验。

[dynamics](../copycat/physics/dynamics.py) 先拟合标线并双向扫描，得到每帧的初值。窗口逐帧滑动，重叠处沿用上次结果，跟踪和伸缩先验始终取自初值。锁定点、实测交点、已指定绕臂方向的保护区间和转搭帧不参与窗口位移。以下情况会触发三帧联合求解。

- 两侧可调帧都有拟合标线，中间帧缺线。
- 自由点偏离时间预测至少 15 毫米。按画面模式允许未解释余量，材料距离配对可能有偏差，因此有拟合标线时不单凭该误差启动窗口。这些帧仍能参与相邻窗口。
- 可动绳段穿入身体、手掌或非支撑手指超过 1 毫米。

设前后时间间隔为 h、k，P、Q 按当前结点距绳头的三维弧长在前后帧插值。惯性因子约束三帧位移的组合 `Δx − (k P Δx前 + h Q Δx后) / (h + k)`。每次重算匹配时仅使用三帧共同放出的材料，按重力修正目标，超过 40 毫米的残差用 Huber 损失限制影响。窗口外的位移为零，跨边界的三帧残差仍计入目标。联合求解只调整画面平面内的自由点，沿用球槽投影规则。每帧独立施加等长或上限约束，不能跨帧调剂余量。

中间帧缺少拟合标线、三帧接触身份和次序相同且时间残差超过 40 毫米时，额外尝试由两侧预测的绳形，让等长的弯折有机会换到另一侧。候选与原解使用相同的线位、形状、净距和时间因子。短于 40 毫米的支点邻边还保留初始切线先验。投影后重新测量各帧弧长和整段净距，拒绝在自由点新增超过 90° 的折返。整窗代价下降且各帧预算合格才写回。后续指面重建可能插入新的绕行点，最终折角仍需复核。

分层标定的按画面模式在上述窗口之后调用 [transition](../copycat/physics/transition.py)。用有序接触身份定位唯一被拆分的自由股，脱指时反向处理。若自由帧比接触帧多出的未解释余量至少为两个支撑半径，先按持续端点位置和相对弦的历史速度外推，沿未施加新支点的预测路径采样 17 个时刻。能扫过目标截面时保留原解。这是离散估计，不能证明连续碰撞。

其余候选在自由侧最多调整四帧，第五帧固定以约束接缝。动态规划比较原绳路和圆滑折返候选。相邻帧的代价包括自由间隙和未解释余量各自差值的平方除以时间间隔，另计偏离原绳路和标线的代价。余量按各帧放出预算减去整条绳路长度计算，禁止超长。候选不移动锁定点、实测帧或支点，不修改标定的搭脱顺序。不能唯一定位的接触、缺少拟合线的帧和严格等长模式不生成新折返。最终指面投影、握点配准和碰撞修正仍可能改变长度，应检查导出的诊断。用 `node yoyo.mjs test -p test_transition.py` 复核。

已明确绕臂方向及转搭的区间由三维阶段选择出口。[armcord](../copycat/physics/armcord.py) 结合身体、手指、材料和播放器扫掠结果重新线性化。[surface](../copycat/physics/surface.py) 加入指面切弧后重建变量映射。两固定点之间无法绕开障碍时，先增加绕行点再求解。手势与球轨迹仍作为输入，拓扑、层号与握位候选在外层选择。

例如一条标线吸引两个绳结点靠近手指时，净距因子作用于同一对结点，绳长约束把位移分配到其余可动弯点。对已测量的交点，`cord.fit_trace` 只计算一次位置先验，材料长度仍计入每次经过。指面切线贴住手指后，其两端随切弧固定，避免后续改变入线方向。若连固定支点间的最短路径都超出预算，应复核标定的绳长、经过顺序和层号。

启用身体约束时，`surface.project` 只有在指骨净距、绳长和身体净距同时合格时才返回。即使初始绳长恰好等于预算，绳段中部仍可能穿过身体。回溯时比较实际绳长违约量与最大身体穿透深度的平方和，允许避让暂时产生小量绳长误差。按画面模式只计超长，无预算时只计身体穿透。每次调整后重新检查指骨，网格变化后重算接触位置。`register` 对最终输出的绳路再做一次身体净距检查，覆盖坐标舍入和绕臂转搭校正。

固定支点间的直线距离之和给出绳长下界。下界已超出预算和容差的候选可以直接排除。回溯时，若单独的绳长误差平方已达到当前总误差，就跳过该步的身体检查。其余候选按 `body_step_limits` 检查各结点相对上一次完整几何查询的位移。只有两端都在安全范围内的绳段才能复用接触结果。已进入接触范围的绳段只要移动就重查，网格增删或推离指面后也会重查。相关测试见 [test_surface.py](../tests/test_surface.py)。

运行 `node yoyo.mjs test -p test_factors.py` 可复核观测与惯性的权衡、单向接触、重复交点和实拍片段的局部叠层假设。

## 分析与回放

播放器在按画面插值时对各组共用 `web/contact.js` 的腕部、掌面和拇指根部避让。源帧保留导入坐标，帧间修正受接触点和材料长度限制。绕腕段额外保护前臂弧线。

- `analysis.analyze.candidates` 在 HSV 色相首尾搜索红球，用当前球型直径估计色块尺度，再检查色差与周围背景，减少肤色、印花和标志误检。各组共用同一候选筛选。
- 分层标定的 `adaptive` 模式下，`surface.register` 用 `fingers.hand_shell_penetrations` 比较候选握点，先比较最深穿透量，再比较线位。严格等长时局部调手可能将余量推到相邻绳股，仍按线位选择并独立诊断掌面。

- 解析接收原片和组别，各组均可选绳长模式与整绳米数。按解码画面保留方向，L/R 始终跟随骨架。单球自动追踪用片头有效球位与手部的距离、可见绳段估计起手位置，缺乏证据时参考初始手部高度。2A、3A 固定按 R、L 排列，5A 的第二个目标是配重。[5A 标定](../skills/yoyo-analysis/references/CALIBRATION.md#配重) 单独记录配重轨迹、深度和评分。1A 和 4A 标定由首条路线的 R10 或 L10 确定系绳端。
- 「镜像」对三维场景中的整个动作组做 X 轴反射。摄像机焦点和手指提示跟随反射，物理计算、关节引用、原片、步骤文字和导出数据保持原方向。

- 人体用固定骨长、双臂逆运动学和躯干避让。双耳、双眼与鼻尖共同确定头部朝向。默认是站姿，脚踝出画时依据膝盖估计站距，无法据此复原真实步法。
- 手部在同一个掌部坐标系内拟合 21 个点。食指到小指的指根保持固定间距，拇指单独对掌。求解器同时考虑关键点置信度、标定握点、指关节活动范围和邻帧姿态。未挂指近距优先移动自由绳段，再调整指关节。
- `surface.wrap` 对持续折返的指面接触保留入线与出线次序。在 `adaptive` 模式中，只要一侧的相邻接触保持不变，另一侧搭轴或脱轴时仍保留上一帧的切线次序。严格等长模式在相邻接触变化时保留两种候选绕向，以同时满足绳长与身体避让。详见[指面接触](finger-contact.md)。
- `armcord.hand_shell_gaps` 根据 `rig.handShell` 检查整段绳线与腕部、掌面和拇指根部的净距。`fingers.hand_shell_penetrations` 只豁免本绳系绳关节内的连续出线，按手侧和绳序报告最深穿透。各组的 `fitSurfaceLength` 按两端相邻边到掌面、腕部和拇指根部的净距限制球槽长度补偿，不依赖绕腕标记。各组共用 `ballcheck.sweep_review`，按相对弧长对齐相邻两次绘制的折点，在两条绳路与手姿的中间位置复用掌面和指骨检查。结果分别写入 `ballSurface.handSweepReview` 和 `ballSurface.fingerSweepReview`，按绳序、源帧区间和手侧或手指保留最深记录。穿入超过一个绳径时记录为换侧复核项，滑绳或快速绕行可能使中间位置偏离真实路径。用[掌面与手腕诊断](../skills/yoyo-analysis/references/DIAGNOSTICS.md#掌面与手腕)区分源帧、帧间中心线与球槽补偿后的实际绘制绳。
- `armcord.hand_lower_gaps(body, hand, side=side)` 和 `forearm_lower_gaps(body, side)` 分别检查手、前臂与下半身的净距。每行对应一个下半身碰撞体，每列对应一段手部或前臂几何，单位为米。指段按整段胶囊检查，掌壳和前臂按相邻截面的支撑面检查。尺寸与播放器共用 `rig.handShell`、`geometry.fingerRadiiMm`、`rig.forearmRadii` 和 `rig.limbShell`。后者的轮廓行依次为近端半径系数、远端半径系数、相对骨段中点的轴向位置（以骨长为单位）。诊断按左右侧输出源帧和指定时刻的毫米值，只供复核姿态。
- 求解器按从绳头量起的弧长配对粒子，双向扫描后在冲突处做三帧联合求解。按画面模式把放出长度用作上限，严格守恒模式要求等长。[直股诊断](rope-reconstruction.md)区分标注误差、求解形状和播放器插值。跳转或反向拖动不依赖上一张渲染画面。
- 左上角的长度按协议中心线计算。绘制时绳线绕过球壳、与轴承相切，优先用自由段里的松量补偿长度差。双球回放用绳色区分两条读数。空间或松量不足时仍会有残差。球面绕行、遮挡深度及绳结顺序属于估计。
- 头部用双耳中点处半径 121 毫米的球包住旋转后的头壳和耳部。球和 5A 配重按相邻帧的相对运动求投影最近点，重叠时沿镜头方向留出间隙。1A、4A、5A 标定求解把头部、颈部、胸壳、锁骨、肩头、双臂、腰臀、双腿和鞋放在同一次绳长投影中，按整条线段检查，固定挂点，并用播放器插值回查帧间。有限采样仍可能漏掉极短的穿插。
- 头、颈、肩、锁骨半径及胸壳旋转轮廓由 `manifest.rig` 提供。胸壳的分离面包围整个椭圆截面，取每段两个端点对同一平面的较小净距，再选分离最远的平面。该保守值在长弦、腰部凹陷及锁骨端部可能低估间隙。球槽绘制补偿沿用同一组分离面，限制每个端点的可移动距离。
- `armcord.body_gaps` 把腰臀、双腿和鞋归入 `LOWER_BODY`，与胸肩 `TORSO` 分开报告。腰部、骨盆和鞋用随姿态旋转的椭球，大腿和小腿沿骨轴分段包围，尺寸取自 `manifest.rig`。所有组别均可检查源帧、帧间和实际绘制绳。`lowerBodyFailedSeconds` 分别记录帧间中心线和实际绘制绳出现负净距的采样秒数。`ballSurface.lowerBodySweepReview` 在相邻绘制绳的弧长对应点与身体姿态的中间位置检查整段绳，按绳序、源帧区间和下半身部位保留最深项，沿用掌面换侧的一个绳径阈值。手与前臂按骨架侧独立复核，`subframes.handLowerBodyReviewSeconds` 每个负净距时刻只记录一次。
- 单绳分层标定的 `bodyWraps` 按材料顺序展开为随姿态移动的三维弧线。投影时允许沿表面滑动。回放仍使用 yoyo/4 的点列和原有手指接触，不添加虚拟手指。可选的 `legLifts` 由 `rig.skeleton.lift_leg` 混合站姿和抬腿姿态，`armcord.thigh_arc` 根据髋膝轴和清单的 `rig.thighRadii` 构造大腿下方的半圆。核对绕行方向时结合后颈交点和[绘制路径诊断](../skills/yoyo-analysis/references/DIAGNOSTICS.md#身体绕行)。

### 姿态与绳路的联调

持续绕指时，同时检查穿透和两股的绕行方向。单绳标定求解会先为折返弧预留空间，必要时调整同手未托绳的邻指。[绕指折返回归](../tests/test_finger_return.py)在两帧之间检查指面间隙、双股间距和球槽绘制路径。

分析时先按关节置信度补齐缺失观测，再做时间平滑。自动路径从双肩的水平投影和鼻尖相对肩中心的偏移估计转向。一段连续转身共用一个方向，缺少可靠面部线索时回退到正面。标定路径使用肩转角、握点和深度关键帧。自动估计难以区分连续整圈转身和原路转回。

肘点在满足上下臂骨长的圆上搜索，代价包括二维观测偏差、相对躯干的深度、躯干避让、掌向和相邻帧位移。前臂与掌向夹角超过 72° 时增加代价。求解后仍超过 76° 时，自动路径绕腕调整整手，标定路径绕握点调整，再求一次手腕和肘点。两个角度都是回放调参值。指位、可达性与避让冲突时，最终夹角可能更大。

`physics.torso.arm_torso_gap` 把上臂、前臂分别与随肩髋转动的胸壳切平面比较。上臂从肩球边缘开始计入避让，保护半径向肘部逐步展开，前臂从肘到腕使用清单的锥形包络。每段用同一个分离平面覆盖整段，返回两段中较小的保守净距。肩球和胸壳的正常连接不算穿插。

`rig.skeleton.solve_arm` 在肘点平滑后复查净距，并检查相邻姿势间的 1/4、1/2、3/4 位置。冲突段连同相邻帧重新搜索肘腕组合，考虑抬腿、可达性、握点投影和移动连续性。若固定握点不可达，保持骨长和手形，允许握点偏移。后续绳路微调也检查手臂与胸壳。多项约束冲突时仍可能有残差，需用最终导出的动作做加密复核。

自动路径检测到背向镜头时，用手的位置估计球在身体前后的深度，并在同一次头部遮挡中保持避让方向一致。手臂碰撞在采样帧检查，头部还检查相邻帧间的直线运动。单绳标定求解会结合[指面绕行](finger-contact.md)的长度和线位重新拟合手的位置，用两段式逆运动学更新肘、腕，再检查帧间绳与手臂、胸肩、头颈、腰臀、双腿和鞋的间隙。这是几何约束，未模拟肩肘受力。播放器在采样帧之间线性插值人体，因此固定骨长只在求解帧上保证。

`physics.armcord.hand_pair_gap` 分别投影两只手的腕部、拇指根、掌壳和各指节，用有限方向的分离平面估计最小净距。负值需要复核。双绳标定中一根绳绕过另一只手腕时，`rig.hand.separate_wrapped_hands` 先按每帧 8 等分定位交叠段，再搜索绕腕侧的掌向和系绳手绕腕至系绳点连线的旋转。两腕及绕行绳的系绳点固定，另一根绳在更新后重新求解。每次候选调整连同前后过渡都以 16 等分复验，找不到满足 2 毫米余量的候选时保留原姿势并由诊断报告标出残留交叠。

用 `node yoyo.mjs quality` 对比同一视频的两版导出。检查 `rig.L` 和 `rig.R` 的以下字段。

| 字段 | 含义 |
| --- | --- |
| `wristBendDeg` | 肘到腕的向量与腕到四个非拇指指根中心的向量之间的三维夹角，伸直时接近 0° |
| `wristReviewFrames` | 夹角超过 90° 的零起始帧号，供人工复核 |
| `elbowStepMm`、`wristStepMm` | 相邻帧间的肘、腕位移，单位毫米，需在相同采样率下比较 |

```text
node yoyo.mjs quality before.json after.json
```

## 组别规则

[模型清单](../models/manifest.json) 的 `divisions` 同时供 Python 和浏览器读取。按组别各自的能力选择算法，避免按球型推断组别。[Groove.for_division](../copycat/physics/cord.py) 通过 `ball_profile(division)` 读取当前球型，将毫米换算为米。实测线深度预检和材料求解都从这里取得进槽限制。一次材料求解中的所有帧和绳共用同一份只读几何参数。

播放器和 Skill 采样共用 `surfacePath`。`playback.sample` 将选中的 profile 和绳序传给 `sample.mjs`。内壁中段的径向位置由 profile 的 `wallMidRatio` 决定，轴向位置由 `geometry.wallMidWidthRatio` 决定。两者分别相对球半径和半宽。求解与球槽绘制从喉口到该点计算斜率，以 `geometry.maxFlareSlope` 为上限。

| 组别 | 球和绳数量 | 绳头 → 绳尾 | 绳长求解 | 标定 | 球槽绘制和帧间复核 |
| --- | --- | --- | --- | --- | --- |
| 1A | 1 | 中指 → 球轴 | 支持 | 分层 | 支持 |
| 2A | 2 | 右、左中指 → 各自球轴 | 逐绳 | 双绳 | 支持 |
| 3A | 2 | 右、左中指 → 各自球轴 | 逐绳 | 双绳 | 支持 |
| 4A | 1 | 中指 → 托绳指面或自由绳尾，球可作中间接触 | 支持 | 分层 | 支持 |
| 5A | 1 | 配重 → 球轴 | 支持 | 分层 | 支持 |

`count` 决定绳数与左右顺序，`counterweight` 和 `freeEnd` 决定特殊端点。上传设置、自动追踪和求解使用 `lengthSolver`。4A 离绳后，球心可以越过整绳所能触及的范围。`calibrationMode` 统一为 `layered`。`defaultAxis` 给出未标定时的初始方向。`pairedCords` 标记跨轴和绳间穿套，渲染及帧间检查使用 `surfacePlayback`。5A 自动追踪需独立估计配重，不能套用固定系绳手的解码器。

所有组别都逐绳检查相邻帧的接触顺序，每帧最多增加或移除一次接触。持续托绳可在同指同层滑动。启用 `lengthSolver` 的固定系绳、球轴结尾路线始终检查绳长和收放。其余路线只要任一帧声明 `phase`，就对整段执行绳长和收放检查。

## 运行和分发

### 本机运行

`node yoyo.mjs start` 自动构建缺失或过期的页面。服务绑定回环地址，默认由系统分配端口。自动化可用 `node yoyo.mjs start --no-browser`，也可指定 `--port`。服务按安装目录加锁。仅同一安装目录下的 CLI 使用该目录的 `.yoyo/service.json` 获取端口和临时令牌。窗口中的提示仅提供引导文档路径。不要将该目录写入日志或反馈包。

`resources/examples/` 按清单中的组别各存一对原片与动作。只在首次启动导入，创建普通记录并复用相同摘要的视频。删除全部后工作台显示空状态。更换资源时保留原片摘要对应的标定并同步 `web/lessons.json`。不要从用户的 `data/` 批量收集素材。

仓库只跟踪与发行样例和仓库回归视频匹配的标定工程。其他 `calibrations/<原片 SHA-256>/` 目录默认只保存在本机，仍可按摘要自动匹配。更换发行样例时同步纳入对应标定，并检查旧标定是否仍被测试或文档使用。

### 配置与发布

安装版的可执行文件不带参数时启动工作台，带参数时执行同一 CLI。首次启动生成 `agent/bootstrap.md`。按引导执行版本检查、`status` 和一条 `configure` 命令。默认 Codex 安装到用户目录下的 `.agents/skills/`，Claude Code 安装到 `.claude/skills/`，其他平台用 `local` 写入安装目录的 `agent/skills/` 并读取返回的 Skill 路径。可用 `--skills-dir` 指定 Skill 父目录，安装版用 `--workspace` 指定工作区。不会覆盖其他来源的同名 Skill。

源码测试时可执行以下命令，最后一条会向当前工作台写入新记录，须替换为实际原片与已验收的最终动作。

```text
node yoyo.mjs status
node yoyo.mjs configure --agent local
node yoyo.mjs publish --video practice.mp4 --motion replays/practice/final.json
```

安装时 CLI 将 Skill 及所有参考页中的源码前缀改为本机绝对调用路径，写入资源、数据和工作区位置。按 Skill 先在工作区内完成观察、求解、校验与复核。发布调用 `POST /api/publish`，服务在读取 multipart 前检查 Bearer 令牌，再验证动作协议、视频采样时长和预览生成。通过后新建记录，返回 ID 和本次会话链接。结构和时长校验不能证明实际绳路正确，几何与原片复核由 Skill 在发布前完成。工作台空闲时自动打开新结果。

### 原生安装包

在各目标系统准备原生 Node.js、模型和前端依赖。Windows 构建使用 [Inno Setup 7](https://jrsoftware.org/isdl.php)，需要可从 PATH 找到编译器 ISCC，或用环境变量 `ISCC` 指向其完整路径。其他系统使用 Python 3.12 的 Tk 支持。按本机系统与架构分别构建。请使用独立发行的 Node 二进制，避免依赖只在构建机存在的动态库。

```text
node yoyo.mjs package
node yoyo.mjs verify-package release/<安装程序文件名>
```

`package` 使用 PyInstaller 生成离线运行目录，可用 `-o` 指定输出目录。Windows 通过 `installer.iss` 构建当前用户安装向导，安装器、CLI 和托盘共用 `web/logo.png`。模型、Skill、播放器采样运行时、五组资源及匹配标定随包分发。验包在独立临时目录中静默安装，检查单实例、真实视频分析、复核、发布、退出和覆盖安装。Windows 验包跳过快捷方式与系统注册，并检查托盘状态和卸载后的数据保留。发布前在各目标平台验证安装界面、双击启动、系统签名与第三方组件、权重和视频的再分发授权。随安装器和更新清单一起发布自动生成的 `SHA256SUMS.txt`。

### 版本与更新

只改 `package.json` 的 `version`，格式为三个十进制整数。输出为 `release/YoYo-CopyCat-<版本>-<系统>-<架构>-Setup`（后缀由入口选择）和独立的 `release/updates.json`。已存在的同名安装包不会覆盖。汇总多平台版本时保留同一版本并合并各清单的 `platforms` 项，每项记录对应文件的 SHA-256。发布到项目 GitHub Releases 的 `v<版本>` 标签，保留生成的文件名，将安装包和合并后的清单一起作为正式版附件。若签名修改了安装包，发布前需重新计算对应摘要。

安装版启动后异步读取项目的 `releases/latest/download/updates.json`。只有较新版本包含本机目标时才显示更新按钮。断网、超时或清单不可用时可照常使用。点击后从同一仓库的版本附件下载，核对摘要，再打开安装程序。清单与附件同源，摘要用于检测文件不一致，不能替代平台代码签名。源码启动不发起更新请求。

Windows x64 默认安装 DirectML 版 ONNX Runtime，其他系统安装标准版。推理优先使用可用的 CUDA 或 DirectML，回退到 CPU。环境变量 `YOYO_CPU=1` 可强制 CPU。服务串行处理视频并复用推理会话。预览优先用 NVENC，失败时尝试 libx264。

## 模型参数

三种球体按公开尺寸用旋转曲面建模。几何轮廓用于教学，未复刻商标。按直径、总宽、轴隙记录，单位毫米。

| 组别 | 参考尺寸来源 | 直径 | 宽度 | 轴隙 |
| --- | --- | ---: | ---: | ---: |
| 1A、3A、5A | [Shutter](https://yoyofactory.com/products/shutter-yoyo) | 56 | 44.4 | 4.7 |
| 2A | [Loop 720](https://yoyofactory.com/en-ca/products/loop-720-yoyo) | 58.79 | 33.90 | 1.95 |
| 4A | [Flight](https://yoyofactory.com/products/flight-yoyo) | 77.09 | 59.05 | 2.50 |

5A 的独立配重见 `models/manifest.json` 中的 `counterweight`。球径 20 毫米，轴向通孔直径 2 毫米，绳径 1.1 毫米。`CW` 位于球心，播放时孔轴对准插值后第一条非零长绳段。配重朝向由绳路推断，未模拟独立自旋。
