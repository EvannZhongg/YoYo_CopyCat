---
name: yoyo-analysis
description: 分析 1A–5A 悠悠球视频，生成、修订或校验 YoYo CopyCat 的 yoyo/1 三维回放。用于从视频、记录 ID 或动作 JSON 拆解招式，排查人体、手指、球位、绳路与帧间穿插，或制作 1A 逐帧标定。
---

# 悠悠球招式分析

先确定要交付什么。把**原片中看得见的动作、回放中写入的接触、模型推断的深度**分开记录。只改步骤文字时，明确哪些三维数据保持原样。

| 用户给出的任务 | 从哪里开始 | 如何确认完成 |
| --- | --- | --- |
| 解释协议、检查 JSON | 直接看下方的 yoyo/1 约定。已有文件从校验开始 | 回答所问字段或定位报错，无需视频和模型推理 |
| 从视频生成回放 | 确定组别、出球手，检查原片，再生成候选 | 校验最终动作，对照关键动作，交代自动估计的局限 |
| 根据记录 ID 修订动作或比较算法 | 保存原版，寻找同源视频。重建姿态或绳路时从原片求解 | 同一时间轴比较修订前后，核对实际改变的关节、接触和步骤 |
| 逐帧标定、复核指定秒数、排查穿模 | 先定位事件的进入、成形和退出，再选下方匹配的检查 | 交代帧号、插值比例、检测覆盖和遗留问题。没有标定也能检查回放几何 |

## 准备输入

在 YoYo CopyCat 项目根目录运行 PowerShell，确认有 `yoyo.py` 和 `models/manifest.json`。单独安装技能时，将 `$skill` 指向含 `scripts/` 的技能目录。命令行分析无需启动网页。若缺少虚拟环境，依次运行 `uv venv --python 3.12` 和 `uv pip install -r requirements.txt`。视频推理需要与清单匹配的 `models/end2end.onnx` 或 `models/rtmw.zip`。标定求解与帧间抽检还需 Node.js 22、项目内的 `skills/yoyo-analysis/scripts/sample.mjs` 和 `web/` 下的 `cord.js`、`contact.js`、`groove.js`。

```powershell
$py = ".\.venv\Scripts\python.exe"
$skill = ".\skills\yoyo-analysis"
$out = (New-Item -ItemType Directory -Path "scratch\$([guid]::NewGuid().ToString('N'))").FullName
$motion = Join-Path $out "motion.json"
```

每次新建工作目录。保留原版、观测和不同候选，避免覆盖同名文件。命令失败先看错误并修复，避免读到上一次的输出。按用户指定位置交付，未指定时将最终版保存在单独的 `replays/<片名>/<版本>/`，临时帧和中间数据留在 `scratch/`。

- **已有 JSON**。只检查时将 `$motion` 指向输入。修订时用 `$before` 保存原文件路径，`$motion` 保持指向新文件。只有 JSON 时可检查结构、几何和时序，原片一致性保持未确认。
- **记录 ID**。先读 `data/<id>/meta.json`，用同目录的 `motion.json` 作基线。同目录的 `input.video` 是原始上传，`preview.mp4` 是可能缩放、静音和重编码的预览。导入记录可能只有预览。此时用动作文件内容匹配 `replays/` 中的归档，结合名称、帧数、时间戳和画面核对 `video_test/` 或用户提供的候选原片，再用原片 SHA-256 核对标定。记录 ID、文件名和预览哈希都不能代替原片哈希。
- **原视频**。支持 1–240 fps、最长 120 秒，采样后至少两帧。先采纳用户给定的组别和出球手。缺失时看球数、绳端、回旋或线上动作、离绳和配重。按表演者本人分左右，先排除镜像。只有证据不足且会改变绑定时才追问。

## 从视频得到候选

先看起手、第一次接触、主要换层和片尾。要逐帧标定时，在看候选回投前记录可见线位。下面以右手 1A 为例，替换实际视频和参数。

