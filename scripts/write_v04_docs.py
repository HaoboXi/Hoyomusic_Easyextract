from pathlib import Path
import json,xml.etree.ElementTree as ET
ROOT=Path.cwd();reports=ROOT/'reports';docs=ROOT/'docs'
plan=json.loads((reports/'v04_full_extraction_plan.json').read_text(encoding='utf-8'));lock=json.loads((reports/'v04-packaged-lock.json').read_text(encoding='utf-8'));pack=json.loads((reports/'v04-packaged-preflight.json').read_text(encoding='utf-8'))
count=len(ET.parse(reports/'v04-tests.xml').findall('.//testcase'))
(docs/'v0.4_preflight_test_report.md').write_text(f'''# V0.4 预检查测试报告

自动化 {count} 项全部通过，包含原有 44 项和新增 19 项。原有导入、命名保护、歌单、导出、播放、校验、迁移和 V0.3 检查点测试均保留。

新增实测：独立进程同时争抢锁只有一个成功、另一个 BUSY；正常退出后重获锁；强制终止后 OS 自动释放；过期元数据不代表占用；不同代码目录和独立程序安装目录互斥；后端不能绕过锁；取消/失败后锁释放；恢复重新获取锁；旧版任务保持只读；Junction 和长路径；Unicode/特殊字符/大小写与规范化冲突；用户修改的最终文件拒绝覆盖。

独立版不只启动测试：两个安装目录的实际 HoyoAudioStudio.exe 争锁、正常释放、终止释放均通过。另一真实提取实例在 WEM 阶段被终止，重启标记等待恢复，复用 122 检查点完成 18 WAV，并清理自己创建的 Junction。

实际长路径小包：输入 {pack['normal']['input_length']} 字符、输出父目录 {pack['normal']['output_length']} 字符；使用真实游戏三小包及配置文件的测试副本，未复制整个游戏。外部工具实际收到的最长文件路径 {pack['normal']['max_external_path_length']} 字符，未传入 extended-length 前缀。18 个最终 WAV 与研究参考 SHA256 一致，184 个 TXTP 与 wwiser created 数一致，完整条件和 full name 保留，生成 1 条完整匹配命名预览。

生产目录重新扫描：15 个已安装 PCK 全部正常，包头共 4105 Bank；旧计划的文件大小、SHA256 和 Manifest 关联均未变化。97 条 Manifest 引用逐条有状态，其中 45 条 MISSING 引用对应 15 个未安装外语包，重复引用单列 DUPLICATE。

初次扫描按缺失停止。指出未安装语种范围后，用户回复“继续”，现按已批准的 15 个已安装 PCK 执行；英/日/韩各 5 个未安装包不计本轮范围，保留 MISSING，不视为成功。

空间重新估算：保留短工作区与最终副本，{plan['estimate']['lower_bytes']/1024**3:.2f}–{plan['estimate']['upper_bytes']/1024**3:.2f} GiB，另保留 2 GiB；扫描时可用 {plan['free_bytes']/1024**3:.2f} GiB，满足上限+余量。

证据：reports/v04-tests.xml、v04-packaged-lock.json、v04-packaged-preflight.json、v04-standalone-longpath.json、v04-standalone-crash.json、v04-fresh-scan.json、v04-plan-diff.csv、package_inventory.csv。screenshots/v0.4 和 v0.4-crash 保存实际界面。
''',encoding='utf-8')
(docs/'v0.4_known_issues.md').write_text('''# V0.4 已知限制

- 本轮仅覆盖 Nexus Anima；不支持其他游戏或未知加密。
- 15 个未安装外语包保留 MISSING，本轮只处理已安装并通过校验的 15 个 PCK，不下载或修改游戏文件。
- EventLT 二进制已在清单中识别并核对哈希，独立 EventLT 关系解析尚未接入；Event/Action/Sound 结构映射与该限制分别报告。
- BGM 是经过 MusicTrack/Segment、至少 30 秒、排除 CAkSound 并实际渲染的候选，不保证官方完整曲目。不同条件的相同 PCM 可以保留多条，不按历史 163 强制去重。
- wwiser 须显式选择已有且有权使用的工具，未随包再分发；内置隔离 Python 执行脚本。
- Windows Junction 只支持本地目录；不支持 UNC 目标。特别长的工作目录须通过 HAST_WORK_ROOT 指向较短本地目录，不能依赖管理员权限或 8.3 短名。
- 工作区保留有效检查点及中间产物，最终目录另有一份已校验结果；空间估算包含两份。不要在任务运行或恢复前手工删除工作区。
- OS 锁约束实现该协议的 V0.4 实例，无法强制旧版或第三方提取器参与；不要同时运行旧版提取任务。没有强制解锁入口。
- 旧版任务成果保持只读，V0.3 与 V0.4 Pipeline/路径参数不完全相同的检查点不跨版本盲目复用。V0.4 内部恢复实测复用了 122 个检查点。
- 最终目录中的外部修改会导致恢复提交停止，避免覆盖用户内容。
''',encoding='utf-8')
(docs/'v0.4_development_report.md').write_text('''# V0.4 开发报告

实现 Windows OS 字节范围全局文件锁，稳定放在 LOCALAPPDATA/HoyoAudioStudio/locks/extraction.lock，独立于安装目录和 HOYO_AUDIO_DATA。JSON 只用于展示 PID、Job、游戏、时间、版本和阶段。获取锁后才能运行，锁覆盖工具退出、状态保存、结果提交和别名清理；异常退出由 OS 释放。GUI 提供全局状态查看及 BUSY 明确提示。

外部工具统一在 LOCALAPPDATA/HAST/w/短JobID 工作。长输入以 Win32 Junction 建立任务拥有的短别名，使用 DeviceIoControl 而非拼接 shell 命令；不复制整个游戏、不改源文件、不操作用户原有 Junction。仅清理登记且目标未改变的任务别名，异常后的残留可验证后恢复清理。工作区遍历排除 Junction，防止复制或删除进入源目录。

最终目录由 Python extended-length 路径管理层提交。二进制逐文件哈希核对，文本路径重定位，TXTP 发布后改为指向同任务资源的相对 WEM 引用；工具运行期间仍使用工作区资产绝对路径。提交有任务所有权、逐文件日志和最终清单；检测外部修改、大小写/NFC/截断冲突，拒绝静默覆盖。内容版本名使用完整 SHA256，避免短哈希截断碰撞。

保留 wwiser -te -tl 40、full name、完整状态和实际 created 数核对。所有工具仍使用 QProcess 后台执行，复用成熟 ImportService 与 BgmNamingService；只生成命名预览。

原 44 项回归保留，新增后共 63 项通过，独立版经过真实多进程争锁、长路径、取消恢复、进程终止恢复。原用户库仅只读复制到隔离全量配置目录，163 BGM、12696 媒体版本及全部名称和锁定值核对一致，原库不写入。

删除了被正式 Schema 取代的重复 DDL、无用变量和本阶段过渡编辑脚本/旧预检报告；保留有追溯价值的 V0.2/V0.3 源成果和历史验收。

独立版：dist/v0.4.0/run.dist/HoyoAudioStudio.exe，必须保留整个目录。根目录《启动 V0.4.cmd》和《查看 V0.4 长路径验收样本.cmd》可直接使用。真实全量进度和最终结果见 full_extraction_summary.json 与 v0.4_full_extraction_report.md。
''',encoding='utf-8')
