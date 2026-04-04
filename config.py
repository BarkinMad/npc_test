# ============================================================
#  SIMULATION ENGINE — GLOBAL CONFIG
# ============================================================

import os
from dataclasses import dataclass
from dotenv import load_dotenv

load_dotenv()

@dataclass
class Settings:
    # --- API ---
    OPENROUTER_API_KEY: str = os.environ.get("OPENROUTER_API_KEY", "")
    MODEL_NAME: str         = "deepseek/deepseek-v3.2"
    ENDPOINT: str           = "https://openrouter.ai/api/v1/chat/completions"

    # --- LLM Parameters ---
    NPC_MAX_TOKENS: int    = 1500
    WORLD_MAX_TOKENS: int  = 1200
    NPC_TEMPERATURE: float   = 0.7
    WORLD_TEMPERATURE: float = 0.8

    # --- Reliability ---
    HTTP_RETRIES: int       = 3    # HTTP-level retry attempts per LLM call
    HTTP_RETRY_DELAY: int   = 3    # seconds between HTTP retries
    VALIDATION_RETRIES: int = 2    # extra LLM attempts on validation failure
    FIX_TOLERANCE: int      = 3    # max auto-fixable issues before forcing a retry

    # --- Memory System ---
    MAX_SHORT_TERM_MEMORIES: int = 25

    # --- Simulation ---
    NPC_TICK_DELAY: int = 2        # seconds between NPC ticks (rate limit buffer)

# Global instance for backward compatibility where not yet injected
global_settings = Settings()
