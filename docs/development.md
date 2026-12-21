# 开发与打包

在项目根目录使用 PowerShell。需要 Python 3.12、uv、Node.js 22，以及与 `models/manifest.json` 匹配的 `models/end2end.onnx` 或 `models/rtmw.zip`。首次安装后可单独运行测试和构建命令。

```powershell
uv venv --python 3.12
uv pip install -r requirements.txt
npm.cmd ci
npm.cmd run build
.\.venv\Scripts\python.exe yoyo.py models
npm.cmd test
```

修改 `web/` 后重新构建并刷新页面。修改 Python 后重启本地服务。已保存的动作保留生成时的骨架和绳路，需要用原视频重新求解才会更新。测试会在缺少对应实拍素材时跳过相关回归用例。

## 项目结构

根目录保留四个 Python 入口。运行 `yoyo.py` 分析、验证和编辑动作，`review.py` 对照原片，`quality.py` 比较动作指标。`start.ps1` 和 `npm start` 都通过 `server:app` 启动 Web 服务。

| 目录 | 职责 | 主要模块 |
| --- | --- | --- |
| [copycat/](../copycat/) | 动作协议、导入修订、视频资源、示范和播放器采样 | `motion`、`editing`、`assets`、`demo`、`playback` |
| [copycat/analysis/](../copycat/analysis/) | 视频采样、姿态推理、球位追踪和标定重建 | `sampling`、`analyze`、`calibration_spec`、`calibration` |
| [copycat/rig/](../copycat/rig/) | 身体骨架、手臂逆运动学和手部姿态拟合 | `skeleton`、`hand` |
| [copycat/physics/](../copycat/physics/) | 球轴、绳路、动力学、可达性和碰撞约束 | `axle`、`cord`、`length`、`dynamics`、`reach`、`collision`、`armcord`、`fingers`、`surface` |
| [copycat/checks/](../copycat/checks/) | 几何诊断、球壳和绳线检查、质量指标、原片回投 | `diagnostics`、`ballcheck`、`linecheck`、`straight`、`quality`、`review` |
| [web/](../web/) | 工作台、三维模型、播放器插值和渲染 | `main.js`、`scene.js`、`motion.js`、`cord.js`、`contact.js`、`groove.js` |
| [models/](../models/) | 推理权重和几何参数 | `manifest.json` 提供统一骨架、球型尺寸、配重和组别映射 |
| [calibrations/](../calibrations/) | 按原片摘要查找的标定文件 | 每个视频一份 JSON |
| `data/` | 本机回放和共享视频 | 每条记录保存 `motion.json`、`meta.json`，通过 `assetId` 关联 `assets/` 下的原片和预览 |

项目内统一使用 `copycat` 包导入，例如 `from copycat.analysis.analyze import analyze`。需要定位仓库中的资源时使用 `copycat.motion.ROOT`。用户在命令行提供的相对路径仍以当前工作目录为准。

## 分析与回放

- 解析接收原片和组别，1A、3A 和 5A 可选绳长模式与整绳米数。按解码画面保留方向，L/R 始终跟随骨架。单球自动追踪用片头有效球位与手部的距离、可见绳段估计起手位置，缺乏证据时参考初始手部高度。2A、3A 固定按 R、L 排列，5A 的第二个目标是配重。[5A 标定](../skills/yoyo-analysis/references/FREEHAND.md) 单独记录配重轨迹、深度和评分。1A 标定由首条路线的 R10 或 L10 确定系绳端。
- 「镜像」对三维场景中的整个动作组做 X 轴反射。摄像机焦点和手指提示跟随反射，物理计算、关节引用、原片、步骤文字和导出数据保持原方向。

- 人体用固定骨长、双臂逆运动学和躯干避让。双耳、双眼与鼻尖共同确定头部朝向。默认是站姿，脚踝出画时依据膝盖估计站距，无法据此复原真实步法。
- 手部在同一个掌部坐标系内拟合 21 个点。食指到小指的指根保持固定间距，拇指单独对掌。求解器同时考虑关键点置信度、标定握点、指关节活动范围和邻帧姿态。未挂指近距优先移动自由绳段，再调整指关节。
- 1A、3A 和 5A 在时间上按从绳头量起的弧长配对粒子，前后扫过整段，联合处理重力、惯性、弯曲、局部伸缩和绳长。按画面模式把放出长度用作上限，严格守恒模式要求等长。[直股诊断](rope-reconstruction.md)区分标注误差、求解形状和播放器插值。跳转或反向拖动不依赖上一张渲染画面。
- 左上角的长度按协议中心线计算。1A、5A 绘制时绳线绕过球壳、与轴承相切，优先用自由段里的松量补偿长度差。空间或松量不足时仍会有残差。球面绕行、遮挡深度及绳结顺序属于估计。
- 头部用双耳中点处半径 121 毫米的球包住旋转后的头壳和耳部。球和 5A 配重按相邻帧的相对运动求投影最近点，重叠时沿镜头方向留出间隙。1A、5A 标定求解把头部与双臂放在同一次绳长投影中，按整条线段检查，固定挂点，并用播放器插值回查帧间。有限采样仍可能漏掉极短的穿插。

