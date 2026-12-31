"""DT-OCR detector adapter. Never override the main project's version checks."""

from pathlib import Path

from dtocr.layout.detector import build_detector
from dtocr.pipeline import LAYOUT_CONFIG


def detector_for(config, batch_size=4):
    import paddle
    import paddlex

    path = Path(config.layout_model)
    if (paddle.__version__, paddlex.__version__) == ("3.2.1", "3.8.0"):
        # Only the original Triton image uses Paddle 3.2.1. Construct the same
        # detector tuple consumed by dtocr.layout.detector.detect.
        if config.layout_device == "gpu:0" and not paddle.is_compiled_with_cuda():
            raise RuntimeError("HPS requires CUDA for GPU layout")
        return _hps_detector(path, paddlex, batch_size, config.layout_device)
    detector = build_detector(path, LAYOUT_CONFIG, device=config.layout_device)
    if len(detector) != 8:
        raise RuntimeError("Check DT-OCR build_detector's batch size field")
    return (*detector[:-1], batch_size)


def _hps_detector(path, paddlex, batch_size, device):
    import cv2
    import yaml
    from paddlex.inference.pipelines.paddleocr_vl.utils import filter_overlap_boxes

    from dtocr.layout.serialize_layout import serialize_page

    cv2.setNumThreads(1)
    cfg = Path(paddlex.__file__).parent / "configs/pipelines/PaddleOCR-VL-1.8.yaml"
    settings = yaml.safe_load(cfg.read_text())["SubModules"]["LayoutDetection"]
    labels = yaml.safe_load((path / "inference.yml").read_text())["label_list"]
    if len(labels) != 25 or [labels[k] for k in (5, 14, 22)] != ["display_formula", "image", "text"]:
        raise ValueError("Unexpected PP-DocLayoutV4 class mapping")
    classes = LAYOUT_CONFIG["classes"]
    thresholds = {i: classes.get(label, 0.25) for i, label in enumerate(labels)}
    fixed = {k: settings[k] for k in ("layout_nms", "layout_merge_bboxes_mode", "layout_unclip_ratio")}
    model = paddlex.create_model(
        model_name="PP-DocLayoutV4",
        model_dir=str(path),
        device=device,
        threshold=0.25,
        cpu_threads=2,
        enable_mkldnn=False,
        **fixed,
    )
    correction = {"conf_thresh": 0.90, "min_roll": 2.0, "min_shear": 2.0, "min_keystone": 2.0}
    return (
        model,
        thresholds,
        fixed,
        correction,
        LAYOUT_CONFIG,
        filter_overlap_boxes,
        serialize_page,
        batch_size,
    )
