import argparse
from pathlib import Path

import cv2


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Generate ArUco markers (DICT_4X4_50) for Magic Card."
    )
    parser.add_argument(
        "--count",
        type=int,
        default=5,
        help="Number of markers to generate. Default: 5",
    )
    parser.add_argument(
        "--start-id",
        type=int,
        default=0,
        help="Start marker ID. Default: 0",
    )
    parser.add_argument(
        "--size",
        type=int,
        default=400,
        help="Marker image size in pixels. Default: 400",
    )
    parser.add_argument(
        "--output-dir",
        type=str,
        default="assets/markers",
        help="Output directory for generated marker images.",
    )
    return parser.parse_args()


def build_aruco_image(dictionary, marker_id: int, size: int):
    if hasattr(cv2.aruco, "generateImageMarker"):
        return cv2.aruco.generateImageMarker(dictionary, marker_id, size)

    img = cv2.UMat(size, size, cv2.CV_8UC1).get()
    cv2.aruco.drawMarker(dictionary, marker_id, size, img, 1)
    return img


def generate_markers(
    output_dir: Path, count: int = 5, start_id: int = 0, size: int = 400
) -> None:
    if count <= 0:
        raise ValueError("count must be > 0")
    if size <= 0:
        raise ValueError("size must be > 0")

    dictionary = cv2.aruco.getPredefinedDictionary(cv2.aruco.DICT_4X4_50)
    max_markers = dictionary.bytesList.shape[0]

    end_id = start_id + count - 1
    if start_id < 0 or end_id >= max_markers:
        raise ValueError(
            f"marker id out of range: valid ids are 0 to {max_markers - 1}, got {start_id}..{end_id}"
        )

    output_dir.mkdir(parents=True, exist_ok=True)

    for marker_id in range(start_id, start_id + count):
        marker_img = build_aruco_image(dictionary, marker_id, size)
        output_file = output_dir / f"aruco_4x4_50_id_{marker_id:02d}.png"
        ok = cv2.imwrite(str(output_file), marker_img)
        if not ok:
            raise RuntimeError(f"failed to write marker image: {output_file}")
        print(f"[Tools] Generated marker ID:{marker_id} -> {output_file}")


def main() -> None:
    args = parse_args()
    generate_markers(
        output_dir=Path(args.output_dir),
        count=args.count,
        start_id=args.start_id,
        size=args.size,
    )


if __name__ == "__main__":
    main()
