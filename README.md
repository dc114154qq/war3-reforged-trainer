[中文](README.md) | [English](README.en.md)

# 魔兽 3.0 修改器 · 2.3.0

魔兽风格桌面界面，支持单位、技能、物品、资源与批量修改。套装方案可以保存和恢复装备、天赋及 30 格背包物品，支持多英雄一键操作和导入导出。还可补齐地图定义、提取存档、检索与导出自定义地图数据和科技，并将经典火龙菜单写进地图副本，在游戏内独立使用。

## 下载使用

从[个人网站](https://twomengxi.xyz/trainer/)或[GitHub Release](https://github.com/dc114154qq/war3-reforged-trainer/releases/tag/v2.3.0)下载 EXE，直接打开。进入地图并选中单位后连接。

在「大象 → 阿瓜的奇妙功能」保存单位或建筑模板，再绑定生产建筑或待升级的建筑。[查看使用方法](CUSTOM_PRODUCTION_TEMPLATE_CN.md)

「大象 → 经典功能」可以添加隐藏光环和被动。全屏灰烬审判目前支持魔兽 3.0.1.24371，需开启游戏的本地文件读取。按下按钮后有 3 秒时间把鼠标移到游戏地图内。

顶栏出现「点击更新」时，点击即可下载新版。校验通过后会在原路径替换程序并重启，桌面快捷方式仍然有效。文件名可能保留旧版号，实际版本以修改器内显示为准。

在“选中单位”或“批量修改”的攻击分类中，找到“攻击2基础间隔/冷却”，按秒填写。单位已配置但暂未启用攻击 2 时，也可预先设置冷却，等游戏启用后生效。

Windows 10/11 x64。无需安装 Python、Node.js 或另行启动前端；微软 WebView2 缺失或过旧时，启动会询问是否联网安装或更新。

遇到空白／黑屏可使用下载 ZIP 中的“兼容显示模式”启动文件。启动失败会弹窗显示原因和日志路径，日志默认保存在 `%LOCALAPPDATA%\War3Trainer\log\desktop-startup-*.log`。若游戏内功能出错，也请附上修改器操作日志。Alt+P 失败后，新的按键操作会重新读取当前目标，不会被旧失败记录锁住。英雄技能目录现包含被遗忘者圣骑士及其四个技能。

火龙脚本注入保留旧图原有对象定义；辅助对象目录读不全时仍可继续注入，具体原因会写入处理日志。

ID 检索与自定义地图数据目录可直接添加物品、技能、生成单位或设置科技。生成单位前有 3 秒准备时间，请将鼠标移到游戏画面内；科技等级默认取目录记载的最高等级，也可自行填写。

切换栏目会保留目录浏览位置、搜索和筛选。全局快捷键设置、常用输入、文件路径和栏目顺序会自动保存。顶部栏目可拖动排序，在系统菜单中可以恢复默认顺序。

## 代码结构

| 要改的内容 | 入口 |
| --- | --- |
| 游戏版本识别、配置校验、会话隔离 | `war3_adapter/profile.py`、`session.py`、`capabilities.py` |
| 已知版本的数据和未知版本的自动定位 | `profiles/`、`war3_adapter/discovery/resolver.py` |
| 版本专用算法和组件读取 | `war3_adapter/implementations.py`、`registry.py`、`providers/`、`runtime/` |
| 游戏调用和返回值解析 | `war3_operations.py` 登记操作，`war3_protocols/` 编解码，`war3_engine_24268.py` 调度 |
| 单位、装备、批量修改等业务流程 | `war3_services/`，由 `war3_backend.py` 对外提供原有接口 |
| 离线战役、地图和脚本 | `war3_maps/` 处理 MPQ、物编和 JASS，`war3_services/map_catalog.py` 和 `map_script_patch.py` 组织任务 |
| 桌面界面 | `war3_web_gui.py` 启动程序，`war3_desktop_bridge.py` 连接 `frontend/` |

适配层可以单独使用。将 `war3_adapter/` 和 `profiles/` 放在同一目录，安装构建依赖后，从 `war3_adapter` 导入 `ProfileCatalog`、`GameAdapter` 或 `GameSession`。已知版本按指纹匹配，未知版本的定位代码按需加载。批量操作的字段范围由业务层传入。根目录保留的旧导入入口与新模块共享同一份会话和缓存。

## 从源码构建

准备 Windows x64、Python 3.12、Node.js 22、Clang 和带 Windows SDK 的 Visual Studio C++ 构建工具。在 x64 开发者 PowerShell 中运行以下命令。构建助手会校验原生组件和微软安装程序，在旧组件缺少扩展背包与技能字段合并读取接口时自动编译新版桥接 DLL。

```powershell
python -m pip install -r requirements-build.txt
python tools/prepare_build_baseline_230.py
npm ci --prefix frontend
npm run build --prefix frontend
python tools/build_modern_release_230.py
python tools/build_modern_release_230.py --verify-only
```

输出：`dist-2.3.0-modern-verified/<哈希前缀>/War3ReforgedTrainer-v2.3.0-Web.exe`。

[验证记录](docs/VALIDATION.json)