```powershell
$video = ".\practice.mp4"
$division = "1A"
$hand = "R"
& $py -X utf8 yoyo.py models | Out-Null
if ($LASTEXITCODE) { throw "模型校验失败" }
& $py -X utf8 yoyo.py analyze $video -d $division --hand $hand -o $motion
if ($LASTEXITCODE) { throw "分析失败" }
& $py -X utf8 yoyo.py validate $motion
if ($LASTEXITCODE) { throw "校验失败" }
```

- 默认按原片 SHA-256、`division`、`hand` 匹配 1A 标定。`(Get-FileHash -LiteralPath $video -Algorithm SHA256).Hash.ToLowerInvariant()` 得到文件名所用的小写摘要。匹配时输出 `source=agent`，否则通常为 `estimate`。读取实际结果核实。
- `analyze` 可加 `--raw` 跳过标定，或加 `--calibration 文件路径` 试算独立标定，两者互斥。分别使用新输出路径。重跑同一份标定只能验证复现。
- 自动 1A、3A 主要在直连、对侧食指搭绳、再搭轴几种状态中选择。连续可见的近手收放只在片头、片尾自动识别。若画面有绕腕、回股或多指换层而输出全程直连，应修订接触与绳长并重解。用户要求修正几何时，不能只改 `steps` 就算完成。

## 先找偏差，再改动作

先用 `& $py -X utf8 yoyo.py validate $motion` 检查待复核文件。按任务选择检查，输出使用新文件名。

**仅凭动作 JSON 检查几何。** 第一个命令适用于全部组别，检查源帧、逐球位移、十指接触与绳臂间距。第二个命令用于 1A 快速交接或穿插复核，同时检查帧间与指定秒数。按任务选一条，替换示例时刻。

```powershell
& $py -X utf8 "$skill\scripts\diagnose.py" $motion --report "$out\geometry.json"
& $py -X utf8 "$skill\scripts\diagnose.py" $motion --substeps 32 --at 0.05 --report "$out\playback.json"
```

**用原片验收 1A 线位。** 当原片帧率与标定 fps 相同、回放帧数与标定的 `ball` 条数一致、回放逐帧满足 `t = 帧号 / fps` 时，用下列命令同时检查原片线位和播放器。`review.py` 只读取 `calibrations/<小写 SHA-256>.json`，不继承 `analyze --calibration`。确认内容是本次所用版本。若标定只在临时目录、原片经过抽帧或动作已插帧，改用上面的几何检查，并按源时间对照画面。

```powershell
& $py -X utf8 review.py $video $motion --substeps 32 --report "$out\review.json" -o "$out\projection.mp4"
```

`review.py` 的 `-o` 可省略。生成的视频从左到右为原片、观测和回投。两种工具在 1A 下均支持 `--substeps 2…128` 和 `--at 秒数 [秒数…]`。使用 `--at` 时加 `--report`，时间不超过 `frames[-1].t`，即使 `duration` 更长也一样。`player[].between` 和 `fraction` 给出相邻帧号和插值比例。

### 按顺序定位问题

