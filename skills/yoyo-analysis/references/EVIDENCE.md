# 逐线拟合与独立复核

先在原片描出各段可见绳芯。若需保留一部分线做独立复核、减弱某条线的拟合影响，或明确一条曲线属于哪一股，给这一帧的 `observations` 行加 `lineHints`。下例是一个局部观测片段，坐标仅示意。

```json
{
  "frame": 116,
  "status": "partial",
  "lines": [
    [[252,682],[268,674],[325,653]],
    [[262,686],[326,687]],
    [[266,692],[336,697]]
  ],
  "lineHints": [
    {},
    {"use":"review","span":0,"evidence":"两侧出线口与第 0 股相连，留作独立复核"},
    {"use":"fit","weight":0.4,"evidence":"拖影较重"}
  ]
}
```

- `lineHints` 与 `lines` 同序、等长，索引从 0 开始。没写 hints 或单项填 `{}` 时默认参与拟合，权重 1，按整绳找最近点。调整折线顺序时同步移动对应的提示。
- `use: "review"` 不带 weight。求解器不会用这条线拟合、自动锁直股、调整深度或指面，也不会强制线位达标。验收时仍核对。要做独立评估，先确定留出的线，避免用它反推 guides、直股、球位或阈值，再用相同标定重新分析和复核。
- `use: "fit"` 的 `weight` 大于 0 且不超过 1。它调整自由绳段的软拟合和 partial 指面配准评分，低于 1 的线不能触发自动直股锁定。降低权重不会放宽 visible 的像素容差。uncertain 中的非空线也可能参与动力学，完全不希望影响求解时明确填 review。
- `span` 表示本帧从绳头起的零基物理股序，指定时必须给非空 `evidence`。按两端及每次经过的手指、球轴、配重计数，arm、自由折点和指面圆弧不另增股。例如 `R10 Y0 L7 Y0` 的第 1 股和第 2 股各自独立。确认归属后拟合和源帧检查限定在对应股内，直股自动匹配仍需满足长度、覆盖和直线条件。遮挡造成断线时，多条线可以同属一股。归属不清就省略 span，不要为通过验收猜测股序。修改路线后重新核对股序。

## 如何验收

沿用[诊断说明](DIAGNOSTICS.md)中的 analyze 与 review 流程。对混合 fit 和 review 的 visible 帧，求解时只强制参与拟合的标线到回投的单向限差。验收时使用全部观测，仍检查遮挡外多余线段。全部标为 review 的 visible 帧也要完整填写 limit 和 masks。

- `sourceFrames[].lineEvidence[]` 在指定 hints 时给出标线索引、用途和整绳误差 `pathErrorPx`。指定股序后另给同股误差 `spanErrorPx`，范围从一个支点到下一个支点，包含支点附近的贴指弧。此时 `edges` 对应项采用同股误差。与 straight 里裁掉贴指段后比较直股的方法有别。
- 逐线 `passed` 只检查 visible 的正向限差，整帧 `passed` 还包含反向检查。支点序列与标定不符时，指定股的 `reason` 为 `routeMismatch`，同股误差和逐线判定留空，visible 帧不能通过。先查看 `supportAudit`。
- 有留出标线时，`coverage.reviewOnly` 列出留出线数、涉及帧数、可判断正向限差的线数和超限线数。partial 和 uncertain 只有误差，不能当作双向通过。
- `player` 的重采样路径没有逐股身份。涉及指定股的配对采样仅给出 `pathPassed`，`passed` 留空且 `reason` 为 `spanUnavailable`。逐股结果看源帧。
