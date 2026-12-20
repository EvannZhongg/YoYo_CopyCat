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

## 分析与回放

- 人体用固定骨长、双臂逆运动学和躯干避让。双耳、双眼与鼻尖共同确定头部朝向。默认是站姿，脚踝出画时依据膝盖估计站距，无法据此复原真实步法。
- 手部在同一个掌部坐标系内拟合 21 个点。食指到小指的指根保持固定间距，拇指单独对掌。求解器同时考虑关键点置信度、标定握点、指关节活动范围和邻帧姿态。未挂指近距优先移动自由绳段，再调整指关节。
- 1A 和 3A 在时间上按从系绳端量起的弧长配对粒子，前后扫过整段，联合处理重力、惯性、弯曲、局部伸缩和整绳定长。1A 标定还能约束可见中心线和交叉深度。播放时按共同支点分段，先估计松圈转动，再恢复弧长并检查未挂指。跳转或反向拖动不依赖上一张渲染画面。
- 左上角的长度按协议中心线计算。1A 绘制时绳线绕过球壳、与轴承相切，优先用自由段里的松量补偿长度差。空间或松量不足时仍会有残差。球面绕行、遮挡深度及绳结顺序属于估计。

| 路径 | 内容 |
| --- | --- |
| models/manifest.json | RTMW 权重路径、校验值、输入参数、统一骨架、球型尺寸、组别映射 |
| axle.py | 固定球轴、有依据的转向区间及逐帧方向复核 |
| motion.py、web/motion.js | yoyo/2 编码和展开，Python 端负责跨帧约束与模型校验 |
| sampling.py | 统一原片采样、时间戳、分析画面缩放 |
| calibration_spec.py | 标定 Schema、关键帧与区间校验、逐帧计划 |
| diagnostics.py | 复用几何检查、时间定位和帧间采样 |
| editing.py | 摘要、局部读取、增量补丁、球轴修复 |
| analyze.py | 自适应裁剪、单批预读、8 帧批推理、球位追踪、批量手部重定向、绳路与分段估计 |
| review.py | 按球心对齐原片和三维绳路，生成三栏视频和复核报告 |
| calibration.py、reach.py | 1A 标定匹配、遮挡深度、绳长可达性与回收约束 |
| skeleton.py、hand.py | 躯干、头部、站姿、手臂逆运动学与关节角拟合 |
| quality.py | 统计指尖相对手腕的位移、骨长误差、绳段折角和沿绳弧长的二阶差分 |
| web/contact.js | 帧间未挂指避让、球槽绕行后的可见绳长补偿 |
| cord.py、web/cord.js | 按整绳约束接触顺序、分配松绳长度、插值时保持绳长 |
| linecheck.py | 检查每条可见线的覆盖、遮挡外的多余绳段和局部亮线对比度 |
| dynamics.py | 阻尼惯性、重力、绳长和图像中心线约束 |
| fingers.py、playback.py | 双手十指的分段间距、指关节避让与播放器帧间采样 |
| armcord.py | 逐绳段计算双臂间距，保持接触点和绳长，按实际播放器插值修正碰撞 |
| collision.py | 臂长和深度约束、球与手部间距保护 |
| demo.py | 显式定义接触顺序的内置教学动作 |
| web/scene.js | 按清单程序化建立三维模型和时间插值，渲染关节、球绳与轨迹 |
| data/记录ID/ | motion.json、meta.json。修订来源由 parentId 记录 |
| assets.py、data/assets/原片SHA256/ | 共享 input.video 和 preview.mp4，记录通过 assetId 引用 |

## 运行和分发

- 推理优先使用可用的 CUDA 或 DirectML，设置 `$env:YOYO_CPU = "1"` 可做 CPU 对照。服务串行处理视频并复用推理会话。对照视频优先使用 NVENC 转码，失败时尝试 libx264。
- Windows 运行包保留根目录 Python 文件、`requirements.txt`、`start.ps1`、`package.json`、`dist/`、`skills/`、`calibrations/` 和 `models/`。标定求解和帧间复核需要 Node 及 `web/cord.js`、`web/contact.js`、`web/groove.js`。仅播放已生成的动作可用已构建的前端。
- 模型目录保留清单和一种权重文件。打包前核对分发许可。排除 `.venv/`、`node_modules/`、`scratch/`、用户数据 `data/` 和测试视频。新机器首次创建虚拟环境仍需安装 Python 依赖。

## 模型参数

三种球体按公开尺寸用旋转曲面建模。几何轮廓用于教学，未复刻商标。按直径、总宽、轴隙记录，单位毫米。

| 组别 | 参考尺寸来源 | 直径 | 宽度 | 轴隙 |
| --- | --- | ---: | ---: | ---: |
| 1A、3A、5A | [Shutter](https://yoyofactory.com/products/shutter-yoyo) | 56 | 44.4 | 4.7 |
| 2A | [Loop 720](https://yoyofactory.com/en-ca/products/loop-720-yoyo) | 58.79 | 33.90 | 1.95 |
| 4A | [Flight](https://yoyofactory.com/products/flight-yoyo) | 77.09 | 59.05 | 2.50 |
