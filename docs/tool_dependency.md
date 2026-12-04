# 工具依赖与许可证

Python 3.12.11、PySide6 6.12.1、Fluent 1.11.3、Nuitka 4.4.1；新增 xxhash 4.1.0 已锁定。实测 audscan 0.1.0、vgmstream r2168、外部 wwiser v20260808。每任务记录真实工具版本、文件和关联依赖哈希。

独立目录包含 audscan、vgmstream/DLL、隔离 CPython 及许可证。内置 Python 的 _pth 只指向自身 Lib/DLLs，不依赖系统 Python 或 site-packages。开发准备脚本 scripts/prepare_extraction_tools.py 使用本机已验证工具，打包不复制 local-tools.json。

wwiser 本机副本未附明确再分发许可，独立包不包含它。首次在“工具配置”选择已有且有权使用的 wwiser.py/.pyz 或 CLI；脚本由内置 Python 执行。缺少工具允许扫描，拒绝计划执行。这是当前首次运行所需的额外配置。

工具保留原许可证：audscan GPL-2.0 及 licenses；vgmstream COPYING 与依赖声明；CPython LICENSE.txt。Qt/Fluent 等见 LICENSES。公开分发前还需整理 GPL 对应源码及全部依赖通知；本地打包验证不代表公开发行许可已核准。

上游：https://github.com/bnnm/wwiser ，https://github.com/vgmstream/vgmstream/blob/master/COPYING 。
