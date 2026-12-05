"""Central configuration. Secrets (if any) come from environment variables (.env)."""
import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")


@dataclass(frozen=True)
class Settings:
    app_name: str = "ACORA"
    # Claude runs through the Claude Agent SDK using the local Claude Code login: no API key.
    model: str = os.getenv("ACORA_CLAUDE_MODEL", "")
    timeout: float = float(os.getenv("ACORA_AI_TIMEOUT_SECONDS", "90"))
    # Claude vision is used for scans when Tesseract is missing. It sends the page image to Claude.
    vision_fallback: bool = os.getenv("ACORA_VISION_FALLBACK", "true").lower() == "true"
    tesseract_cmd: str = os.getenv("TESSERACT_CMD", "")
    # Verification tolerances (rounding) and accepted VAT rates (Tunisian standard: 0/7/13/19).
    amount_tolerance: str = os.getenv("ACORA_AMOUNT_TOLERANCE", "0.01")
    vat_rates: str = os.getenv("ACORA_VAT_RATES", "")
    # Per-task model overrides (empty = use ACORA_CLAUDE_MODEL / account default). A cheaper model can serve
    # the simple tasks (classification, reply drafting); extraction and vision keep the strongest model.
    model_classify: str = os.getenv("ACORA_MODEL_CLASSIFY", "")
    model_extract: str = os.getenv("ACORA_MODEL_EXTRACT", "")
    model_draft: str = os.getenv("ACORA_MODEL_DRAFT", "")
    model_vision: str = os.getenv("ACORA_MODEL_VISION", "")
    api_model: str = os.getenv("ACORA_API_MODEL", "claude-sonnet-5-5")        # used only in API-key mode
    workers: int = int(os.getenv("ACORA_WORKERS", "4"))                    # parallel requests in a batch
    vat_profile: str = os.getenv("ACORA_VAT_PROFILE", "tn")                # tn | fr | ma (ignored if ACORA_VAT_RATES set)
    manual_minutes_per_doc: float = float(os.getenv("ACORA_MANUAL_MINUTES_PER_DOC", "8"))  # ASSUMPTION, editable
    upload_dir: Path = BASE_DIR / "storage" / "uploads"
    processed_dir: Path = BASE_DIR / "storage" / "processed"


    def model_for(self, task: str) -> str:
        return {"classify": self.model_classify, "extract": self.model_extract, "draft": self.model_draft,
                "vision": self.model_vision}.get(task, "") or self.model


VAT_PROFILES = {"tn": "0,7,13,19", "fr": "0,2.1,5.5,10,20", "ma": "0,7,10,14,20"}


def accepted_vat_rates(cfg: "Settings | None" = None) -> str:
    cfg = cfg or settings
    return cfg.vat_rates.strip() or VAT_PROFILES.get(cfg.vat_profile, VAT_PROFILES["tn"])


settings = Settings()
