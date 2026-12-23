# AGENTS.md

本文件约束在本仓库工作的 Agent。目标：让同一份代码在 Windows、macOS、Linux 及后续不同分发形态下用统一入口开发和打包，并防止组别约束、平台判断和运行时清单在多处重复维护。

## 1. 命令与平台边界

- 源码操作统一使用跨平台入口 `node yoyo.mjs ...` 形式，不在文档、Skill、脚本中直接调用系统命令；临时目录统一用 `node yoyo.mjs scratch`。
- 代码中定位文件用 `pathlib` / `path.join` / POSIX 相对路径，禁止硬编码盘符、绝对路径、反斜杠分隔符或平台可执行文件名。调用 `node`、`uv`、`npm` 时只允许在入口层做平台分支。
- 平台差异集中在这几处，其他模块不得出现 `sys.platform`、`os.name`、`process.platform` 等判断：
  - `yoyo.mjs`：环境创建、`npm` 在 Windows 的 shell 差异、命令转发；
  - `requirements.txt`：用 PEP 508 环境标记（`sys_platform`、`platform_machine`）选择平台依赖；
  - 打包脚本只接受入口提供的目标、运行时路径、后缀、安装器参数和参数化输出目录。Windows 安装向导和系统集成集中在 `installer.iss`，禁止卸载用户数据或工作区。构建和验包分别使用 `node yoyo.mjs package` 和 `node yoyo.mjs verify-package <安装包>`。
- 不把 `.venv/`、`node_modules/`、`dist/`、`data/`、`scratch/`、测试视频、打包产物提交或跨系统拷贝。跨平台协作时各系统分别执行 `node yoyo.mjs setup`。
- 新增平台或分发形态时，优先增加适配层（入口参数、依赖标记、打包目标配置），不要复制核心求解、检查或前端逻辑。

## 2. 组别能力单一来源

`models/manifest.json` 的 `divisions` 是组别能力的唯一来源：
- 禁止在求解器、检查、前端、接口中按 `"1A"`、`"3A"`、`"5A"` 字面量重复判断已有能力；用 manifest 字段或明确的能力 helper。确需组别特例时可集中到一个小函数或 manifest 可扩展字段，并写明原因。
- 禁止由球型反推组别；球半径、球壳轮廓、球槽参数一律从当前 `division` 的 `profile` 取。不得新增 `ball_radius("1A")`、`manifest.profiles.butterfly` 这类写死 1A/蝴蝶球的做法。
- 同一物理约束只实现一次：
  - 材料长度与 `wound`/`unresolved` 的关系：协议校验在 `motion.py`，求解在 `cord.py` / `length.py` / `surface.py`，播放插值在 `web/cord.js`。不要在检查、前端或脚本里再写一套独立判定。
  - 收放状态（normal/throw/return）与卷绕插值只在 `phase_schedule` 定义；不要在调用方重复实现。
  - 自由端/配重、接触变化、指面绕行、球槽表面绘制分别以 `counterweight`、`one_contact_change`/`contact_id`、`surface.py`、`groove.js` 为唯一实现；新组别优先复用这些能力。
- Python 与 JS 共享的常量（绳径、指半径、球槽比例、头半径等）只从 `models/manifest.json` 读取，不在两侧各写一份魔数。两边都需要同一语义的算法时，以契约测试锁定一致性。

## 3. 安装版与本机状态

- 所有运行时子命令由 yoyo.py 统一解析。安装版使用随包的 yoyo 可执行文件和采样运行时，禁止依赖用户另装开发工具。
- package.json 是应用版本的唯一来源。更新清单从最终产物生成，检查在服务就绪后异步执行，不阻塞离线使用。
- 使用 copycat.runtime 区分只读资源、可写安装目录、配置和工作区。临时令牌只在本机服务与 CLI 间使用，不放进前端、提示、Skill 或日志。
- 仅 resources/examples/ 中明确选定的组别原片、动作与对应标定可作为默认发行资源。只在首次启动导入，按普通记录管理。禁止从私人库自动收集素材。
- calibrations/ 只跟踪与发行样例或仓库回归素材匹配的标定，个人标定保留在本机。更换样例时按原片摘要同步审核要跟踪的标定文件。
- 用户界面默认中文，中英文本及预装步骤同步维护，切换语言不改动作文件。

## 4. 协议与数据

- 当前唯一协议是 `yoyo/4`。不保留、不读取、不输出旧版本及旧字段格式，不做兼容分支或“以后可能有用”的兜底，若协议变更需升级协议号。
- 标定字段与跨字段校验以 `calibration_spec.py` 为准，求解器只消费规范化后的 `plan`/`spec`；不要在 `calibration.py` 或物理模块重复校验标定结构。
- 协议或标定结构变化时，同步更新 Python 模型、JS `expandMotion`/渲染、Skill 参考文档和测试；旧动作文件按新版本重新生成或迁移，不做兼容读取。

## 5. 代码设计与冗余

- 保持现有分层：`analysis/` 观测与重建、`rig/` 骨架与手、`physics/` 几何/绳/碰撞、`checks/` 诊断与验收、`web/` 渲染与采样；跨层只向下依赖，资源路径用 `ROOT`。
- 不新增不必要的抽象、包装或插件机制；只有出现第二个真实调用方时才提取共享函数。
- 删除死代码和过期路径，而不是保留注释或兼容分支：
  - 未被引用的函数、常量、导出、旧实验分支、旧版协议兼容代码应直接删除；
  - 已被 manifest/兼容层取代的硬编码列表、重复常量、重复几何公式应删除；
  - 但不要仅凭静态 grep 判定 FastAPI 路由或 JS 模板回调未使用（例如 `server.py` 的 `/api/calibration-schema` 经装饰器暴露）；改动能被 `node yoyo.mjs test` 和接口测试覆盖才删除。

## 6. Skill 与文档

- `skills/yoyo-analysis/SKILL.md` 及 `references/` 只能给 Agent 跨平台可执行的流程：源码模板使用 `node yoyo.mjs ...`，安装版由 configure 替换所有页面的命令前缀并写入绝对工作目录。中间产物进入该工作区的 scratch/ 或 replays/，最终结果通过校验和复核后用 publish 直接发布，无需确认；不写交互式命令、环境激活或平台专用语法。
- 修改协议、命令、打包方式、组别能力或约束时，同步更新 `README.md`、`docs/development.md`、相关 `docs/*.md` 与 Skill 参考；不要描述尚未实现的功能。
- 文档中的示例路径用相对项目根目录的写法，文件名和组别示例保持可替换；不写只适用于某一操作系统的路径或参数。
