# Magic Card - AI Coding Agent Context

## 1. 项目概述 (Project Overview)
本项目是一个基于《通用交互手势词典》的人机交互具身卡牌游戏。
系统利用 RFID 进行身份准入（Who），利用 ArUco 视觉码进行全域精确追踪（Where & How）。

- 核心目标：实现卡牌的在场识别、空间绝对定位（坐标与角度）、以及物理连接判定（拓扑关系）。
- 交互形态：无束缚桌面交互（无电缆）。玩家在黑色鼠标垫上随意放置和拼接带有凹凸边缘的纸质卡牌。

## 2. 硬件与感知技术栈 (Hardware & Tech Stack)
* **开发环境**：macOS (Apple Silicon M4), Python 3.x (虚拟环境)
* **视觉感知 (CV)**：
    * **设备**：初期使用 Mac 前置摄像头测试，后续接入 1080P 俯拍摄像头。
    * **算法**：`opencv-contrib-python`。
    * **标签**：ArUco 码，**严格使用 `DICT_4X4_50` 字典**。尺寸 1cm x 1cm，贴于卡牌正面角落。
* **射频感知 (RFID)**：
    * **通信方式**：通过外部 RFID Server 进行 **UDP 通信**（不是串口直连）。
    * **Python 模块建议**：`socket`、`threading`/`asyncio`、`json`。
    * **协议约束**：
        - 客户端（本项目）向 `server_ip:11001` 发送控制命令（ASCII 文本）。
        - 客户端必须监听本地 UDP `11000` 端口接收回包。
        - Server 会返回两类消息：状态文本、标签 JSON。
* **物理反馈 (Haptics)**：
    * 卡牌凹凸边缘内嵌 N/S 极钕铁硼磁铁。
    * **注意**：物理连接**不产生**电信号，系统纯靠 CV 计算空间距离来判定“连接”。

## 3. 核心开发原则 (Agent Rules)

### A. 非阻塞 RFID 网络通信 (Non-blocking UDP)
在 `modules/rfid_reader.py` 中，必须使用非阻塞 UDP 读写（`settimeout`/`select`/独立线程）：
* **严禁**在主循环中使用永久阻塞 `recvfrom()` 导致帧率下降。
* **目标**：确保视觉追踪频率恒定在 30fps，不受 RFID 网络延迟与丢包影响。

### B. RFID Server 协议规则 (Protocol Contract)
`rfid_reader.py` 必须严格遵守以下协议：
- **控制命令**（发往 server）：
  - `StartReading`
  - `StopReading`
- **状态回包**（文本）：
  - 例如：`Reading started`、`Reading stopped`、`Connecting...`
- **标签回包**（JSON 字符串）：
  - 至少包含：`EpcName`，可能包含 `Latitude`、`Longitude`、`CoordX`、`CoordY`、`CoordZ`、`BundleUrl`、`AssetName`
- **编码**：ASCII（接收端可用 UTF-8 兼容解析并容错）
- **可靠性策略**：
  - 启动时重试发送 `StartReading`
  - 超时未收到数据时维持程序运行，不得阻塞主线程
  - 程序退出前尽量发送一次 `StopReading`

### C. 身份映射表 (The Mapping Registry)
系统必须依赖 `logic/config.json` 进行翻译。
* **映射逻辑**: 
    - `ArUco_ID` -> `name`
    - `RFID_EPC(EpcName)` -> `name`
* **示例**: 当 CV 看到 ID:0 且 RFID 读到 `EpcName:E200`，系统应识别为同一个对象“灯”。

### D. 视觉优先定位 (CV-First Positioning)
* RFID 只负责确认“在场”或“触发动作”。
* 所有的坐标 $(x, y)$ 和旋转角度 $\theta$ 必须以 CV 的检测结果为准。

## 4. 项目解耦架构 (Directory Structure)
在生成代码时，必须严格遵守以下目录结构，禁止写出所有逻辑混杂的面条代码：

