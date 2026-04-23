"""最小融合测试入口：并行运行 CV + RFID，并输出融合调试信息。"""

import argparse
import json
import time
from pathlib import Path
from typing import Dict, Tuple

import cv2

from modules.cv_tracker import CVTracker
from modules.rfid_reader import RFIDReader


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Magic Card CV + RFID 测试入口")
    parser.add_argument("--camera-index", type=int, default=0, help="摄像头索引")
    parser.add_argument(
        "--rfid-server-ip", type=str, default="127.0.0.1", help="RFID Server IP"
    )
    parser.add_argument(
        "--rfid-server-port", type=int, default=11001, help="RFID Server 端口"
    )
    parser.add_argument(
        "--rfid-listen-port", type=int, default=11000, help="本地监听端口"
    )
    parser.add_argument(
        "--config",
        type=str,
        default="logic/config.json",
        help="映射配置文件路径",
    )
    parser.add_argument(
        "--rfid-diagnostic",
        action="store_true",
        help="开启 RFID 强诊断日志",
    )
    return parser.parse_args()


def load_mapping(config_path: str) -> Tuple[Dict[int, str], Dict[str, str]]:
    aruco_to_name: Dict[int, str] = {}
    epc_to_name: Dict[str, str] = {}

    path = Path(config_path)
    if not path.exists():
        print(f"[Logic] 映射文件不存在: {config_path}")
        return aruco_to_name, epc_to_name

    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:
        print(f"[Logic] 读取映射失败: {exc}")
        return aruco_to_name, epc_to_name

    for _, item in raw.items():
        if not isinstance(item, dict):
            continue
        name = str(item.get("name", "")).strip()
        aruco_id = item.get("ArUco_ID")
        rfid_epc = str(item.get("RFID_EPC", "")).strip()

        if name and isinstance(aruco_id, int):
            aruco_to_name[aruco_id] = name
        if name and rfid_epc:
            epc_to_name[rfid_epc] = name

    print(
        f"[Logic] Loaded mapping: ArUco={len(aruco_to_name)}, RFID_EPC={len(epc_to_name)}"
    )
    return aruco_to_name, epc_to_name


def main() -> None:
    args = parse_args()
    aruco_to_name, epc_to_name = load_mapping(args.config)

    try:
        tracker = CVTracker(camera_index=args.camera_index)
    except Exception as exc:
        print(f"[CV] 无法打开摄像头: {exc}")
        return

    rfid = RFIDReader(
        server_ip=args.rfid_server_ip,
        server_port=args.rfid_server_port,
        listen_port=args.rfid_listen_port,
        diagnostic_mode=args.rfid_diagnostic,
    )

    try:
        rfid.start()
        print(
            f"[RFID] Reader started. server={args.rfid_server_ip}:{args.rfid_server_port}, listen=:{args.rfid_listen_port}"
        )
    except Exception as exc:
        print(f"[RFID] 启动失败，将仅运行 CV: {exc}")
        rfid = None

    print("[CV] 摄像头已启动。按窗口内 'q' 退出。")
    last_cv_print = 0.0
    last_rfid_state_print = 0.0
    last_rfid_diag_print = 0.0
    cv_interval_s = 0.25
    rfid_state_interval_s = 1.0
    rfid_diag_interval_s = 1.0
    had_markers = False

    try:
        while True:
            try:
                frame = tracker.update()
            except Exception as exc:
                print(f"[CV] 读帧失败: {exc}")
                break

            now = time.monotonic()
            # 每帧非阻塞消费 RFID 事件，避免拖慢 CV 追踪
            if rfid is not None:
                for event in rfid.poll_events(max_items=50):
                    if event.kind == "tag":
                        epc = event.tag.get("EpcName", "") if event.tag else ""
                        name = epc_to_name.get(str(epc), "Unknown")
                        print(f"[RFID] TAG EVENT -> EpcName:{epc}, name:{name}")
                    elif event.kind == "status":
                        print(f"[RFID] STATUS EVENT -> {event.raw}")
                    else:
                        print(f"[RFID] ERROR EVENT -> {event.raw}")

                # 定期输出最近有效 RFID 状态，展示并行链路持续工作
                if now - last_rfid_state_print >= rfid_state_interval_s:
                    latest = rfid.get_latest_tag_state()
                    active_parts = []
                    for epc, tag in latest.items():
                        if not rfid.is_tag_stale(epc, now=time.time()):
                            name = epc_to_name.get(epc, "Unknown")
                            active_parts.append(f"{name}(EPC:{epc})")
                    if active_parts:
                        print("[RFID] ACTIVE -> " + "; ".join(active_parts))
                    last_rfid_state_print = now

                if args.rfid_diagnostic and now - last_rfid_diag_print >= rfid_diag_interval_s:
                    diag = rfid.get_diagnostics()
                    print(
                        "[RFID][Diag] "
                        f"running={diag['running']} "
                        f"listen=:{diag['listen_port']} "
                        f"server={diag['server_addr'][0]}:{diag['server_addr'][1]} "
                        f"received_packets={diag['received_packets']} "
                        f"last_recv_age_s={diag['last_recv_age_s']}"
                    )
                    last_rfid_diag_print = now

            state = tracker.get_state()

            if state:
                if now - last_cv_print >= cv_interval_s:
                    parts = []
                    for marker_id in sorted(state.keys()):
                        center_x, center_y = state[marker_id]["center"]
                        name = aruco_to_name.get(marker_id, "Unknown")
                        parts.append(f"{name}(ID:{marker_id}) at ({center_x},{center_y})")
                    print("[CV] Found " + "; ".join(parts))
                    last_cv_print = now
                had_markers = True
            else:
                if had_markers and now - last_cv_print >= cv_interval_s:
                    print("[CV] 当前画面未检测到 ArUco 码")
                    last_cv_print = now
                had_markers = False

            cv2.imshow("Magic Card - CV + RFID 测试", frame)
            if cv2.waitKey(1) & 0xFF == ord("q"):
                break
    finally:
        if rfid is not None:
            rfid.stop(send_stop=True)
            print("[RFID] Reader stopped.")
        tracker.close()
        print("[CV] 摄像头已关闭。")


if __name__ == "__main__":
    main()
