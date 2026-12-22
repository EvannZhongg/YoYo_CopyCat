# YoYo CopyCat

把悠悠球练习视频变成可旋转、慢放和逐帧对照的三维回放。支持 1A–5A，分析和存储都在本机完成。

## 启动

下载与当前系统和架构匹配的安装程序，选择空的个人可写目录。安装后双击目录中的 `yoyo` 可执行文件。它在本机选择空闲端口，启动服务并打开默认浏览器。重复启动会打开同一工作台。关闭浏览器标签页不影响后台服务，关闭服务窗口或在终端按 Ctrl+C 可停止服务。

安装版已包含模型、推理环境、播放器和 CLI。工作台数据在安装目录的 `data/`，Agent 工作区默认是 `workspace/`，本机状态在 `.yoyo/`。请选择仅自己可访问的目录。反馈时请勿打包整个安装目录或配置文件。

首次启动会加载五组可修改的真实回放并显示 Agent 引导。复制提示发给本机 Agent，它会读取本机生成的 `agent/bootstrap.md`，校验版本和模型，配置工作区并安装匹配的 Skill。配置成功后显示「Agent 已就绪」。可随时在「使用指南」中重新打开。右上角 ZH / EN 切换语言，默认中文。用户自己的动作名称和步骤保留原文。

启动后在后台检查一次更新。若有适用版本，点击右上角下载图标，程序校验安装包后启动安装器并关闭服务。选中原目录更新即可保留数据，升级后重新运行 Agent 配置。

从源码开发请看[开发与打包](docs/development.md)。源码启动命令为 `node yoyo.mjs start`。视频推理和打包需把与[模型清单](models/manifest.json)匹配的 `end2end.onnx` 或 `rtmw.zip` 放入 `models/`，运行 `node yoyo.mjs models --check` 校验。权重不随 Git 仓库提交。

## 练习和对照

1. 点击「上传视频」，选择组别即可。系统按原片方向解析。视频最长 120 秒，最大 256 MB。建议固定正面机位，让双手、球和绳都清晰入画。
2. 点击步骤跳转或循环练习。空格播放或暂停，左右键逐帧，拖动旋转，滚轮缩放。打开「原片」对照手势和绳路。
3. 点击视角旁的「镜像」左右翻转三维模型、球、绳、配重和轨迹。接触提示跟随模型，步骤文字、原片和导出数据保持原方向。打开回放时默认关闭镜像。
4. 在「我的招式」按组别筛选，点击招式切换回放。用行内「重命名」改名，回车保存，Esc 取消。导出当前动作 JSON 会保留新名称。通过「上传视频」中的「导入 Agent JSON」另存修订版。上传文件和回放保存在 `data/`。
5. 点击「删除」后核对名称，再点「确认删除」。删除无法撤销。只有最后一条引用被删除时，工作台才清理本机保存的原片副本和预览。删除当前回放会打开下一条可用记录。五组预装回放也可改名和删除，删除后不会自动恢复。

在「显示设置」关闭「人物模型」，可以单独观察双手、球和绳。

在 2A 和 3A 回放中，橙绳从右中指 R10 连到蓝球 Y0，青绳从左中指 L10 连到紫球 Y1。左上角按绳色列出收放状态和长度。双手交叉、搭上对侧球轴或打开镜像时，球和绳的对应关系保持不变。

