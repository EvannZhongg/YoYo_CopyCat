# 4A 离绳与自由端

按[分层标定](CALIBRATION.md)建工程。先运行 `node yoyo.mjs scratch`，把下方 `scratch/run-example` 换成返回目录，`practice.mp4` 换成原片。

```text
node yoyo.mjs models --check
node yoyo.mjs observe practice.mp4 scratch/run-example/frames --candidates -d 4A
node yoyo.mjs inspect-calibration scratch/run-example/frames/observations.json --candidates scratch/run-example/frames/candidates.json --frames 0:1
```

先看原片，再按[候选与观测](CANDIDATES.md)核对球心和握点。系绳侧取中指 10，另一手取食指 7。托绳手放开后仍跟踪两手。高抛出画或遮挡时，按前后独立曝光估计球心，写在假设层，评分为 0。按[双杯与球轴](AXLE.md)标定转向，再判搭脱。

## 分开记录球和绳尾

沿材料方向从同一根中指追到绳尾。下表以 R10 起绳、L7 托绳为例，按原片替换手侧和托绳指。L7 是[指面支点](CALIBRATION.md#指面标注)的标定简写。

| 球 | 绳尾 | 标定路线 |
| --- | --- | --- |
| 搭在绳上 | 托住 | R10 → Y0 → L7 |
| 离绳飞行 | 托住 | R10 → L7 |
| 搭在绳上 | 甩出 | R10 → Y0 → FREE |
| 离绳飞行 | 甩出 | R10 → FREE |

查看球槽两侧的出线、承接时的折角和随后的运动。一次投影交叉不足以确认接绳。球离绳时删除中间 Y0，保留球心、球轴和整根绳。再看手指是否带动绳尾，区分手指遮挡、滑移和真正放开。

两端保持时可用[时间线](TIMELINE.md)添加或释放 Y0。绳尾在托绳指与自由点之间切换时，在 hypotheses.json 用 `routes` 代替 `timeline`。相邻采样最多增加或移除一处接触，末端手指也计入。以下片段依次记录离绳、接住、松尾、再离绳和重新捏尾。

```json
{
  "division":"4A",
  "routes":[
    {"startFrame":0,"nodes":["R10","L7"]},
    {"startFrame":5,"nodes":["R10","Y0","L7"]},
    {"startFrame":9,"nodes":["R10","Y0","FREE"]},
    {"startFrame":12,"nodes":["R10","FREE"]},
    {"startFrame":16,"nodes":["R10","L7"]}
  ],
  "guides":{"FREE":[[9,451,305],[11,480,275],[13,448,248],[15,407,261]]},
  "phases":[{"endFrame":0,"phase":"normal","woundM":0}]
}
```

- `FREE` 仅可作末端，须提供 `guides.FREE` 的 `[帧,x,y]` 像素轨迹。在甩出、弧顶、回摆和接回前补键。转弯处的松圈另用具名导向点。绳尾深度先沿用最后一个支点，遮挡时注明估计。导出的 yoyo/3 用三维坐标或指面对象表示绳尾，不写 FREE。
- 无卷绕时保持 normal 和零卷绕。`--raw` 只估计持尾和搭轴，不自动标卷绕。起手放绳、末段卷收确有依据时才在 `phases` 标 throw 或 return。高抛距离不计入材料长度。
- 腿下穿绳先按[身体绕行](CALIBRATION.md#身体绕行)标 `legLifts`。有出入线证据再把 `bodyWraps` 中的 thigh 名称插入对应股。球被手臂或头部挡住时核对 `behind`，与绳股绕行分别标注。

## 重算与验收

按[分层流程](CANDIDATES.md)补齐观测、假设与约束，组装到 project 目录。把 `--at 0` 换成实际搭脱、甩尾或接回的秒数。另试假设时，校验、求解和复核用同一 `--hypothesis`，输出写到新文件。

```text
node yoyo.mjs validate-calibration scratch/run-example/project --video practice.mp4
node yoyo.mjs analyze practice.mp4 -d 4A --calibration scratch/run-example/project -o scratch/run-example/motion.json
node yoyo.mjs validate scratch/run-example/motion.json
node yoyo.mjs summarize scratch/run-example/motion.json --geometry
node yoyo.mjs review practice.mp4 scratch/run-example/motion.json --calibration scratch/run-example/project --substeps 8 --at 0 --report scratch/run-example/review.json
```

按[诊断说明](DIAGNOSTICS.md)核对球轴、指面、可见绳芯和帧间绘制路径。正面查看搭脱时序，侧面复核遮挡与绳尾深度。腿下穿绳时把进入、抬腿、抽出和落脚时刻传给 `--at`，按[身体绕行诊断](DIAGNOSTICS.md#身体绕行)查腰臀和双腿净距。交付时分开注明球离绳、手放尾和估计区间。
