# 原研究管线迁移

参考 wwise_extract_v2 的 pipeline、decode_media、restore_events、analyze_wwise、export_bgm_only、prepare_audition，以及上一版 analyze_and_validate。没有 import 带顶层执行副作用的研究脚本。

复用 audscan scan/extract --split、wwiser XML/TXTP、vgmstream -i 有限循环的实际命令。Bank 审计和 protobuf wire 解码作为纯函数迁入。移除固定游戏路径、Build、Bank/BGM 数量及工具环境假设。

参考工程只读用于 SHA256 回归。本次 WEM/WAV 都从选中 PCK 实际生成。Media ID 多内容和来源均保留。旧研究的 163 首 PCM 去重计数不是新管线预设，完整状态差异须待全量确认后验证。

Schema 2 → 3 增加 extraction_jobs/stages/checkpoints/artifacts/errors/imports/objects/txtp，保留已有用户名称、歌单、播放历史及媒体索引。迁移前在线备份，失败事务回滚。V0.1/V0.2 独立包保留。

