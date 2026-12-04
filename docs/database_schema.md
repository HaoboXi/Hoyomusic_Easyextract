# SQLite Schema

当前版本为 Schema v2，增量字段、命名历史、完整性和快照结构见 [database_migration.md](database_migration.md)。以下保留 V0.1 基础表的设计记录；基础媒体约束和主键未重建。

`PRAGMA user_version` 记录版本。v0→v1 在事务内建表；未知版本拒绝打开，后续升级应添加逐版本迁移，禁止直接覆盖旧数据库。

| 表 | 内容 / 唯一约束 |
| --- | --- |
| games | 游戏标识；当前 nexus_anima |
| library_projects | 资源根目录唯一；类型 full/bgm、游戏版本（未知）、最近导入时间 |
| packages | 项目 + PCK 名称 |
| banks | 项目 + Bank ID + 内容 SHA256；原始行 JSON |
| media_assets | 项目 + Media ID；项目本身限定游戏与资源范围 |
| media_versions | asset_id + payload_sha256，保存源编码和音频参数 |
| media_sources | 版本 + PCK + Bank + 语言 + WEM 路径，保留所有来源 |
| event_mapping | 项目 + 原始规范化 JSON，保存全部事件关系 |
| audio_files | 项目 + 实际路径，WAV SHA256、大小、音频参数、可用性、解码状态 |
| bgm_tracks | audio_id 唯一；磁盘名称、内部状态、类别、Event IDs、人工命名、Media IDs |
| name_evidence | track_id + 来源；映射、配置偏移、组/状态、配置哈希、TXTP 选择依据 |
| import_jobs | 开始/结束、完成/失败/取消、错误 |
| favorites | audio_id |
| playlists / playlist_items | 为持久化命名歌单预留；当前全局队列保存在 app_settings |
| playback_history | 音频关联与播放时间 |
| app_settings | JSON 设置、主题、音量、队列 |

所有资源归属关系使用外键并启用 ON DELETE CASCADE。移除项目只删索引，不删除任何源文件。WAL 模式支持导入时读取已经提交的内容。数据库不保存音频二进制。

当前目录作为资源快照边界；游戏更新后建议导入独立版本目录。重新导入采用 UPSERT，不按 Media ID 覆盖其他内容。尚未提供自动识别游戏版本和消失资源的全库同步删除。

同一资源路径对应一个 audio_files 记录；当前提取工程的 WAV 名包含 ID 与哈希前缀，因此六组冲突不会合并。源 payload_sha256 和 WAV sha256 分开保存，不能相互替代。

## V0.3 Schema 3

新增 extraction_jobs、extraction_stages、extraction_checkpoints、extraction_artifacts、extraction_errors、extraction_imports；extraction_objects 保存完整 HIRC 字段（按任务/Bank/对象/类型幂等），extraction_txtp 保存 TXTP 文件哈希和处理状态。原有业务表保留。详见 checkpoint_recovery.md。
