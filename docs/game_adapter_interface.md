# V0.3 提取引擎边界

contracts.py 定义 GameIdentity、PackageReference、ExtractionOptions、ExtractionPlan、ExtractionResult 和 GameAudioAdapter 协议。NexusAnimaAdapter 支持只读游戏识别、包发现、Manifest 证据、计划及已有结果读取；execution_supported=False，extract_audio/extraction_command 明确报未实现。

| 已调查脚本 | 实际契约与副作用 |
| --- | --- |
| pipeline.py | 固定 DATA/O/OLD/工具路径；baseline 验证 PCK/旧成果；audscan scan/extract；按包 checkpoints/*.pck.json；index 汇总 Bank/Media/冲突 |
| decode_media.py | wem_unique 输入；vgmstream 元数据与 PCM 解码；media/decode 检查点；media_index、decode_results；临时文件、帧数、哈希、磁盘余量和失败 |
| restore_events.py | 依据来源选择 loose-media 冲突版本；wwiser 合并 XML/生成 TXTP；历史和新 TXTP 经 vgmstream 有限完整解码；独立日志和检查点 |
| analyze_wwise.py | 流式读取 XML，提取 HIRC/Event/Action/容器/Media 与音乐结构；结构可达不等于全部分支同时播放 |
| final_verify.py | 汇总真实输入、输出、历史恢复、重复内容、解码与哈希；生成 final_summary 和一致性清单 |
| prepare_audition.py | 音乐 TXTP 循环元数据、music_txtp_index 和少量真实试听样本；MusicTrack 不自动视为完整歌曲 |
| write_reports.py | 基于真实索引/检查点生成 Markdown/CSV，存在模块级执行和固定路径写操作 |

已读取这些研究模块，未 import 执行，也未重写 audscan、wwiser、vgmstream。不能把带模块级写操作的脚本直接导入 GUI。

## 接入设计

detect_game 返回明确支持的身份；discover_packages 发现已安装包；scan_manifest 保存来源/哈希并保留未知版本。计划必须隔离输入/输出，返回可审阅阶段。

V0.3 建议使用 QProcess 阶段执行器，显式接收源目录、输出、工具位置、语言等参数，输出 JSONL 进度（阶段、done/total、资源身份、错误码、日志路径），统一取消、超时、检查点和重试。错误必须失败，不能吞掉并伪造成功。

输出至少兼容 media_index、bank_index、event_mapping、decode_results、selection 和命名证据。验证后由 ImportService 入库，再调用 BgmNamingService 生成预览并保护人工名称。

不同游戏实现同一协议，原神只预留扩展。测试使用临时包路径和数据契约验证计划、输入/输出隔离和明确未实现的执行路径，没有假成功提取结果。