### 姿态与绳路的联调

分析时先按关节置信度补齐缺失观测，再做时间平滑。自动路径从双肩的水平投影和鼻尖相对肩中心的偏移估计转向。一段连续转身共用一个方向，缺少可靠面部线索时回退到正面。标定路径继续使用 `shoulderYawDeg`、握点和深度关键帧。自动估计难以区分连续整圈转身和原路转回。

肘点在满足上下臂骨长的圆上搜索，代价包括二维观测偏差、相对躯干的深度、躯干避让、掌向和相邻帧位移。前臂与掌向夹角超过 72° 时增加代价。求解后仍超过 76° 时，自动路径绕腕调整整手，标定路径绕握点调整，再求一次手腕和肘点。两个角度都是回放调参值。指位、可达性与避让冲突时，最终夹角可能更大。

自动路径检测到背向镜头时，用手的位置估计球在身体前后的深度，并在同一次头部遮挡中保持避让方向一致。手臂碰撞在采样帧检查，头部还检查相邻帧间的直线运动。标定求解会结合[指面绕行](finger-contact.md)的长度和线位重新拟合手的位置，用两段式逆运动学更新肘、腕，再检查帧间绳臂和头部间隙。这是几何约束，未模拟肩肘受力。播放器在采样帧之间线性插值人体，因此固定骨长只在求解帧上保证。

用 `quality.py` 对比同一视频的两版导出。检查 `rig.L` 和 `rig.R` 的以下字段。

| 字段 | 含义 |
| --- | --- |
| `wristBendDeg` | 肘到腕的向量与腕到四个非拇指指根中心的向量之间的三维夹角，伸直时接近 0° |
| `wristReviewFrames` | 夹角超过 90° 的零起始帧号，供人工复核 |
| `elbowStepMm`、`wristStepMm` | 相邻帧间的肘、腕位移，单位毫米，需在相同采样率下比较 |

```powershell
.\.venv\Scripts\python.exe -X utf8 quality.py before.json after.json
```

## 运行和分发

- 推理优先使用可用的 CUDA 或 DirectML，设置 `$env:YOYO_CPU = "1"` 可做 CPU 对照。服务串行处理视频并复用推理会话。对照视频优先使用 NVENC 转码，失败时尝试 libx264。
- Windows 运行包保留根目录四个 Python 入口、完整的 `copycat/` 包、`requirements.txt`、`start.ps1`、`package.json`、`dist/`、`skills/`、`calibrations/` 和 `models/`。标定求解和帧间复核需要 Node 及 `web/cord.js`、`web/contact.js`、`web/groove.js`。仅播放已生成的动作可用已构建的前端。
- 模型目录保留清单和一种权重文件。打包前核对分发许可。排除 `.venv/`、`node_modules/`、`scratch/`、用户数据 `data/` 和测试视频。新机器首次创建虚拟环境仍需安装 Python 依赖。

## 模型参数

三种球体按公开尺寸用旋转曲面建模。几何轮廓用于教学，未复刻商标。按直径、总宽、轴隙记录，单位毫米。

| 组别 | 参考尺寸来源 | 直径 | 宽度 | 轴隙 |
| --- | --- | ---: | ---: | ---: |
| 1A、3A、5A | [Shutter](https://yoyofactory.com/products/shutter-yoyo) | 56 | 44.4 | 4.7 |
| 2A | [Loop 720](https://yoyofactory.com/en-ca/products/loop-720-yoyo) | 58.79 | 33.90 | 1.95 |
| 4A | [Flight](https://yoyofactory.com/products/flight-yoyo) | 77.09 | 59.05 | 2.50 |

5A 的独立配重见 `models/manifest.json` 中的 `counterweight`。球径 20 毫米，轴向通孔直径 2 毫米，绳径 1.1 毫米。`CW` 位于球心，播放时孔轴对准插值后第一条非零长绳段。配重朝向由绳路推断，未模拟独立自旋。