1. **先对时间和球心。** 在几何检查结果中看 `ballTracks` 的 `between`、`maxStepMm`、`zeroConfidenceFrames`，核对首尾、出入画、重复帧和高速段。高评分也可能错跟。回投按球心对齐，线位吻合仍需单独核对球心。
2. **从肩到指尖。** 对齐肩中心，查看正面肘腕和手掌，侧面查前臂穿躯干、球穿手。用 `rig.shinMm`、左右手的 `knuckleSpacingMm`、`fingerLengthErrorMm`、`tipStepMm` 检查骨长、指根和相对手腕的跳变。优先修正尺度、手侧、肘腕和掌向，再调指节。出画脚步采用站姿估计。
3. **沿整绳追踪。** 对照 `fingerTimeline.digits` 和 `events`，逐次核实拾取、支撑、滑移、释放。查看 `sourceFrames` 或 `observations` 中的 `fingers.contacts`。查两手不同出线口、三角短边、松圈弧顶、入槽股与球后股。交叉或近距本身不足以新增接触。跨过 180° 时检查绕轴是否突然换边。
4. **检查穿插。** `fingerReview` 为未挂指，`otherStrandReview` 为挂指靠近其他绳段。8 毫米是指骨与绳中心线的复核阈值。另查 `subframes` 同名项和 `transitionReview`。源帧与帧间分开计数。检查绳臂净距、`ballSurface.failedSeconds`、球壳与轴承净距。负值提示穿插，轴承允许相切。`substeps=N` 每段取 N−1 个内点，无法排除采样之间的碰撞。若 `subframes.minArmClearanceMm` 为负，在一个 `--at` 后列出多个时刻，加密抽检可疑区间，在 `player[].armClearanceMm` 定位具体手臂和时间。
5. **同时检查平滑和保真。** 用 `& $py -X utf8 quality.py $before $motion` 比较同片、同时间轴的两版。看每根 `ropes` 的 `turnsOver140`、`secondDifferenceMm` 和接触稳定时的 `stableSecondDifferenceMm`。二阶差分按三帧共同放出的弧长采样，也受真实加速影响。保留有证据的翻绳与接触，优先调整自由绳段。分别核对 `subframes.maxLengthErrorMm` 与 `ballSurface.maxAbsDrawnLengthDeltaMm`、`worstDeltaAt`，后者包含绘制时绕开球壳产生的额外路径。
6. **有标线才验收线位。** 确认 `axle.mismatchedFrames` 为空。记录双向覆盖 `checked/frames`，看 `failed`、每条标线到回投的偏差 `edges`、遮挡外多余线段的偏差 `extra` 和 `player[].passed`。`null` 表示未判定。`reviewQueue` 的弱对比只用于排序。命令成功退出仍可能有超限和穿插。投影误差只度量对标注的拟合。

## 需要逐帧校订时制作 1A 标定

已有匹配标定时，复制到工作目录，复查有争议的原片和相邻帧后再改。新片可用以下命令提取分析画面，目标目录必须尚不存在。

```powershell
& $py -X utf8 "$skill\scripts\observe.py" $video "$out\frames"
```

`frames/observations.json` 只含 `sha256`、采样 `fps` 和空白 `observations`。按 `stride = max(1, round(原始 fps / 30))` 取帧，采样帧 i 对应原始帧 i × stride。帧号从 0 起，区间包含两端。分析画面最长边至多 1280 像素，左上为原点，向右、向下为正。局部放大后把坐标还原。重复曝光保留各自时间戳，共用可见观测。

**先记录画面。** 每帧一项 `{"frame":0,"status":"partial","lines":[[[110,80],[130,150]]]}`。每条绳芯折线至少两点，遮挡处分开，拖影边缘不算两股。逐帧替换 `pending`，不从回投反推观测。

| status | 用法 |
| --- | --- |
| `visible` | 全部可见边均已描出。另填正数 `limit`（像素）和 `masks`（遮挡圆 `[x,y,r]` 的列表，可空）。双向检查漏边与遮挡外多余线段 |
| `partial` | 至少一条可辨折线，只检查这些线到回投的距离 |
| `uncertain` | 归属存疑或模糊，保留能辨认的线，允许空列表 |
| `not_visible` | 确认不可见，`lines` 为空列表 |

**再补齐求解输入。** 在观测表顶层补全下列字段。关键帧用递增的整数帧号，示例只说明格式。

| 字段 | 内容 |
| --- | --- |
| `name`、`division`、`hand` | 片名、`"1A"`、`"R"` 或 `"L"` |
| `ball` | 与观测等长，每帧一个 `[x,y,评分]`。无直接观测时给估计位置，评分为 0 |
| `grips` | 关键帧列表，每行 `[帧,右x,右y,左x,左y]`。出球手取中指 10，另一手取食指 7 |
| `pixelsPerMeter`、`cordLength` | 用清晰球径和肩宽交叉估计像素/米，用拉紧帧沿实际各支点估计整绳米数，计入轴上余量 |
| `depth` | 每行 `[帧,肩线偏航度,右手Z,左手Z,球Z]`，正角表示右肩更靠近镜头，Z 用米 |
| `axle` | 如 `{"axis":[0,0,1],"evidence":"首尾清晰帧端面近圆","turns":[]}`。实际填写帧号和依据。连续独立曝光支持转向才加 `{"start":10,"end":16,"axis":[1,0,1],"evidence":"杯口持续转向右侧"}`，区间递增且不重叠 |
| `routes` | 如 `[[0,"R10 Y0"],[12,"R10 L7 Y0"]]`，从第 0 帧起，空格分隔的绳路延续到下一项。左手出球时交换手侧 |
| `steps` | 如 `[[0,"放球","右中指系绳，左手张开。"]]`，每行 `[起帧,标题,动作说明]`，从 0 开始 |

