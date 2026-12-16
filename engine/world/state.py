from typing import Dict, Any
from dataclasses import asdict
from .schemas import WorldState, EntityState

class WorldStateManager:
    def __init__(self, state_dict: Dict[str, Any]):
        entities = {}
        for eid, edata in state_dict.get("entities", {}).items():
            entities[eid] = EntityState(**edata)
        
        self.state = WorldState(
            world_state_name=state_dict.get("world_state_name", "unknown"),
            tick_duration_seconds=state_dict.get("tick_duration_seconds", 60),
            entities=entities,
            schema_version=state_dict.get("schema_version", 1)
        )

    def snapshot(self) -> Dict[str, Any]:
        """Return a dict representation of the current state."""
        return asdict(self.state)

    def apply_actions(self, all_actions: Dict[str, Dict[str, str]]):
        """
        Apply deterministic actions to the world state.
        For Phase 4, we just record a minimal representation,
        but leaving room for movement parsing.
        """
        for npc_name, actions in all_actions.items():
            if npc_name not in self.state.entities:
                # Add on the fly if needed
                self.state.entities[npc_name] = EntityState(
                    id=npc_name, type="npc", zone="unknown", state_desc="Appeared."
                )
            
            ent = self.state.entities[npc_name]
            
            # Very naive implicit movement parsing for now
            # E.g. if 'legs' mention "walk to bar"
            for part, action in actions.items():
                if part in ["leg1", "leg2", "legs", "body"] and action and action != "idle":
                    if "bar" in action.lower():
                        self.move_entity(npc_name, "bar_area")
                    elif "booth" in action.lower():
                        self.move_entity(npc_name, "back_booths")

    def move_entity(self, entity_id: str, new_zone: str):
        if entity_id in self.state.entities:
            self.state.entities[entity_id].zone = new_zone

    @property
    def tick_duration(self) -> int:
        return self.state.tick_duration_seconds
