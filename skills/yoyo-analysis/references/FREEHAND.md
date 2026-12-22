# 5A 配重与单绳标定

新片按[候选与观测](CANDIDATES.md)提取，组别换成 `-d 5A`。沿用[分层字段表](CALIBRATION.md)，下表列出 5A 需要特别核对的内容。

| 文件 | 5A 标注要点 |
| --- | --- |
| `observations.json` | 保留原片 sha256、fps、observations。逐帧分开识别 ball 与 weight，直接看清时才填 `[x,y,评分]`。不要把两个球杯当成两个物体 |
| `hypotheses.json` | 用 observationsSha256 绑定复核后的观测表，division 为 5A。用 cases 表达不同脱手和接回时刻，selected 可指定默认项。takeCandidates 可选 weight。补遮挡点用 `[帧,x,y,0]`。每个 depth 键均含 weightZ。grips 始终跟踪两侧食指 7，按 R、L 顺序记录，即使手已脱绳 |
| `constraints.json` | 用 pixelsPerMeter 和 cordLength 表达尺度与单绳总长。limitPx、limits、lines 的用法与 1A 相同。straightSpans 用 between 指定两个经过 id，股序由编译器解析 |

省略[分层字段表](CALIBRATION.md)里限 1A 或 1A、4A 的字段。配重与球有遮挡依据时，在对应 case 的 [depthOrder](DEPTH.md) 中用 CW 作参照。放开配重不代表轴上放绳，只有确实发生收放才改 phases。

## 配重脱手和接回

从 CW 沿材料顺序追到 Y0。CW 始终是唯一绳头。手指托住的每一股均为可释放的[指面支点](CALIBRATION.md#指面标注)。下例为 15 帧片段的 timeline 值。右食指在第 8 帧脱离，第 14 帧重新接绳，使用新的 id。左食指持续托绳，只写一次。

```json
{
  "start":0,"end":14,
  "visits":[
    {"id":"weight","ref":"CW"},
    {"id":"right","ref":"R7"},
    {"id":"mount","ref":"Y0"},
    {"id":"left","ref":{"type":"support","joint":"L7","along":0.3,"side":"up","evidence":"0–14 帧双股在左食指上缘折返"}},
    {"id":"end","ref":"Y0"}
  ],
  "events":[
    {"frame":8,"action":"release","id":"right"},
    {"frame":14,"action":"pickup","id":"catch","between":["weight","mount"],"ref":"R7"}
  ]
}
```

两次经过球轴分别叫 mount 和 end。若第 9 帧搭轴到左食指这股确实绷直，可以在 constraints.json 的 straightSpans 中写 `{"start":9,"end":9,"between":["mount","left"],"evidence":"9 帧搭轴出线至食指连续绷直"}`。另一股是 `["left","end"]`。局部可见时只描线，按需写[股归属](EVIDENCE.md)。

按[试算步骤](CALIBRATION.md#试算)校验和分析，使用 `-d 5A`。选分支时在校验、分析和复核命令中指定同一个 `--hypothesis 名称`。

## 配重过球与换手

先从连续曝光区分配重拖影与绳芯。配重扫出的亮弧只用于定位配重，不能当作绳股描入 observations。握持配重时，CW 仍是绳头，出绳指节另列为支点。脱手后逐项核实保留的支点。指尖退出双股时，若仍有可辨回圈，用自由折点描述，避免直接相邻的两个 Y0 把回圈压成零长。

在配重和球体投影相交前后分别标出 weightZ 与 ballZ。5A 标定求解固定配重轨迹和球心投影，按相对运动检查两次曝光之间的整段扫掠，在球心标注深度 ±80 毫米内约束前后层次。若层次与绳长冲突，先复核两端身份、拖影中心和过球方向。

按[诊断说明](DIAGNOSTICS.md)分别核对球和配重、手指交接、绳路及球槽。检查 weightTrack.ball 和 weightTrack.head 的最小净距与 reviewIntervals。手掌夹持仍需回看原片。单目推断的轴向、遮挡层次和配重自旋均不能从几何通过推定为真实。
