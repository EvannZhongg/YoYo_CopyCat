# 绳长与直股

单机位重建的绳路由材料长度、可见线位、手指与身体避让共同决定。直股弯曲通常来自三类原因：长度预算把未观测的余量分配到绳路、帧间线性插值改变弧长、球槽绘制补偿。诊断时要把它们分开检查。

1A、4A、5A 可以用[逐条标线的股归属与留出复核](../skills/yoyo-analysis/references/LINE_EVIDENCE.md)检查命中另一股的问题。两版用相同标定生成验收报告后，按[对照说明](../skills/yoyo-analysis/references/DIAGNOSTICS.md#比较两版原片验收报告)检查修改区间所有描线的误差与共同直股误差。

## 长度模式

上传视频或运行 `analyze` 时可指定绳长模式；省略时采用标定中的 `lengthMode`，标定没有设置时按画面求解。

| 模式 | 适用场景 |
| --- | --- |
| 自动 | 采用标定中的 `lengthMode`，没有设置时按画面求解 |
| 按画面 | 建议用于单机位视频。保留已观测的支点、直股和松圈，允许未解释的余量。左上角显示当前重建的三维绳路长度 |
| 严格守恒 | 已知绳长、尺度和完整绳路时使用。每帧用足放出长度，观测不全时可能出现多余的弯曲 |

同一原片可用 CLI 分别试算 `--length-mode adaptive` 和 `--length-mode fixed`。用 `--cord-length 0.96` 指定共用值，双绳也可按右、左分别指定，如 `--cord-length 0.96 1.02`。

## 直股为什么会弯曲

手和球之间的近直绳股应按画面保留，不应用来吸收未确认的余量。若把余量全部分配到这些直股，整绳长度虽然补齐，直股会被拉成松圈，按整绳最近点计算的误差反而掩盖问题。按画面模式使用

`整绳长度 = 轴上卷绕量 + 三维中心线弧长 + 未解释余量`

未解释余量 `unresolved` 是标量，不能确定实际材料所在位置。它可能来自遗漏的绕行、深度或尺度误差、遮挡等。大余量应优先回看视频，不宜直接改卷绕量或当作松圈证据。

分层标定的按画面模式在指面求解前比较搭脱附近几帧的候选绳路，优先选择自由股间隙和未解释余量变化较平缓的路径。每帧仍独立遵守该帧的放出预算，接触时刻和卷绕计划保持不变。无可用标线、锁定或经过顺序有歧义时保留原解。复核时同时看局部绳段弧长和整绳余量，避免把一次跳变移到窗口边界。

球与配重的跳动也可能已存在于输入坐标中，切换绳长模式不会修正这些帧，需要回查轨迹。

短时缺线或绳路突变时，[三帧联合求解](development.md#绳路因子图)会利用前后帧共同放出的绳段修正自由弯点。每一帧仍须满足自己的长度预算。若遮挡期间可能发生搭线或脱线，需分别复核接触假设，单靠轨迹连续性无法确定真实绕向。

## 球、绳和播放器怎样配合

1. **球与手提供支点。** 标定模式由逐帧像素坐标、像素尺度和深度估计重建球与配重，结合人体避让在允许范围内修正球深度。球轴按[双杯投影与分段转向](../skills/yoyo-analysis/references/AXLE.md)独立标定，转向后重新求解球槽、回股与避让。自动模式从运动和线色推测球位、起手与接触，5A 的短时断追在可靠配重点间插值，长时断追渐退到手边估计。两种模式都是视频驱动的运动重建，没有用绳张力反推球的加速度和自转。
2. **整根材料守恒，重建弧长有上限。** 已知整绳长度时优先输入实测值，标定提供 `cordLength`。无标定时先用端点距离与连续接触候选确定可达范围，再按解码后最短支点路径的最大值逐绳估计。2A、3A 两根绳各有长度预算。自动 1A、2A、3A 仅在片头片尾尝试识别收放，自动 4A 和 5A 维持常态。片中[反复收放](../skills/yoyo-analysis/references/DUAL.md#连续回旋)需根据原片逐绳标定。
3. **逐股保形。** 对可唯一对应的近直标线，保护相邻支点间没有额外导向点的股。显式松圈、绕指回股、绕臂和实测线有独立几何处理。惯性、重力、线位、弯曲和碰撞仍参与其他自由点的求解。短股的外侧粒子尚未越过杯缘时，避免把内侧粒子强推到杯缘造成折返。跨腿时先按原片确定绳股在腿前、鞋底和腿后的先后顺序。求解和播放共用大腿、小腿、鞋和腰臀的外形尺寸，按整段绳股避让。过脚方向仍需结合膝踝位置与绳股遮挡复核，详见[身体绕行](../skills/yoyo-analysis/references/CALIBRATION.md#身体绕行)。
4. **帧间保留已有形状。** 按材料顺序匹配共同接触点，按投影弧长配对自由点。球和手线性插值时，快速旋转的直股在两帧之间会缩短。按画面模式保留这项差额，继续处理已有松圈的旋转、手指避让与球槽绕行。严格守恒模式仍将差额分配回绳路。

[4A 离绳标定](../skills/yoyo-analysis/references/CALIBRATION.md#自由端)沿材料方向量到托绳指面或自由绳尾。接绳时计入球槽两侧的绳股，离绳时去掉中间 Y0。高抛的飞行距离不计入材料长度。未见卷绕时维持常态和零卷绕。

[2A、3A 双绳标定](annotation-flow.md#双绳标定)逐绳计算上式。以 `R10 → Y1 → Y0` 为例，搭上 Y1 的两股都计入第 0 根绳，卷绕量仍取自 Y0。第 1 根绳的余量不能补给第 0 根绳。标记[绕腕](../skills/yoyo-analysis/references/DUAL.md#双绳绕腕)后，沿腕部经过的整段弧线也占用本绳的放出长度。标记 `fingerReturns` 后，本球轴到指面再回到本球轴的两股分别沿槽口两侧引出，往返都占用本绳的放出长度。即使两根绳都满足长度预算，删去跨轴支点也可能只表现为余量增加。用 `crossMounts` 约束持续跨轴区间，另查 `crossMountRuns` 是否与原片的换股时序一致。按画面模式下，查看 `diagnose` 的 `ropes[].unresolvedMm` 定位各绳的最大余量帧。用 `--at` 抽检时，按 `player[].cord` 对照中心线长度 `length` 和放出长度 `exposed`。加 `--substeps` 后，`ballSurface` 的 `worstDeltaCord` 和 `worstDeltaAt` 标出最大绘制偏差所属的绳和时刻。

## 如何诊断

在仓库根目录执行以下命令。先运行 `node yoyo.mjs scratch`，用打印的目录替换下面的 `scratch/run-example`，并把 `practice.mp4` 替换为本地 5A 样片；把 `--at 0` 改为要检查的秒数。每条命令成功后再继续。

```text
node yoyo.mjs analyze practice.mp4 -d 5A --length-mode adaptive -o scratch/run-example/adaptive.json
node yoyo.mjs review practice.mp4 scratch/run-example/adaptive.json --report scratch/run-example/adaptive-review.json --at 0 --substeps 8
node yoyo.mjs analyze practice.mp4 -d 5A --length-mode fixed -o scratch/run-example/fixed.json
node yoyo.mjs review practice.mp4 scratch/run-example/fixed.json --report scratch/run-example/fixed-review.json --at 0 --substeps 8
```

在 `straight.review` 找到目标帧对应的股，同时查看 `spanErrorPx` 和 `pathErrorPx`。只有整根最近点误差变小，可能仍是另一股命中了标线。更多细节见[诊断流程](../skills/yoyo-analysis/references/DIAGNOSTICS.md)。
