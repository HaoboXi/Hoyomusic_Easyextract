# Schema v1 → v2

Database 读取 PRAGMA user_version，v1 自动升级至 v2，未知更高版本拒绝打开。新库也经过同一升级路径。

迁移前通过 sqlite3 backup API 保存 `library.sqlite3.v1-时间-随机标识.bak`，包括已提交的 WAL 内容。随后 BEGIN IMMEDIATE，逐条执行 DDL/DML；增量迁移不使用会隐式提交事务的 executescript。任意语句失败回滚，保留 v1 和备份。

## 增量结构

- library_projects 增加项目名称、游戏资源目录、构建/资源版本和版本证据。
- bgm_tracks 增加 original_readable_name、auto_generated_name、name_locked、naming_rule_version、match_status；沿用 original_name 和 user_override。
- naming_configs 保存真实配置路径、哈希、版本和取证结果。
- naming_sessions、name_candidates、name_history 保存预览、指纹、应用与撤销。
- resource_locations、resource_integrity_runs、resource_integrity_records 保存位置身份、可信基准和分等级校验历史。
- resource_snapshots、snapshot_items 保存版本/Manifest/配置证据及媒体/播放状态。

沿用 playlists、playlist_items、favorites、playback_history，不重复建表。歌单引用 audio_files.id，改名和重关联不重建引用。已有人工 override 默认锁定，旧 naming_status 保留，新增 match_status 不冒充新扫描已通过。

媒体的项目/Media ID/内容哈希约束不变，六组冲突全部保留。重复导入不覆盖人工名称、锁定和已应用自动名。外部重命名只有在唯一缺失身份与内容哈希相符时才重关联；不能确定时不猜测合并。

资源路径可更新，中文译名不是唯一键。缺乏可信 TXTP 条件的独立文件使用明确的本地身份，保留不同文件引用，不宣称已恢复跨版本场景身份。

## 回归和恢复

真实副本升级前后的 BGM、媒体版本、来源、Bank、收藏和播放历史计数一致，见 reports/database_migration_results.json。测试注入无效 SQL 验证完整回滚，备份仍为 v1。

开发前源码/数据库在 backups/v0.1.0，旧 EXE 保持原位。旧版专用启动脚本设置独立 HOYO_AUDIO_DATA；不要用旧程序打开 v2 数据库。恢复应先退出应用，将备份复制到独立数据目录验证，不能直接覆盖运行中的数据库。
