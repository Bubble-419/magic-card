"""测试入口：打开摄像头识别 ArUco（DICT_4X4_50），控制台输出结果。"""

import time

import cv2

from modules.cv_tracker import CVTracker


def main() -> None:
    try:
        tracker = CVTracker(camera_index=0)
    except Exception as e:
        print(f"[CV] 无法打开摄像头: {e}")
        return

    print("[CV] 摄像头已启动。按窗口内 'q' 退出。")
    last_print = 0.0
    interval = 0.25  # 秒，避免控制台刷屏
    had_markers = False

    try:
        while True:
            try:
                frame = tracker.update()
            except Exception as e:
                print(f"[CV] 读帧失败: {e}")
                break

            state = tracker.get_state()
            now = time.monotonic()

            if state:
                if now - last_print >= interval:
                    parts = []
                    for mid in sorted(state.keys()):
                        cx, cy = state[mid]["center"]
                        parts.append(f"ID:{mid} at ({cx},{cy})")
                    print("[CV] Found " + "; ".join(parts))
                    last_print = now
                had_markers = True
            else:
                if had_markers and now - last_print >= interval:
                    print("[CV] 当前画面未检测到 ArUco 码")
                    last_print = now
                had_markers = False

            cv2.imshow("Magic Card - ArUco 测试", frame)
            if cv2.waitKey(1) & 0xFF == ord("q"):
                break
    finally:
        tracker.close()
        print("[CV] 摄像头已关闭。")


if __name__ == "__main__":
    main()
