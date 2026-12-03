# 智能命名引擎

实现为 application/naming_service.py、domain/naming/hash_evidence.py 和 readable_rules.py。UI 只调用服务，扫描、识别和应用在后台执行。

已读取研究工程的 investigate_scene_names.py、name_bgm_scenes.py、clean_bgm_names.py，以及当前/历史映射、可读重命名、verified_name_candidates、source_config_sha256、summary、调查结论、简洁命名说明和 bgm_only/selection.csv。没有导入执行研究脚本，避免固定路径和模块级写文件副作用。

## 算法与证据

FNV 和字符串边界函数沿用经过验证的研究实现，并核对原 wwiser/wfnv.py：字符串先 lower()，UTF-8 编码，初值 2166136261，逐字节先乘 16777619 再 XOR，限制到 32 位。这是 FNV-1，不是 FNV-1a。测试 EV_BGM_Play=2487095916、StateGroup_Master=1819265446。

中文词表与 core_name 从 clean_bgm_names.py 的纯规则提取；未确认的专名保留拼写，昼夜、阶段、未知天气条件保留。没有模糊字符串匹配，不从 MusicTrack 数量推断完整歌曲数。

动态扫描用户指定数据目录的 StreamingAssets/Bin 和 PersistentAssets/Bin 下 .bin，排除研究流程不使用的 ConfigV2Backup 和两个配置 Manifest。没有写死 3189147 或当前七个配置名；Manifest 仍由版本服务哈希。

每个候选保存真实路径、大小、SHA256、构建目录和扫描时间。只读 mmap 扫描 ASCII 字符串，经 Protobuf length-delimited tag/length/边界验证后，以真实 FNV-1 ID 对照 TXTP Event/Group/State。证据保留原文、字符串绝对偏移、tag 偏移、字段号、Hash ID、配置哈希及规则版本。

同一配置内同一字符串可能有大量重复字段。完整原始偏移保存在 naming_configs；各音乐候选保留一条实际有效的代表偏移、出现次数和配置引用，避免给每首曲目重复复制相同的数千条字段。工作台按需加载预览，不在首页启动时读取全部命名证据。

同一 ID 仅大小写不同视为 Wwise 等价；真正不同的小写字符串视为冲突，拒绝自动应用。无法识别可信配置时明确失败，不增加猜测解密算法。

完整匹配要求音乐内部状态与全部给定条件可解析；部分匹配保留未知条件；没有音乐状态则未匹配。当前真实结果为 156 完整、6 部分、1 未匹配，人工锁定状态独立于证据匹配状态。

## 预览、应用与撤销

命名会话以规则、证据和当前候选状态生成指纹，重复预览不增加重复记录。同名建议以 Event、完整条件、内容哈希和稳定资源身份排序，稳定分配版本后缀。

应用必须经预览和 UI 确认。再次验证所用配置 SHA256，并比较当前名称与预览 before 状态；变化后拒绝旧预览。事务更新名称/类别/规则版本并写 before/after 历史，人工锁定或 override 条目跳过，冲突和未匹配不应用。

名称优先级为人工覆盖、已应用自动名、原始可读名、数字/原始身份。沿用 original_name 保存内部名称，新增 original_readable_name 保留初始可读名；不会因撤销丢弃已知内部身份。name_locked 和 match_status 分离。

撤销要求当前状态仍等于该次 after，避免覆盖较新的编辑；应先撤销更新的操作。人工解锁明确释放 override 优先级，历史仍保留。整个服务不重命名 WAV、游戏配置或研究 CSV。

真实逐项回归见 reports/naming_regression_results.csv，历史与重算内部状态无差异。reports/naming_difference_report.json 记录应用、撤销、未知状态与人工名称保护。哈希冲突拒绝和动态构建目录另有隔离测试。