按动作选填以下约束。

- **收放与交接**。`phases` 从 0 起，每行 `[帧,状态,轴上卷绕米数]`，后续状态描述截至这一帧的区间，卷绕量线性插值，末项后恢复常态。`~L7`、`~Y0` 表示接近或脱离时的自由点。若轴到指再回轴，`fingerReturns` 每项含 `start,end,joint,side,evidence`，出槽方向沿轴向与径向的叉积时 `side` 取 1，反向取 −1，路线以 `Y0 R8 Y0` 等收尾，避开描线及绕臂区间。
- **折点与松圈**。`guides` 按名称给出 `[[帧,x,y],…]`，在 `routes` 中引用。共享三维折点才重用名称，投影相交则各自独立。`curves` 列出松圈控制点名称。`traced` 每行 `[起帧,止帧,允许位移像素]`，实测区间不混用自动曲线、绕臂和 `~`。可在 `guideDepthMm` 写 `[[帧,{"点名":相对球心Z毫米}]]`，只用于实测区间的自由点。
- **配对**。`paired` 每行 `[起帧,止帧]`，全段为 `visible`，逐帧折线条数、顺序、方向、点数和遮挡圆一一对应。换层或遮挡突变就断开。配对只提供帧间插值参考。
- **局部姿势**。`handYaw`、`elbows` 按 L/R 分别列出 `[帧,度]`、`[帧,x,y,权重]`。`fingerPoses` 每项含 `digit`（如 `LThumb`）、`evidence` 和 `keys`。每行 `[帧,指根,第二点,第三点,指尖]` 的四点均为相对手腕的三维毫米坐标，仅用于该段未挂绳的手指。
- **绕臂**。`behind` 每行 `[起帧,止帧,手侧]` 指定球在臂后。`armContact` 用 `[帧,从肘到肩的比例,袖面偏转度]` 定义非出球手的 `arm` 点。`armSide` 用 `[起帧,止帧,三维避让向量,额外间距米数]`。`armTransfers` 每项按 `start < lift < contact < release` 给出开始、提绳、触轴、脱臂的帧号。右手出球时，触轴前后路线由 `R10 arm L7 Y0` 变为 `R10 Y0 L7 Y0`。

将候选标定另存为 `$out\calibration.json`，用 `& $py -X utf8 yoyo.py analyze $video -d 1A --hand $hand --calibration "$out\calibration.json" -o "$out\candidate.json"` 试算。将 `$motion` 指向试算结果后复核。绳长不可达、接触跳变或线位超限时，依次检查尺度和球心、出线位置、漏边、接触顺序与收放。保留真实遮挡和测量容差，不靠虚构卷绕、放宽阈值或调整球轴消除报错。可复用的定稿存入 `calibrations/<小写 SHA-256>.json`，保留既有版本，避免未经核对替换同源标定。回到上面的检查步骤，用定稿重新分析并验证。

## yoyo/1 动作约定

动作文件使用 UTF-8 JSON。标定字段和诊断数据单独保存。顶层为 `version="yoyo/1"`、`name`、`division`、`source`、`fps`、`duration`、`steps`、`frames`。帧率大于 0 且不超过 240，总时长大于 0 且不超过 600 秒。片名 1–120 字符。步骤 1–200 项，每项含 `t`、`title`（1–64 字符）、`note`（1–300 字符）。帧 2–18001 项。两组时间均从 0 严格递增，最后一步起点早于片尾，末帧可等于片尾。

