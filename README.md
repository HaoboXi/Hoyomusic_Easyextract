# Hoyo Audio Studio V0.4.0

启动：《启动 V0.4.cmd》或 `dist/v0.4.0/run.dist/HoyoAudioStudio.exe`，保留整个目录。实际长路径验收样本可用《查看 V0.4 长路径验收样本.cmd》打开独立测试库。

新增跨进程 OS 提取锁、全局任务状态、独立短工作区、任务拥有的 Junction 输入别名、Python 长路径提交和文件冲突保护。工具仍需首次显式配置已有 wwiser，由内置隔离 Python 执行。

原有 44 项回归保留，共 63 项通过。独立版完成不同安装目录争锁、真实 297 字符输入/270 字符输出、取消恢复、进程终止恢复与工具实际运行验证。

[V0.4 开发报告](docs/v0.4_development_report.md)、[预检报告](docs/v0.4_preflight_test_report.md)、[最新全量计划](reports/v0.4_full_extraction_plan.md)、[全量报告](docs/v0.4_full_extraction_report.md)、[已知限制](docs/v0.4_known_issues.md)。全量实时/最终状态以 [full_extraction_summary.json](reports/full_extraction_summary.json) 为准；完整原始任务日志保留在计划中的 work_root。

本轮全量范围为重新验证的 15 个已安装 PCK；15 个未安装外语包保留 MISSING。使用全新输出任务和隔离用户库，原有 163 首 BGM 及人工名称不被覆盖，命名只生成预览。

已完成 15 个已安装 PCK 全量提取，12,696 个 WAV 与历史参考 SHA256 全部一致。164 个 BGM 播放候选对应 163 份唯一 PCM，命名只生成待审预览。

以下保留历史版本说明：

# Hoyo Audio Studio V0.3.0

启动：`dist/v0.3.0/run.dist/HoyoAudioStudio.exe`，请保留整个目录。也可双击根目录“启动 V0.3.cmd”。

资源提取工作台：选择 Nexus Anima 游戏目录与独立输出父目录 → 首次配置已有 wwiser（由内置 Python 执行）→ 扫描 → 预览计划 → 确认执行。支持逐包/逐媒体检查点、取消恢复、历史日志、校验、SQLite 入库与命名预览；不自动应用名称。

[V0.3 开发报告](docs/v0.3_development_report.md)、[测试报告](docs/v0.3_test_report.md)、[完整提取计划](reports/full_extraction_plan.md)。全量尚未执行，等待用户确认。

V0.2 命名、歌单、导出、播放与资源管理保持可用。以下为此前使用说明：

# Hoyo Audio Studio · V0.2.0

Hoyo 音乐专属提取器：Windows 原生音乐识别与资源管理工具。继续使用 PySide6、QFluentWidgets、Qt Multimedia 和 SQLite，将已经验证的 BGM 配置识别流程接入正式工作台。

## 启动

双击根目录 **`启动 V0.2 独立版.cmd`**，或运行 `dist/v0.2.0/run.dist/HoyoAudioStudio.exe`。移动时保留整个 `run.dist` 目录；无需安装 Python，也没有打包游戏音频。

开发版：

```powershell
cd E:\HOYOmusic_extractor
.\.venv\Scripts\python.exe -m hoyo_audio_studio.main
```

也可双击 `启动 Hoyo Audio Studio.cmd`。数据库、设置、日志、波形缓存默认位于 `%LOCALAPPDATA%\HoyoAudioStudio`，可用 `HOYO_AUDIO_DATA` 指定隔离目录。

V0.1 原程序保留在 `dist/run.dist`。**`启动 V0.1 备份.cmd` 使用独立的 v1 数据库副本**，避免旧程序打开升级后的数据库。开发前源码快照、原数据库和校验记录见 `backups/v0.1.0/`。

## 智能命名

