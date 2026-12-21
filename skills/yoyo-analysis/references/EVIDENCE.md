# 逐线拟合与独立复核

先描原片。第 116 帧的 observations.json 行可以这样写。

```json
{"frame":116,"status":"partial","lines":{
  "top":[[252,682],[268,674],[325,653]],
  "mid":[[262,686],[326,687]],
  "low":[[266,692],[336,697]]
}}
```

在 hypotheses.json 对应的 case 内写归属，使用该帧沿材料顺序相邻的两个支点 id。设 tie 为系绳端，mount 为第一次搭轴。arm、折点和贴指弧不增加股序。重复经过同一实体使用不同 id。遮挡造成的断线可以多条归于同一股。归属未知时省略，默认匹配整绳。

```json
{"assignments":[{"frame":116,"line":"mid","between":["tie","mount"],"evidence":"两端出线口连向系绳端和第一次搭轴"}]}
```

在 constraints.json 写拟合与留出规则。只列改变默认值的线。每个文件内的同一帧同一线名只写一项。编译时按最终路线检查支点是否相邻，标线不存在或支点已脱离会报错。更新观测表后重新核对引用和 observationsSha256。

```json
{"lines":[{"frame":116,"line":"mid","use":"review"},{"frame":116,"line":"low","weight":0.4}]}
```

- review 不带 weight。留出线不参与拟合、自动锁直股或指面修正。先划定留出集，不用它反推 guides、姿态、球位或阈值。
- fit 默认权重 1，允许范围 (0,1]。低权重减弱软拟合和 partial 指面配准，不能触发自动锁直股，也不会放宽 visible 的容差。uncertain 中的非空线也可能参与动力学。

## 如何验收

沿用[诊断说明](DIAGNOSTICS.md)中的 analyze 与 review 流程。对混合 fit 和 review 的 visible 帧，求解时只强制参与拟合的标线到回投的单向限差。验收时使用全部观测，仍检查遮挡外多余线段。全部标为 review 的 visible 帧也要提供 constraints 的 limitPx 或 limits 以及观测中的 masks。

- `sourceFrames[].lineEvidence[]` 在指定 hints 时给出标线索引、线名 lineId、用途和整绳误差 `pathErrorPx`。指定股序后另给同股误差 `spanErrorPx`，范围从一个支点到下一个支点，包含支点附近的贴指弧。此时 `edges` 对应项采用同股误差。与 straight 里裁掉贴指段后比较直股的方法有别。
- 逐线 `passed` 只检查 visible 的正向限差，整帧 `passed` 还包含反向检查。支点序列与标定不符时，指定股的 `reason` 为 `routeMismatch`，同股误差和逐线判定留空，visible 帧不能通过。先查看 `supportAudit`。
- 有留出标线时，`coverage.reviewOnly` 列出留出线数、涉及帧数、可判断正向限差的线数和超限线数。partial 和 uncertain 只有误差，不能当作双向通过。
- `player` 的重采样路径没有逐股身份。涉及指定股的配对采样仅给出 `pathPassed`，`passed` 留空且 `reason` 为 `spanUnavailable`。逐股结果看源帧。
