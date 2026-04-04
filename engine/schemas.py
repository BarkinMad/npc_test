from dataclasses import dataclass, field
from typing import List, Optional

BODY_PARTS     = {"head", "neck", "eyes", "mouth", "torso",
                  "arm1", "hand1", "arm2", "hand2",
                  "leg1", "foot1", "leg2", "foot2"}
MEMORY_FIELDS  = {"id", "desc", "date", "feelings", "long_term_effect"}
SENSORY_FIELDS = {"situation_name", "sight", "hearing", "feel", "smell", "taste"}
THINK_REQUIRED = {"tick_id", "memories_updated", "opinions_formed", "internal_monologue"}
ACT_REQUIRED   = {"tick_id", "timestamp", "body"}

@dataclass
class MemoryRecord:
    id: str
    desc: str
    date: str
    feelings: str
    long_term_effect: str
    storage: str = "STM" # "STM" or "LTM"
    significance: float = 0.5 # 0.0 to 1.0
    freshness: float = 1.0 # 0.0 to 1.0
    decay_rate: float = 0.1
    emotional_valence: float = 0.0 # -1.0 to 1.0
    schema_version: int = 1