1. 首页分别导入已提取工程和 BGM 文件夹。现有数据库保留了原来的 163 首 BGM 和 12,696 个媒体版本。
2. 打开“智能命名”，选择 BGM 项目和游戏安装目录（或 `*_Data`），点击“扫描配置资源”。目录只读，不固定构建目录或配置文件名。
3. 点击“开始智能识别”，检查建议名称、未知条件、锁定状态和右侧配置/Protobuf/Hash 证据。表格中的建议名称可编辑。
4. 勾选结果，点击“应用勾选结果”并确认。只更新数据库名称，**不会重命名现有 WAV 或游戏资源**。可信匹配批量应用也需确认，并跳过人工锁定、未匹配和冲突结果。
5. 支持编辑并锁定人工名称、历史、撤销和 JSON 报告。解锁会明确释放人工覆盖优先级，原值仍保留在历史中。

“导入已有命名证据”会重新验证实际配置 SHA256、原始字符串、Protobuf 边界及 FNV-1，而不是盲目信任旧 CSV。不能验证时明确失败，不猜测解密。

当前真实回归为 **156 条完整匹配、6 条部分匹配、1 条未匹配**，与原有 162 条内部状态匹配一致。未知天气条件保持未知，内部名称不代表官方曲名。“逃跑刃的追逐”的人工名称受到保护。

## 歌单、导出与资源管理

“我的歌单”支持创建、改名、删除、批量添加、移除、上下移动、整单/随机播放、收藏/最近播放和导出。音乐库右键可批量添加到命名歌单。只保存资源引用，名称和重关联路径会同步解析，删除引用不会删除音频。

导出支持“类别 ___ 名称”“仅音乐名称”“类别目录 / 音乐名称”“名称 + Event ID”“原始文件名”。复制原音频并验证 SHA256，同名版本稳定分配后缀；重复导出会校验并复用相同内容，不覆盖不同内容。

资源管理分两个子页面：

- 快速校验检查存在性、大小、RIFF/WAV 和 PCM 块范围。快速通过仍显示“尚未完整校验”。完整校验由用户主动触发，计算 WAV/WEM/BNK/配置哈希，记录失败、重复内容及 Media ID 多版本，支持取消和报告导出。
- 目录搬迁先预览相对路径和大小/哈希身份，再确认事务更新路径。不确认同名文件身份就不绑定；未找到的保留索引、歌单、名称和证据。
- 版本与快照区分安装版本、资源版本、构建目录及 Manifest 哈希。每次导入保存幂等快照，可比较新增、未出现、内容版本、状态和名称变化；“未出现”不等于游戏删除。

设置页新增默认音量、恢复项目/队列开关、波形缓存容量和占用统计。启动时不自动哈希全部音频。

## 安装、测试、构建

第三方依赖保持 V0.1 已验证版本，没有整体升级。

```powershell
uv venv --python 3.12 .venv
uv pip install --python .venv\Scripts\python.exe -r requirements.lock
uv pip install --python .venv\Scripts\python.exe --no-deps -e .
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe scripts/verify_v02_resources.py
.\.venv\Scripts\python.exe scripts/measure_v02_performance.py --data-dir artifacts/performance-new
powershell -ExecutionPolicy Bypass -File packaging/build.ps1
.\.venv\Scripts\python.exe scripts/verify_standalone_v02.py
```

普通测试使用临时数据；真实资源回归脚本使用本机目录和数据库副本。`scripts/playback_soak.py --seconds 3600` 执行真实墙钟播放检查。详细报告见 `docs/v0.2_test_report.md`、`reports/`，截图见 `screenshots/v0.2.0/` 和 `screenshots/v0.2.0-packaged/`。

提取接口只提供计划与契约，未实现的方法明确报错；本阶段没有运行新解包、解密或原神适配。V0.3 方案见 `docs/game_adapter_interface.md`。

第三方许可说明见 `LICENSES/`。QFluentWidgets 的 GPLv3/商业授权要求继续适用，不应视为已获得闭源发行授权。本软件为独立开发的非官方工具，与 HoYoverse 无隶属关系。