```text
│
├── main.py                # 【主程序】初始化模块，维护主循环，进行数据融合
├── requirements.txt       # 依赖清单
│
├── modules/               # 【感知层】负责与硬件/底层算法交互
│   ├── cv_tracker.py      # 封装摄像头读取、ArUco 识别、坐标与角度解析
│   └── rfid_reader.py     # 封装与 RFID Server 的 UDP 通信、命令发送、标签接收
│
├── logic/                 # 【逻辑层】处理游戏规则和状态机
│   ├── game_engine.py     # 核心算法：基于距离和角度判定卡牌连接状态
│   └── config.json        # 配置文件：ArUco ID / RFID EPC(EpcName) 到卡牌名称的映射表
│
├── tools/                 # 【开发工具箱】<-- 新增！专门放生成器、测试脚本等
│   └── generate_markers.py# 用于生成 ArUco 码
└── assets/                # 【静态资源】
    └── markers/           # 生成的 ArUco 标签图片
```
## 5. 核心融合逻辑 (Core Logic & Rules)
在编写 game_engine.py 和 main.py 时，需遵循以下逻辑：
- 身份映射：无论是 CV 读到的 ArUco ID，还是 RFID Server 返回的 `EpcName`，都必须先通过 config.json 翻译成人类可读的卡牌实体对象（如 Card("控物件-灯")）。
- 视觉优先追踪：CV 是坐标的唯一来源。程序需实时维护桌面上所有可见卡牌的 $(x, y)$ 中心坐标和 $\theta$ 旋转角度。
- 距离判定连接 (Distance-based Connection)：系统不依赖物理电线判断连接。当画面中 Card A 的边缘与 Card B 的边缘空间距离 < Threshold (像素阈值) 且相对角度符合凹凸拼接规则时，触发连接事件。
- 断联防抖 (Debounce)：由于手部可能短暂遮挡 ArUco 码，当 CV 丢失目标时，状态机应保留该目标最后已知坐标至少 1-2 秒，结合 RFID 在场状态，防止卡牌频繁闪烁消失。
- RFID 容错：RFID 数据延迟或短时中断不得导致主循环卡死，应采用“最近有效值 + 超时失效”策略。
- 协议现实约束：RFID Server 仅会回传 CSV 映射表中存在的 EPC；且其读卡回调中当前只处理长度为 4 或 8 的 EPC，业务逻辑需考虑“读到但无事件”的情况。

## 6. AI 编码规范与注意事项 (AI Coding Guidelines)
- 模块化与类封装：感知模块应封装为 Class（如 class CVTracker:），对外暴露简洁的 update() 和 get_state() 方法。
- 日志先行 (Logging)：在控制台输出清晰的调试信息，格式需统一。例如：
    - [RFID] CMD -> StartReading
    - [RFID] TAG <- {"EpcName":"0012", ...}
    - [Logic] '灯' connected to '开启'
- 错误处理 (Try-Catch)：对于 UDP 端口占用、服务端不可达、JSON 解析异常、摄像头无法打开等常见错误，需提供优雅的 Exception 捕获和控制台提示，禁止程序直接 Crash。

## 7. `modules/rfid_reader.py` 接口契约 (Class Structure & Signatures)
建议按以下接口实现，保证主循环可预测、可测试、可替换：

```python
from dataclasses import dataclass
from typing import Optional, Dict, Any, List, Tuple

@dataclass
class RFIDEvent:
    kind: str                      # "status" | "tag" | "error"
    timestamp: float
    raw: str
    tag: Optional[Dict[str, Any]] = None   # kind=="tag" 时有效，至少含 EpcName
    source: Optional[Tuple[str, int]] = None

class RFIDReader:
    def __init__(
        self,
        server_ip: str,
        server_port: int = 11001,
        listen_port: int = 11000,
        recv_timeout_s: float = 0.05,
        stale_after_s: float = 1.5,
    ) -> None: ...

    def start(self) -> None:
        """初始化 socket、启动接收循环（线程或协程）。"""

    def stop(self, send_stop: bool = True) -> None:
        """停止接收循环并释放资源；可选发送 StopReading。"""

    def send_command(self, command: str) -> None:
        """发送原始命令到 RFID Server（ASCII）。"""

    def start_reading(self) -> None:
        """发送 StartReading。"""

    def stop_reading(self) -> None:
        """发送 StopReading。"""

    def poll_events(self, max_items: int = 50) -> List[RFIDEvent]:
        """非阻塞取出累计事件，供 main.py 每帧消费。"""

    def get_latest_tag_state(self) -> Dict[str, Dict[str, Any]]:
        """返回按 EpcName 聚合的最近有效标签状态（含 last_seen 时间戳）。"""

    def is_tag_stale(self, epc: str, now: Optional[float] = None) -> bool:
        """判断标签是否超时失效。"""
```

<!-- ## 6. 当前阶段任务 (Current Immediate Task)
Task: 
- 按照项目解耦架构生成新增的tools文件夹和generate_markers.py文件。
- 编写 generate_markers.py，要求能够按照指定的规则生成ArUco码，当前先生成5张，生成的图片存放在指定文件夹。 -->