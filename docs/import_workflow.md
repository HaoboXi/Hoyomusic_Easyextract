# 导入流程与真实字段

导入完全基于已提取资料，不触发解包、解码或重命名。

## 完整工程

读取 `metadata/media_index.csv` 的 media_id、sha256、source_pck、source_bank_id、language、unique_path、codec、sample_rate、channels、duration_seconds、decode_status、wav_path 等真实字段。13,712 条来源按 `(media_id, sha256)` 关联为 12,696 个版本；Media ID 以字符串保存，避免大整数精度损失。

读取 `metadata/decode_results.csv`，以 media_id + 源 sha256 关联输出 WAV 的 wav_sha256、wav_size、output_channels、sample_rate 和 decode_status。输出参数优先于源编码参数。缺失路径标为不可用，搬迁目录时尝试使用所选工程的 wav/ 同名文件。

导入 `bank_index.csv` 与 `event_mapping.csv` 的完整行。`conflicts.csv` 和 `duplicate_content.csv` 是调查参考；版本保留以媒体索引的实际 ID/哈希为准，不将重复内容的不同 Media ID 归并掉。

## BGM 快速导入

从当前目录枚举真实 WAV，读取文件头参数，完整文件名作为显示名（包括人工修改）。分类取文件名 ` ___ ` 前缀，缺失时尝试既有映射。

定位 `reports/scene_naming/bgm_scene_name_mapping.csv`，读取 new_file、music_state、category、status、event_ids、state_conditions_json、config_evidence_json、sha256、duration_seconds、user_name_override。当前映射优先，历史映射和 readable_rename_mapping 仅补充，避免历史记录覆盖人工名称。

以 WAV SHA256 关联 `reports/bgm_only/selection.csv` 的 media_ids、bank_ids、TXTP 路径和渲染参数；同时保存 `source_config_sha256.json`。verified_name_candidates 中相关的配置路径、偏移、protobuf 字段和 hash_id 已嵌入映射的 config_evidence_json，不重复扫描游戏配置。

未知天气条件和未确认状态保留在原始 JSON。162 条状态匹配只代表内部音乐状态，不是官方曲名。没有证据关联时保留实际文件名并标为 filename_only，绝不猜测名称。

## 事务与取消

界面通过后台任务调用 ImportService.run。进度来自实际记录处理数。取消或异常会回滚整次导入，import_jobs 单独记录结果；再次选择目录即可重试。重复导入使用唯一约束和 UPSERT 保留稳定主键，不重建收藏关联。

首次导入不重算全库音频哈希，复用已验证清单。源报告没有可用哈希的独立 BGM 可播放，但其 SHA256 为空，实际波形和导出会按需计算。源文件被外部替换后应重新导入；完整的全库完整性验证 UI 尚未实现。
