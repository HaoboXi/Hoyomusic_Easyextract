# 第三方组件与发行记录

本目录记录实际依赖的授权信息，项目自身发行许可证尚未决定。未指定项目许可证不意味着允许闭源分发带 GPL 依赖的成品。

QFluentWidgets / PySide6-Fluent-Widgets：官方仓库提供 GPLv3，随附原文 `QFluentWidgets-GPL-3.0.txt`，保留上游版权。若采用 GPL 路径分发组合程序，需准备对应源代码、修改说明、构建资料及适用许可证通知；若未来计划闭源商业发行，需要核对并取得适用商业授权，或评估替换组件库。本次不替用户确定发行模式。

上游：https://github.com/zhiyiYo/PyQt-Fluent-Widgets ，商业授权说明：https://qfluentwidgets.com/pages/price/ 。该记录用于工程规划，不替代最终发行前对具体组件与使用方式的授权核对。

PySide6 / Qt / shiboken6：Qt for Python 的社区/商业许可体系，相关模块可能适用 LGPLv3、GPLv3 或商业许可。独立包应保留其版权、许可证和动态库替换等适用要求；最终发行需按实际打包模块整理通知。参考 https://doc.qt.io/qtforpython-6/licenses.html 。

NumPy：BSD-3-Clause；Python：PSF；pytest：MIT；pytest-qt：MIT；Nuitka：Apache-2.0；PySideSix-Frameless-Window：以安装发行包的许可证为准。测试工具不属于运行时 UI 功能。

本仓库不复制游戏音频、原始配置或提取工具二进制。独立应用打包结果也不包含用户 9.18 GB 游戏资源。

V0.3 本地独立包额外附带 audscan、vgmstream/DLL 与隔离 CPython 运行时，许可证在 tools/bin/* 和 tools/runtime/LICENSE.txt。wwiser 须用户显式配置；发行限制见 docs/tool_dependency.md。
