# Magic Card - AI Coding Agent Context

## 1. 项目概述 (Project Overview)
本项目是一个基于《通用交互手势词典》的人机交互具身卡牌游戏。
系统采用“多模态传感器融合 (Multimodal Sensor Fusion)”架构，主要依赖计算机视觉（CV）进行全域追踪，辅助以 RFID 确认在场身份，同时利用实体卡牌边缘的磁铁实现物理触觉反馈。

- 核心目标：实现卡牌的在场识别、空间绝对定位（坐标与角度）、以及物理连接判定（拓扑关系）。
- 交互形态：无束缚桌面交互（无电缆）。玩家在黑色鼠标垫上随意放置和拼接带有凹凸边缘的纸质卡牌。

## 2. 硬件与感知技术栈 (Hardware & Tech Stack)
* **开发环境**：macOS (Apple Silicon M4), Python 3.x (虚拟环境)
* **视觉感知 (CV)**：
    * **设备**：初期使用 Mac 前置摄像头测试，后续接入 1080P 俯拍摄像头。
    * **算法**：`opencv-contrib-python`。
    * **标签**：ArUco 码，**严格使用 `DICT_4X4_50` 字典**。尺寸 1cm x 1cm，贴于卡牌正面角落。
* **射频感知 (RFID)**：
    * **设备**：PN532 模块（或其他标准读卡器），通过 USB 串口通信。
    * **库**：`pyserial`。
* **物理反馈 (Haptics)**：
    * 卡牌凹凸边缘内嵌 N/S 极钕铁硼磁铁。
    * **注意**：物理连接**不产生**电信号，系统纯靠 CV 计算空间距离来判定“连接”。

## 3. 项目解耦架构 (Directory Structure)
在生成代码时，必须严格遵守以下目录结构，禁止写出所有逻辑混杂的面条代码：

```text
│
├── main.py                # 【主程序】初始化模块，维护主循环，进行数据融合
├── requirements.txt       # 依赖清单
│
├── modules/               # 【感知层】负责与硬件/底层算法交互
│   ├── cv_tracker.py      # 封装摄像头读取、ArUco 识别、坐标与角度解析
│   └── rfid_reader.py     # 封装串口通信、RFID UID 读取
│
├── logic/                 # 【逻辑层】处理游戏规则和状态机
│   ├── game_engine.py     # 核心算法：基于距离和角度判定卡牌连接状态
│   └── config.json        # 配置文件：ArUco ID / RFID UID 到卡牌名称的映射表
│
├── tools/                 # 【开发工具箱】<-- 新增！专门放生成器、测试脚本等
│   └── generate_markers.py# 用于生成 ArUco 码
└── assets/                # 【静态资源】
    └── markers/           # 生成的 ArUco 标签图片
```
## 4. 核心融合逻辑 (Core Logic & Rules)
在编写 game_engine.py 和 main.py 时，需遵循以下逻辑：
- 身份映射：无论是 CV 读到的 ArUco ID，还是 RFID 读到的 UID，都必须先通过 config.json 翻译成人类可读的卡牌实体对象（如 Card("控物件-灯")）。
- 视觉优先追踪：CV 是坐标的唯一来源。程序需实时维护桌面上所有可见卡牌的 $(x, y)$ 中心坐标和 $\theta$ 旋转角度。
- 距离判定连接 (Distance-based Connection)：系统不依赖物理电线判断连接。当画面中 Card A 的边缘与 Card B 的边缘空间距离 < Threshold (像素阈值) 且相对角度符合凹凸拼接规则时，触发连接事件。
- 断联防抖 (Debounce)：由于手部可能短暂遮挡 ArUco 码，当 CV 丢失目标时，状态机应保留该目标最后已知坐标至少 1-2 秒，结合 RFID 在场状态，防止卡牌频繁闪烁消失。

## 5. AI 编码规范与注意事项 (AI Coding Guidelines)
- 模块化与类封装：感知模块应封装为 Class（如 class CVTracker:），对外暴露简洁的 update() 和 get_state() 方法。
- 日志先行 (Logging)：在控制台输出清晰的调试信息，格式需统一。例如：[CV] Found ID:12 at (320, 240) 或 [Logic] '灯' connected to '开启'。
- 错误处理 (Try-Catch)：对于串口被占用、摄像头无法打开等硬件常见错误，需提供优雅的 Exception 捕获和控制台提示，禁止程序直接 Crash。

## 6. 当前阶段任务 (Current Immediate Task)
Task: 
- 按照项目解耦架构生成新增的tools文件夹和generate_markers.py文件。
- 编写 generate_markers.py，要求能够按照指定的规则生成ArUco码，当前先生成5张，生成的图片存放在指定文件夹。