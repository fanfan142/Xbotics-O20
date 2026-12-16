Xbotics O20 控制台 使用说明
===========================

快速启动
--------
Windows: 双击 run.bat，或在 PowerShell 中运行:
  cd "xbotics_o20"
  python run_console.py

Linux:
  cd "xbotics_o20"
  python3 run_console.py

首次启动时，启动器会在仓库内自动创建 .venv 并安装依赖（需要联网），完成后自动启动控制台；
之后依赖完整即可离线启动。无需手动激活虚拟环境，重复启动会直接复用已有 .venv。
需要 64 位 CPython 3.10-3.13（Windows 10/11 x64 或 x86_64 Linux）。

主要功能
--------
- 直连模式、ROS2节点模式、虚拟模式。
- 分页工作区：状态 / 关节 / 模型 / 动作 / 视觉 / 日志。
- 16 路关节读数、滑块调姿、实时发送、保存动作。
- URDF 三维模型、二维姿态视图、滑块和 20 位姿态数据同步显示。
- URDF 支持手背、掌心、侧面和复位视角。
- 顶部与读数面板显示当前控制源；控制源空闲时滑块才负责发送。
- 侧摆关节滑块显示运动范围和初始位置。
- 手势遥控可调平滑、侧摆增益、侧摆死区和发送阈值。
- 手势遥控开启时滑块进入实时读数状态，避免手动抢控制。
- 默认回初始采用中性侧摆姿态，避让姿态保护需显式开启。
- 内置 21 个动作（12 个预设、1 个复位、8 个 txt 导入示例），支持 txt 动作导入、自定义动作和宏队列。
- 最大步长、电流、温度、读数缺失、控制源互斥和进程锁保护。
- 设备诊断、动作库校验、日志和诊断报告落盘。

数据位置
--------
仓库内 runtime/config.json 与 runtime/action_library/actions.json 是只读初始模板。
首次运行后，可写配置、动作库、日志和诊断报告位于用户数据目录:
  Windows: %LOCALAPPDATA%\Xbotics\O20
  Linux:   ${XDG_DATA_HOME:-~/.local/share}/xbotics_o20

真机前自检
----------
先只做诊断，不发送动作:
  PYTHONPATH=src python -m xbotics_o20 scan --canfd-library
  PYTHONPATH=src python -m xbotics_o20 probe-direct --max-device 1
  PYTHONPATH=src python -m xbotics_o20 canfd-diag --canfd-device 0
（以上为 bash/Linux 写法；Windows PowerShell 先执行 $env:PYTHONPATH="src"，
  再运行 python -m xbotics_o20 ...）

首次带实物运行建议:
- 空载、低速。
- 手指活动范围内不要放异物。
- 先确认读数刷新正常，再播放动作或开启手势遥控。
- 触发电流、温度或读数缺失保护时，先排查硬件状态，不要反复强发。

常用命令
--------
  PYTHONPATH=src python -m xbotics_o20 validate-actions
  PYTHONPATH=src python -m xbotics_o20 list-actions
  PYTHONPATH=src python -m xbotics_o20 pose reset --backend mock
  PYTHONPATH=src python -m xbotics_o20 play reset --backend mock --progress

离线测试
--------
  PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src QT_QPA_PLATFORM=offscreen python -m pytest -q -p no:cacheprovider tests

更完整的说明、支持范围、更新日志和截图见 README.md。
