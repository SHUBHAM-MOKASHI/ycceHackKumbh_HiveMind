"""Local-only configuration for the SUB-SURFACE FastAPI backend."""

from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
UI_DIST_DIR = REPO_ROOT / "ui" / "dist"
DEFAULT_CHECKPOINT_PATH = REPO_ROOT / "models" / "defect_cnn" / "checkpoints" / "best.pt"
DEFAULT_THRESHOLDS_PATH = REPO_ROOT / "models" / "defect_cnn" / "checkpoints" / "thresholds.json"

BACKEND_VERSION = "0.1.0"
MAX_IMAGE_UPLOAD_BYTES = 20 * 1024 * 1024  # 20 MB
ALLOWED_IMAGE_EXTENSIONS = frozenset({".jpg", ".jpeg", ".png"})
ALLOWED_PIL_FORMATS = frozenset({"JPEG", "PNG"})
