from dataclasses import dataclass, field
from typing import List, Dict, Any, Optional

@dataclass
class SceneDefinition:
    """Static definition of the world environment."""
    name: str
    description: str
    ambient_sounds: str
    ambient_smells: str
    temperature: str
    zones: Dict[str, Dict[str, Any]] = field(default_factory=dict)
    schema_version: int = 1

@dataclass
class EntityState:
    """Mutable state of an entity in the world."""
    id: str
    type: str # "npc", "object"
    zone: str
    posture: str = "standing"
    state_desc: str = "" # e.g. "holding a glass"
    
@dataclass
class WorldState:
    """Mutable state of the world."""
    world_state_name: str
    tick_duration_seconds: int = 60
    entities: Dict[str, EntityState] = field(default_factory=dict)
    schema_version: int = 1
