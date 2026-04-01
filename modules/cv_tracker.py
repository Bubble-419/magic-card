import cv2


class CVTracker:
    """负责摄像头读取、ArUco 识别与可视化。"""

    def __init__(self, camera_index: int = 0) -> None:
        self.camera_index = camera_index
        self.cap = cv2.VideoCapture(self.camera_index)
        if not self.cap.isOpened():
            raise RuntimeError(f"[CV] Cannot open camera index {self.camera_index}")

        self.aruco_dict = cv2.aruco.getPredefinedDictionary(cv2.aruco.DICT_4X4_50)
        self.params = cv2.aruco.DetectorParameters()

        # 兼容 OpenCV 新旧 ArUco API
        if hasattr(cv2.aruco, "ArucoDetector"):
            self.detector = cv2.aruco.ArucoDetector(self.aruco_dict, self.params)
        else:
            self.detector = None

        self.state = {}

    def update(self):
        """读取一帧并更新识别状态。"""
        ok, frame = self.cap.read()
        if not ok:
            raise RuntimeError("[CV] Failed to read frame from camera")

        corners, ids = self._detect(frame)
        self.state = {}

        if ids is not None and len(ids) > 0:
            ids = ids.flatten()
            for i, marker_id in enumerate(ids):
                pts = corners[i][0]
                center_x = int(pts[:, 0].mean())
                center_y = int(pts[:, 1].mean())

                self.state[int(marker_id)] = {
                    "center": (center_x, center_y),
                    "corners": pts.tolist(),
                }

            cv2.aruco.drawDetectedMarkers(frame, corners, ids)

        for marker_id, info in self.state.items():
            cx, cy = info["center"]
            cv2.circle(frame, (cx, cy), 5, (0, 0, 255), -1)
            cv2.putText(
                frame,
                f"ID:{marker_id} ({cx},{cy})",
                (cx + 10, cy - 10),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.5,
                (0, 255, 0),
                2,
            )

        return frame

    def get_state(self):
        """返回最近一帧的识别状态。"""
        return self.state

    def close(self):
        if self.cap is not None and self.cap.isOpened():
            self.cap.release()
        cv2.destroyAllWindows()

    def _detect(self, frame):
        if self.detector is not None:
            corners, ids, _ = self.detector.detectMarkers(frame)
        else:
            corners, ids, _ = cv2.aruco.detectMarkers(
                frame, self.aruco_dict, parameters=self.params
            )
        return corners, ids


def run_demo():
    tracker = CVTracker(camera_index=0)
    print("[CV] Camera started. Press 'q' to quit.")

    try:
        while True:
            frame = tracker.update()
            cv2.imshow("Magic Card - ArUco Tracker", frame)

            if cv2.waitKey(1) & 0xFF == ord("q"):
                break
    finally:
        tracker.close()
        print("[CV] Camera closed.")


if __name__ == "__main__":
    run_demo()
