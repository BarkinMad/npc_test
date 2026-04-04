import json
import uuid
from typing import List, Dict, Any

class MemoryManager:
    def __init__(self, repo, config):
        self.repo = repo
        self.config = config
        
    def get_context_memories(self, npc_name: str) -> tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
        memories_doc = self.repo.load_memories(npc_name)
        memories = memories_doc.get("memories", [])
        
        stms = [m for m in memories if m.get("storage") == "STM"]
        ltms = [m for m in memories if m.get("storage") == "LTM"]
        
        stms = sorted(stms, key=lambda x: x.get("freshness", 0), reverse=True)
        stms = stms[:self.config.MAX_SHORT_TERM_MEMORIES]
        
        return stms, ltms
        
    def add_memories(self, npc_name: str, new_memories: List[Dict[str, Any]]):
        memories_doc = self.repo.load_memories(npc_name)
        memories = memories_doc.get("memories", [])
        
        for mem in new_memories:
            mem["storage"] = "STM"
            mem["significance"] = 0.5
            mem["freshness"] = 1.0
            mem["decay_rate"] = 0.1
            mem["emotional_valence"] = 0.0
            mem["schema_version"] = 1
            if "id" not in mem:
                mem["id"] = str(uuid.uuid4())
            memories.append(mem)
            
        memories_doc["memories"] = memories
        self.repo.save_memories(npc_name, memories_doc)
        
    def run_decay(self, npc_name: str):
        memories_doc = self.repo.load_memories(npc_name)
        memories = memories_doc.get("memories", [])
        
        for mem in memories:
            if mem.get("storage") == "STM":
                freshness = mem.get("freshness", 1.0)
                decay_rate = mem.get("decay_rate", 0.1)
                mem["freshness"] = max(0.0, freshness - decay_rate)
                
        memories_doc["memories"] = memories
        self.repo.save_memories(npc_name, memories_doc)
        
    def run_promotion(self, npc_name: str):
        memories_doc = self.repo.load_memories(npc_name)
        memories = memories_doc.get("memories", [])
        
        for mem in memories:
            if mem.get("storage") == "STM":
                # Deterministic heuristic for promotion
                significance = mem.get("significance", 0.5)
                # For example, if significance is very high, promote to LTM
                if significance >= 0.8:
                    mem["storage"] = "LTM"
                    mem["decay_rate"] = 0.0 # LTMs don't decay as fast
                    
        memories_doc["memories"] = memories
        self.repo.save_memories(npc_name, memories_doc)
