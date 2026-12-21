# 1A 标定制作与试算

5A 复用下文的采样和观测表规则。配重轨迹、手指和绳路按 [5A 标定](FREEHAND.md) 填写。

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
| `name`、`division` | 片名、`"1A"`。系绳端从首条绳路读取 |
| `ball` | 与观测等长，每帧一个 `[x,y,评分]`。无直接观测时给估计位置，评分为 0 |
| `grips` | 关键帧列表，每行 `[帧,Rx,Ry,Lx,Ly]`。按原片骨架记录，系绳手取中指 10，另一手取食指 7。交叉时仍按 R、L 排列 |
| `pixelsPerMeter`、`cordLength` | 用清晰球径和肩宽交叉估计像素/米，用拉紧帧沿实际各支点估计整绳米数，计入轴上余量 |
| `depth` | 每项如 `{"frame":0,"shoulderYawDeg":28,"rightZ":0.43,"leftZ":0.32,"ballZ":0.49}`，正角表示右肩更靠近镜头，Z 用米 |
| `axle` | 如 `{"axis":[0,0,1],"evidence":"首尾清晰帧端面近圆","turns":[]}`。实际填写帧号和依据。连续独立曝光支持转向才加 `{"start":10,"end":16,"axis":[1,0,1],"evidence":"杯口持续转向右侧"}`，区间递增且不重叠 |
| `routes` | 如 `[{"startFrame":0,"nodes":["R10","Y0"]},{"startFrame":12,"nodes":["R10","L7","Y0"]}]`。按原片观察选择 R10 或 L10 起绳，全片固定。第 0 帧起按顺序经过各节点，延续到下一项 |
| `steps` | 如 `[{"startFrame":0,"title":"放球","note":"右中指系绳，左手张开。"}]`，从 0 开始 |

按动作选填以下约束。

- **收放与交接**。`phases` 从 0 起，每项如 `{"endFrame":0,"phase":"normal","woundM":0}`，后续状态描述截至这一帧的区间，卷绕量线性插值，末项后恢复常态。用 `{"type":"releaseGuide","anchor":"L7"}` 或同结构的 `Y0` 节点表示接近或脱离时的自由点。若轴到指再回轴，`fingerReturns` 每项含 `start,end,joint,side,evidence`，出槽方向沿轴向与径向的叉积时 `side` 取 1，反向取 −1，路线以 `Y0 R8 Y0` 等收尾，避开描线及绕臂区间。
- **折点与松圈**。`guides` 按名称给出 `[[帧,x,y],…]`，在 `routes` 中引用。共享三维折点才重用名称，投影相交则各自独立。`curves` 列出松圈控制点名称。`traced` 每行 `[起帧,止帧,允许位移像素]`，实测区间不混用自动曲线、绕臂和释放点。可在 `guideDepthMm` 写 `[[帧,{"点名":相对球心Z毫米}]]`，只用于实测区间的自由点。
- **配对**。`paired` 每行 `[起帧,止帧]`，全段为 `visible`，逐帧折线条数、顺序、方向、点数和遮挡圆一一对应。换层或遮挡突变就断开。配对只提供帧间插值参考。
- **局部姿势**。`handYaw`、`elbows` 按 L/R 分别列出 `[帧,度]`、`[帧,x,y,权重]`。`fingerPoses` 每项含 `digit`（如 `LThumb`）、`evidence` 和 `keys`。每行 `[帧,指根,第二点,第三点,指尖]` 的四点均为相对手腕的三维毫米坐标，仅用于该段未挂绳的手指。
- **绕臂**。`behind` 每行 `[起帧,止帧,手侧]` 指定球在臂后。`armContact` 用 `[帧,从肘到肩的比例,袖面偏转度]` 定义托绳侧的 `arm` 点。`armSide` 用 `[起帧,止帧,三维避让向量,额外间距米数]`。`armTransfers` 每项按 `start < lift < contact < release` 给出开始、提绳、触轴、脱臂的帧号。以 R10 起绳为例，触轴前后路线由 `R10 arm L7 Y0` 变为 `R10 Y0 L7 Y0`。

将候选标定另存为 `$out\calibration.json`。用 `& $py -X utf8 yoyo.py calibration-schema` 查看结构。先运行以下校验。省去 `--video` 只检查字段、引用和区间，不核对原片。可选的精简命令仅合并相邻相同路线并省略默认收放状态，保留重复曝光。

```powershell
& $py -X utf8 yoyo.py validate-calibration "$out\calibration.json" --video $video
if ($LASTEXITCODE) { throw "标定无效" }
& $py -X utf8 yoyo.py compact-calibration "$out\calibration.json" -o "$out\compact.json"
```

用 `& $py -X utf8 yoyo.py analyze $video -d 1A --calibration "$out\calibration.json" -o "$out\candidate.json"` 试算。将 `$motion` 指向试算结果后复核。绳长不可达、接触跳变或线位超限时，依次检查尺度和球心、出线位置、漏边、接触顺序与收放。保留真实遮挡和测量容差，不靠虚构卷绕、放宽阈值或调整球轴消除报错。可复用的定稿存入 `calibrations/<小写 SHA-256>.json`，保留既有版本，避免未经核对替换同源标定。回到上面的检查步骤，用定稿重新分析并验证。