- 每帧必填 `t,body,L,R,balls,axes,strings`。时间单位秒，三维点单位米，各轴在 ±5 米内。肩中点为原点，X 向观众右、Y 向上、Z 朝观众。`body` 为鼻、左眼、右眼、左耳、右耳，再依次左右成对的肩、肘、腕、髋、膝、踝，共 17 点。
- 每手 21 点，`L[0]=body[9]`、`R[0]=body[10]`。拇、食、中、无名、小指依次为 1–4、5–8、9–12、13–16、17–20，从指根到指尖。手腕调整时同步两处。
- `balls` 是球心列表。`axes` 每球一个单位向量，相邻帧保持同侧，夹角不超过 90°。默认 2A 沿 X，其余沿 Z。按端面、槽口和摆动平面判断，避免球轴跟随绳切线转动。可选 `confidence` 每球一个 0–1 的评分。
- `strings` 每根绳 2–64 个有序节点。节点为坐标点或 `L0…L20`、`R0…R20`、`Y0`、`Y1`、`CW` 中存在的引用。每根绳起点固定。重复经过按次数写入，未标记接触不代表确实没有接触。

| 组别 | `strings` 示例 | 绑定 |
| --- | --- | --- |
| 1A | `[["R10","L7","Y0"]]` | 单球单绳，中指到轴 |
| 2A | `[["R10","Y0"],["L10","Y1"]]` | 双球回旋，右绳在前 |
| 3A | `[["R10","L7","Y0"],["L10","R7","Y1"]]` | 双球线上，右绳在前，各自保持球的身份 |
| 4A | `[["R10","Y0","L7"]]` | 离绳时去掉中间的 Y0，球轴不能作终点 |
| 5A | `[["CW","R9","Y0"]]` | 从配重到轴，只有此组必须额外提供 `weight` 三维坐标 |

1A、3A 和显式标注 `phase` 的回放中，每根绳相邻帧最多增删一个中间引用，其余顺序保持。`phase` 和 `wound` 均为按绳序排列的数组，如 `["normal"]` 和 `[0]`。`phase` 表示上一帧到当前帧的状态，默认 `normal` 保持外露长度，`throw` 只放，`return` 只收。`wound` 按绳序记录轴上卷绕米数，全片提供或全片省略。提供时外露折线弧长加卷绕量保持恒定，总长和常态外露长度的容差均为 1 毫米。

## 校验与交付

做教学拆解时，以出球、搭绳、换层、脱离和回收等实际变化为步骤边界。标题写动作，`note` 写哪只手、哪根手指、哪股绳与球槽如何配合，注明推断和遮挡。仅修改文案时，比较前后的 `frames` 确认未改动三维数据。

对最终文件重新运行 `& $py -X utf8 yoyo.py validate $motion`。自动稿保留 `source=estimate`，标定或人工修订使用 `agent`，内置示范用 `demo`。明确说明哪些数据改过，给出文件位置、组别、出球手、时长、帧数、步骤摘要和仍需回看的时间段。涉及精度时列出检查范围、球轴和绳长依据、遮挡推断以及残余偏差。复核指定时刻时给出相邻帧和对照画面，缺原片时给相邻帧数据。分别说明结构校验、几何检查和原片验收的结果。

按需从本地服务读取记录。用户要求导入时再创建新记录。默认 `http://127.0.0.1:8765`，以实际端口为准。可在项目根目录运行 `.\start.ps1` 启动。

- 上传视频用 `POST /api/analyze`，multipart 字段为 `video,division,hand`，上限 256 MB。按返回的 `id` 查询 `GET /api/jobs/{id}`，出现 `error` 停止并查因，出现 `clip` 代表元数据已就绪。调用 `GET /api/clips/{id}` 取完整动作，`GET /api/video/{id}` 只提供预览。
- 导入修订版用 `POST /api/clips`，请求体为完整动作 JSON。仅当原记录有预览且时间轴一致时附加 `?original={id}`，服务只复制预览。核对返回的新 ID、动作和视频标志，可用 `/?clip=新ID&t=秒数&view=hands` 定位。