[2A 连续回旋](skills/yoyo-analysis/references/DUAL.md#连续回旋)的自动初稿保持中指到本球的直连，只在片头片尾尝试识别收放。两手错拍、反复收放或绕臂时，请按原片逐绳标定。2A、3A 都可在 `paired.json` 的 `tracks[k].bodyWraps` 中标记[绕腕](skills/yoyo-analysis/references/DUAL.md#双绳绕腕)。用[掌面诊断](skills/yoyo-analysis/references/DIAGNOSTICS.md#掌面与手腕)检查绳股是否穿过手腕、手掌或拇指根部。

在 [4A 离绳回放](skills/yoyo-analysis/references/CALIBRATION.md#自由端)中，左上角按球轴接触标记显示「搭绳」或「离绳」。用近景同时查看双手、整绳和球，核对绳股入槽和托绳手松开、接回绳尾的时刻。自动分析只估计搭脱，甩尾、卷绕和遮挡处的绕行需要对照原片标定。

单机位下，遮挡处的指位、绳股前后关系和绕轴顺序依赖估计。1A、4A、5A 绕后颈、过肘或从抬起的大腿下穿绳时，可按[身体绕行标注](skills/yoyo-analysis/references/CALIBRATION.md#身体绕行)指定绳股经过的部位和入线方向。从不同视角核对绳股走向，再按[身体绕行诊断](skills/yoyo-analysis/references/DIAGNOSTICS.md#身体绕行)分别检查绳与头颈、胸肩、手臂及下半身的净距。抬腿和转身时，还可分左右检查手、前臂是否穿过腰臀或腿脚。更新求解器后，需要重新分析原视频才能更新已有动作。

## 绳长怎么选

上传视频时可以填整根绳长，单位米，包含轴上卷绕部分。留空时优先采用标定值，无标定时用解码后各帧绕过支点的最短路径的最大值估算。全程没拉紧会低估，误追球位可能高估。2A 和 3A 可以单独设置右、左两根绳。

| 模式 | 适用场景 |
| --- | --- |
| 自动 | 采用标定中的 `lengthMode`，没有设置时按画面求解 |
| 按画面 | 建议用于单机位视频。保留已观测的支点、直股和松圈，允许未解释的余量。左上角显示当前重建的三维绳路长度 |
| 严格守恒 | 已知绳长、尺度和完整绳路时使用。每帧用足放出长度，观测不全时可能出现多余的弯曲 |

同一原片可用 CLI 分别试算 `--length-mode adaptive` 和 `--length-mode fixed`。用 `--cord-length 0.96` 指定共用值，双绳也可按右、左分别指定，如 `--cord-length 0.96 1.02`。可参考[直股偏差分析与实测](docs/rope-reconstruction.md)。

## 用 Agent 分析

红球与红色印花接近时，请核对起手、出画和重新入画的球位。分层标定用「按画面」求解时，会在符合约束的候选手位中优先选取绳线避开掌面的方案。仍需按[掌面诊断](skills/yoyo-analysis/references/DIAGNOSTICS.md#掌面与手腕)复核帧间回放。

在首次引导或使用指南中完成配置，加载 [yoyo-analysis](skills/yoyo-analysis/SKILL.md)。中间结果放在工作区的 `scratch/` 或 `replays/`。通过校验与复核后，Agent 用 `publish` 直接发布原片和最终动作，无需再次确认。工作台空闲时会切换到新回放。

> 使用 $yoyo-analysis 分析 practice.mp4，1A。核对搭绳与脱绳，通过校验和复核后发布到工作台，并标出看不清的时间段。

## 动作与标定格式

上传和命令行分析会按原片摘要和组别自动匹配 `calibrations/<原片 SHA-256>/`，试算时可用 `--calibration` 指定独立目录。先从原片核对每颗球的[双杯与球轴](skills/yoyo-analysis/references/AXLE.md)。未标定的自动分析使用固定轴。

从[能力矩阵](skills/yoyo-analysis/SKILL.md#能力矩阵)选择工程格式，再按[标准流程](skills/yoyo-analysis/SKILL.md#标准流程)提取候选、标定、求解和验收。已有回放可直接[校验与抽查](skills/yoyo-analysis/SKILL.md#校验与抽查)。

`candidates.json` 的 `tracks[k].samples` 按球号保存逐帧坐标与置信度。先核对球心，再按 `cups.json` 的球号与帧号检查双杯。标定重算后，`review` 的 `axles[k]` 分别报告计划偏差和原片投影误差。候选和报告请重新生成，动作协议仍为 `yoyo/3`。

**2A、3A** 使用[双绳标定](docs/annotation-flow.md#双绳标定)。目录中的 `paired.json` 共用一副骨架和时间轴，逐球记录轨迹与球轴，逐绳记录搭脱、收放和长度。食指与本球之间出现去回双股时，在对应轨迹上用 `fingerReturns` 指定分股区间和出槽方向。用 `depthOrder` 记录球心前后，用 `interlocks` 绑定两绳的共同折返点。搭上对侧球轴时，用 `crossMounts` 标明持续区间并在各绳路中写出球轴。普通投影交叉保持独立。用 `validate-calibration` 查看跨轴分段 `crossMountRuns` 和穿套间隔 `interlockGaps`。按[双球分析步骤](skills/yoyo-analysis/references/DUAL.md)填写路线并用 `review` 检查每球轴向、两绳支点和几何。双绳缺少逐线标注，线位验收状态为 `unavailable`。无原片时用 `diagnose`。

**1A、4A、5A** 使用[分层标注与假设对照](docs/annotation-flow.md)。工程中的 `observations.json`、`hypotheses.json`、`constraints.json` 分别记录原片所见、动作解释和求解规则。可在 `takeCandidates` 中选择已核对的球和握点，5A 还可选配重。各组标定共用球体对头部、手臂和手指的避让约束，[配重检查](skills/yoyo-analysis/references/DIAGNOSTICS.md#配重检查)另核对配重到球和头部的扫掠净距。按画面求解时，持续绕指折返的两股在单侧搭轴或脱轴时仍沿用进出线的切线次序。各组回放在补偿球槽绕行长度时都会检查两手的掌面净距。用带有 `--substeps` 的 `review` 分别检查 `ballSurface.handSweepReview` 和 `ballSurface.fingerSweepReview`，定位相邻采样之间可能穿掌或穿指的绳股。`review` 还按逐线标注验收线位。

[双假设示例](skills/yoyo-analysis/references/CANDIDATES.md#同一份观测两种解释)展示了如何复用观测，只替换存在争议的接触。分层工程可用 `--hypothesis` 选取解释。双绳请按[功能边界](skills/yoyo-analysis/references/DUAL.md#功能边界)分目录复核。

复杂接触可加[相对深度](skills/yoyo-analysis/references/DEPTH.md)，绳芯可按经过 id 指定[股归属、拟合权重和留出复核](skills/yoyo-analysis/references/LINE_EVIDENCE.md)。两版动作使用同一观测基准，各自用 `review --report` 生成报告，再将两份报告传给 [compare-reviews](skills/yoyo-analysis/references/DIAGNOSTICS.md#比较两版原片验收报告) 比较目标区间。

当前仅接受 `yoyo/3`。求解、回放和几何检查按组别读取[模型清单](models/manifest.json)中的球型尺寸。绳头可系在中指，其余手指搭线沿指面绕行。标定记录支撑手指、沿指位置与绕行侧。自动搭指时，求解器参考上帧同股来向，随指骨转动延续绕行侧。用 `diagnose` 的 `supportTurns` 排查持续接触中的大角度转动。旧版动作需要用原片重新生成。详见[球、绳与手指的约束](docs/finger-contact.md)。

每手存 20 个指节点，腕点从身体恢复。首帧给出球轴，后续只需写发生变化的球轴、收放状态和卷绕量。均匀采样可省略时间戳。标定使用具名的路线、步骤、深度和收放关键帧。

[标定与试算](skills/yoyo-analysis/references/CALIBRATION.md) · [增量修订](skills/yoyo-analysis/references/EDITING.md) · [几何和原片复核](skills/yoyo-analysis/references/DIAGNOSTICS.md)

## 源码导航

Python 实现在 [copycat/](copycat/)，按 [视频分析](copycat/analysis/)、[人体骨架](copycat/rig/)、[物理仿真](copycat/physics/) 和 [诊断复核](copycat/checks/) 分组。播放器在 [web/](web/)，回归测试在 [tests/](tests/)。

[项目结构与打包](docs/development.md#项目结构) · [动作协议](skills/yoyo-analysis/references/PROTOCOL.md) · 本地 API 请从「使用指南」打开。

## 许可与反馈

本项目使用 [PolyForm Noncommercial 1.0.0](LICENSE)。作者 Evan Zhong。可在 [GitHub](https://github.com/EvannZhongg/YoYo_CopyCat) 反馈问题，或将动作 JSON 和对应视频打包发送至 [freakthrow@gmail.com](mailto:freakthrow@gmail.com)。请先检查内容是否适合分享。
