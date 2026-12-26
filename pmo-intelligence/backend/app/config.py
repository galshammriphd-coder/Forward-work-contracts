"""Runtime configuration. Everything is overridable by environment variables."""
import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = Path(os.environ.get("PMO_DATA_DIR", BASE_DIR / "data"))
STORAGE_DIR = DATA_DIR / "documents"
DATABASE_URL = os.environ.get("DATABASE_URL", f"sqlite:///{DATA_DIR / 'pmo.db'}")
DEV_SECRET = "dev-only-secret-change-me-before-any-real-deployment"
SECRET_KEY = os.environ.get("PMO_SECRET_KEY", DEV_SECRET)
TOKEN_TTL_MINUTES = int(os.environ.get("PMO_TOKEN_TTL_MINUTES", "480"))
MAX_UPLOAD_MB = int(os.environ.get("PMO_MAX_UPLOAD_MB", "40"))
SEED_DEMO = os.environ.get("PMO_SEED_DEMO", "1") == "1"
SCHEDULER_ENABLED = os.environ.get("PMO_SCHEDULER", "1") == "1"
ALLOWED_EXTENSIONS = {".pdf", ".docx", ".doc", ".xlsx", ".xls", ".pptx", ".txt", ".md", ".csv"}

DEFAULT_SETTINGS = {
    "org": {"name_ar": "الهيئة النموذجية", "name_en": "Model Authority", "currency": "SAR",
            "numerals": "latn", "calendar": "gregory"},
    "risk_thresholds": {"low": 4, "moderate": 9, "high": 14},  # upper bounds; above "high" = critical
    # an impact at or above `impact` is escalated whatever the score; a residual level above `residual_level` is not acceptable
    "risk_tolerance": {"impact": 5, "residual_level": "moderate"},
    "work_calendar": {"weekend": [4, 5], "holidays": []},  # Python weekday(): Fri=4, Sat=5
    "ai": {"embedding_model": "local-hash-v1"},
    # the language model the system administrator connected (provider "none" = built-in rule engine only);
    # the API key itself is stored separately, encrypted, and never leaves the server
    "llm": {"provider": "none", "model": "", "base_url": "", "allow_confidential": False},
    # days to keep; 0 = keep for ever. The audit trail is never purged automatically.
    "retention": {"notifications_days": 180, "automation_runs_days": 365, "resolved_alerts_days": 365},
}
