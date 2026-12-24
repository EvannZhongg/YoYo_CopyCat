# YoYo CopyCat

[English](README.md) | 简体中文

把悠悠球练习视频变成可旋转、慢放和逐帧对照的三维回放。支持 1A–5A，分析和存储都在本机完成。

![Hajime Sakauchi demo（2A）在练习台中的三维回放](docs/demo.gif)

## 功能

- **遮挡时的绳路重建**。遇到短时缺线、绳路突变或穿入身体时，[求解器](docs/development.md#绳路因子图)可同时调整相邻三帧的自由绳点，每帧分别保留放绳预算和固定支点。
- **手臂和双手避让**。求解器检查双臂与转动中躯干的间隙，在双绳绕腕时调整掌向。单绳标定时，即使绳长已经达标，求解器仍会尝试调整自由绳段以避开身体。[诊断报告](skills/yoyo-analysis/references/DIAGNOSTICS.md#身体绕行)列出双手可能交叠的源帧和帧间时刻。
- **腿下穿绳**。[回放诊断](skills/yoyo-analysis/references/DIAGNOSTICS.md#身体绕行)会标出相邻两次绘制之间疑似穿腿换侧的绳段。离绳动作松尾后，可[单独标注绳尾深度](skills/yoyo-analysis/references/CALIBRATION.md#自由端)。
- **单机位三维回放**：从原片重建人体骨架、双手、悠悠球、绳路、球轴接触和运动轨迹，并在可交互的三维场景中播放。
- **练习工具**：自由旋转和缩放、预设视角、镜像练习、动作拆解、循环当前步骤、0.25×–2× 慢放和逐帧查看。
- **原片对照**：原片叠层与三维回放逐帧同步。
- **支持 1A–5A**：2A、3A 双绳（含绕腕与绕指回股），4A 离绳，5A 配重，以及身体绕行和球轴标定。
- **Agent 工作流**：把随包 CLI 和分析 Skill 交给本机 Agent，由它观察、标定、校验并发布最终回放到工作台。
- **本机运行**。Windows x64 安装包自带模型、推理环境、播放器和 CLI，视频和回放保留在本机。

## 启动

从 [GitHub Releases](https://github.com/EvannZhongg/YoYo_CopyCat/releases/latest) 下载 Windows x64 安装程序，安装到个人可写目录后启动。程序在系统托盘运行本地服务，并在浏览器打开工作台。工作台数据在安装目录的 `data/`，Agent 工作区默认是 `workspace/`，本机状态在 `.yoyo/`；请选择仅自己可访问的目录。

首次启动会加载五组可修改的真实回放并显示 Agent 引导。把提示复制给本机 Agent，由它校验版本和模型、配置工作区并安装 [yoyo-analysis](skills/yoyo-analysis/SKILL.md)。界面默认中文，右上角 ZH / EN 切换语言，可随时在「使用指南」中重新打开引导。更新可在托盘菜单或右上角下载图标中检查。

## 本地开发

Windows、macOS 和 Linux 都支持从源码运行。准备 Node.js 22.12+、npm 和 uv。首次 setup 会自动创建 Python 3.12 虚拟环境并安装依赖，播放器页面用 Vite 构建。

```text
node yoyo.mjs setup
node yoyo.mjs build
node yoyo.mjs models --check
node yoyo.mjs test
node yoyo.mjs start
```

用 `node yoyo.mjs test --durations` 查看慢项。可用 `--jobs` 调整并发数、`--timeout` 调整每组测试的限时（秒），或用 `-p` 定向运行 Python 测试文件。

视频推理和打包需要与[模型清单](models/manifest.json)匹配的 RTMW WholeBody 133（256×192）ONNX 模型，权重不随 Git 仓库提交。下载 OpenMMLab 的 ONNX SDK 包并保存为 `models/rtmw.zip`：

```text
curl -L -o models/rtmw.zip https://download.openmmlab.com/mmpose/v1/projects/rtmw/onnx_sdk/rtmw-dw-l-m_simcc-cocktail14_270e-256x192_20231122.zip
```

也可以从 [Hugging Face 镜像](https://huggingface.co/CristianLazoQuispe/wholebodypose-weights/resolve/main/rtmpose/rtmw-dw-l-m_simcc-cocktail14_270e-256x192_20231122.onnx) 下载解出的 `end2end.onnx`，保存为 `models/end2end.onnx`。运行 `node yoyo.mjs models --check` 会解压 `rtmw.zip` 并核对 SHA-256。

`node yoyo.mjs start` 会自动重新构建缺失或过期的页面，并支持 `--no-browser` 和 `--port`。更多细节见[开发与打包](docs/development.md)。

从动作 JSON 预览 360° 画面或导出带球面标记的 MP4，见[源码全景工具](docs/development.md#全景预览与视频导出)。

## 练习和对照

1. 点击「上传视频」，选择组别即可。系统按原片方向解析。视频最长 120 秒，最大 256 MB。建议固定正面机位，让双手、球和绳都清晰入画。可填写整根绳长（米，包含轴上卷绕部分）；2A 和 3A 的左右绳长可分别设置。绳长模式见[绳长与直股](docs/rope-reconstruction.md)。
2. 点击步骤跳转或循环练习。空格播放或暂停，左右键逐帧，拖动旋转，滚轮缩放。打开「原片」对照手势和绳路。
3. 点击「镜像」左右翻转三维模型、球、绳、配重和轨迹。接触提示跟随模型，步骤文字、原片和导出数据保持原方向。打开回放时默认关闭镜像。
4. 在「我的招式」按组别筛选，点击招式切换回放，点击弹窗外空白处关闭。用铅笔图标改名，回车保存，Esc 取消。导出当前动作 JSON 会保留新名称。通过「上传视频」中的「导入 Agent JSON」另存修订版。上传文件和回放保存在 `data/`。
5. 点击「删除」后核对名称，再点「确认删除」。删除无法撤销。只有最后一条引用被删除时，工作台才清理本机保存的原片副本和预览。删除当前回放会打开下一条可用记录。五组预装回放也可改名和删除，删除后不会自动恢复。

在「显示设置」关闭「人物模型」，可以单独观察双手、球和绳。

在 2A 和 3A 回放中，橙绳从右中指 R10 连到蓝球 Y0，青绳从左中指 L10 连到紫球 Y1。双手交叉、搭上对侧球轴或打开镜像时，球和绳的对应关系保持不变。左上角按绳色列出收放状态和三维绳路长度；4A 按球轴接触标记显示「搭绳」或「离绳」。

回放使用 `yoyo/4`。每次托绳都记录径向层号 `layer`。两股绳可以沿指并排，也可以在同一位置叠放，绳芯相隔一个绳径。界面从贴指的第 1 层开始显示。旧版动作需要重新生成。详见[指面接触](docs/finger-contact.md)和[绳路因子图](docs/development.md#绳路因子图)。

五个组别共用 `yoyo-calibration/2` 分层工程。每绳独立记录时间线、标线归属和绳长。求解器在各绳长度约束下联合处理穿套、绳间碰撞与自碰撞。路线与轨迹编辑使用 `yoyo-patch/2` 并指定零基 `cord`。回放沿用 `yoyo/4`。

分层标定的按画面模式会检查绳股怎样接近或离开手指，并在搭脱附近抑制未解释绳长突变。复核时可在 `fingerTimeline.events` 查看自由股间隙和长度变化。间隙小仍需对照原片确认是哪一股搭上手指。

## 用 Agent 分析

在首次引导或「使用指南」中完成配置，加载 [yoyo-analysis](skills/yoyo-analysis/SKILL.md)。中间结果放在工作区的 `scratch/` 或 `replays/`。通过校验与复核后，Agent 用 `publish` 直接发布原片和最终动作，无需再次确认。工作台空闲时会切换到新回放。

> 使用 $yoyo-analysis 分析 practice.mp4，1A。

## 文档

- [开发与打包](docs/development.md)：源码环境、项目结构、分析求解与回放、打包与更新。
- [从原片证据到可复核的动作](docs/annotation-flow.md)：共用观测流程、分层多绳标定、验收和失败排查。
- [球、绳与手指的约束](docs/finger-contact.md)：指面接触、绳长、方向与复核。
- [绳长与直股](docs/rope-reconstruction.md)：长度模式、直股弯曲的原因与诊断。
- [分析 Skill](skills/yoyo-analysis/SKILL.md) 及参考页，含[动作协议](skills/yoyo-analysis/references/PROTOCOL.md)。
- 本地 API：在「使用指南」中打开 `/docs`。

## 许可与反馈

本项目使用 [PolyForm Noncommercial 1.0.0](LICENSE)。作者 Evan Zhong。可在 [GitHub](https://github.com/EvannZhongg/YoYo_CopyCat) 反馈问题，或将动作 JSON 和对应视频打包发送至 [freakthrow@gmail.com](mailto:freakthrow@gmail.com)。请先检查内容是否适合分享。
