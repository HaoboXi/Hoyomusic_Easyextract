# 架构与复用边界

V0.2 在既有分层内增加 BgmNamingService、PlaylistService、ResourceService、VersionService，纯命名规则位于 domain/naming。工作台、歌单和资源管理作为新增页面；全局播放器继续共享。新数据契约与迁移分别见 game_adapter_interface.md 和 database_migration.md。

`src/hoyo_audio_studio` 是独立应用包，原提取工程保持原位。

| 层 | 责任 |
| --- | --- |
| ui | FluentWindow、页面、表格模型、QPainter 波形；只调用服务 |
| application | ImportService、LibraryService、PlaybackService、ExportService、JobManager |
| adapters/games | 验证已提取目录、定位现有 Nexus Anima 证据；提取接口明确未实现 |
| infrastructure/database | sqlite3 连接、事务、版本化建表、设置存储 |
| config | 独立应用数据目录 |

复用资料来自 `E:\NexusAnima_AnimeStudio_Debug\wwise_extract_v2`：已阅读 `decode_media.py`、`name_bgm_scenes.py` 和实际 CSV/JSON。未导入执行旧脚本，因为它们有模块级路径和写文件副作用。新适配器只读取其输出。

`QMediaPlayer` 和 `QAudioOutput` 在主窗口创建一次，所有页面共享。页面切换不会替换播放器。关闭时持久化队列、模式和音量。

导入、导出、波形采用 `QThreadPool/QRunnable`。每个任务持有取消 Event；SQLite 连接在执行线程内创建和关闭。导入事务整体提交或回滚；失败状态单独记入 import_jobs。关闭窗口先发出取消，定时检查任务结束后再退出，不强制中断文件写入。

PCM 波形按需流式读取，不在启动时读取全部音频。仅保留 1,800 个 min/max 分桶，内存与曲长无关；缓存以实际内容 SHA256、算法版本及桶数命名。切换音频取消前一个任务，并用代号拒绝过期结果。真实波形计算的第一步会读取所选文件计算哈希，可能产生短暂磁盘读取。

全量表格使用 QAbstractTableModel + QSortFilterProxyModel，无逐行 QWidget。当前 12,696 行元数据在内存中，搜索延迟 150 ms 防抖。现阶段不做分页；未来规模扩大时可换 SQLite 分页仓库。

外部工具 audscan / wwiser / vgmstream 在 V0.1 中无需运行。`GameAdapter.extraction_command` 是后续引擎接入边界，当前抛出 NotImplementedError；没有虚假的提取按钮或任务。
