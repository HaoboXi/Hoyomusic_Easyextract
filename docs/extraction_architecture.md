# 提取架构

统一调用链：ExtractionEngine → ExtractionOrchestrator → ToolRegistry / QProcess。适配器执行入口也委托同一 Engine。UI 仅提交后台任务并接收结构化事件，外部工具禁止在 GUI 主线程运行。

NexusScanner 读取真实 AudioManifest protobuf 和下载清单、PCK 包头、大小、xxh64、SHA256、语言与版本证据；未知格式显式报告。

管线：audscan 逐 PCK 解析与源切片核对 → 逐 Bank 结构校验及内嵌 WEM → Media ID/SHA256 内容版本和全部来源 → wwiser 跨 Bank XML/HIRC/TXTP → vgmstream 元数据及有限循环 PCM → 完整性校验 → ImportService 单事务入库 → BgmNamingService 命名预览。

Bank、WEM、对象 JSON、XML、TXTP、媒体选择表和事件映射均保留。外部源、程序静音、多版本歧义不冒充普通媒体文件。BGM 从 MusicTrack/Segment 组合筛选，排除 CAkSound，实际长度至少 30 秒；仍为可试听候选，不保证官方完整曲目。不同条件即使相同 PCM 也不去掉。

输出按游戏/实际 Build/UUID 隔离。Windows Job Object 负责工具进程树清理，命令使用参数列表和独立工作目录。stdout/stderr 全量写磁盘，UI 日志限制长度。同一应用进程只允许一个提取任务。

SQLite 的 extraction_objects 保存 Event/Action/Sound/MusicTrack/MusicSegment 原始 HIRC 字段，extraction_txtp 保存每个 TXTP 的路径、哈希及实际处理状态；二者与业务入库同事务提交。
