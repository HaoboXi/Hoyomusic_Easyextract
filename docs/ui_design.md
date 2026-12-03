# UI 设计

V0.2 保留原布局，新增“智能命名”“我的歌单”“资源管理”。资源管理内部用 Pivot 集成完整性/重关联和版本/快照两个页面；总计 11 个导航入口。命名预览按需加载，修改名称需要确认应用，原始 WAV 不重命名。

遵循 QFluentWidgets 官方 PySide6 Gallery 的 FluentWindow / NavigationInterface 结构。依赖为 PySide6 绑定，未安装其他 Qt 绑定的 Fluent Widgets。

默认简体中文、深色主题、青绿色强调色；支持浅色与跟随系统。Microsoft YaHei UI 10 pt，使用 Qt 的高 DPI 自动适配。最小窗口为 1080×740，主窗口可调整大小。

八个导航页面：首页、游戏管理、资源提取、完整音频库、BGM 音乐库、事件分析、报告、设置。资源提取和事件分析仅显示明确版本规划。

音乐库由搜索筛选工具栏、模型表格和右侧详情分栏组成。详情可隐藏，分栏可拖动。底部播放器为全局共享组件，含播放控制、模式、静音、音量、真实波形、进度和时间。

卡片、表格、按钮、弹窗、设置卡片、导航、滑条和进度条来自组件库。只有 PCM 波形使用 QPainter 自绘，没有伪造数据或网页 UI。

截图由实际运行的 Qt 窗口 `grab()` 生成，见 `screenshots/`。自动化截图和 DPI 启动检测不代替不同物理显示器上的人工可用性验收。

官方参考：

- https://github.com/zhiyiYo/PyQt-Fluent-Widgets/tree/PySide6
- https://qfluentwidgets.com/zh/
- https://github.com/Cheukfung/pyqt-fluent-widgets-template/tree/pyside6

官方 Gallery 源码下载到忽略目录 `.cache/` 并实际启动验证。模板网页在本次网页工具中未能访问，未声称已运行该模板。
