import json
from pathlib import Path
import shutil

def migrate_all_memories(root_dir: Path):
    npcs_dir = root_dir / "npcs"
    for npc_dir in npcs_dir.iterdir():
        if not npc_dir.is_dir(): continue
        rw_dir = npc_dir / "read_write"
        if not rw_dir.exists(): continue
        
        memories_file = rw_dir / "memories.json"
        ltm_file = rw_dir / "long_term_memories.json"
        
        new_memories = {"schema_version": 1, "memories": []}
        
        if memories_file.exists():
            shutil.copy(memories_file, memories_file.with_suffix(".json.bak"))
            with open(memories_file, "r") as f:
                old_mem = json.load(f)
            
            # handle case where memory might already be migrated? No, let's assume old format
            stms = old_mem.get("short_term_memories", [])
            for m in stms:
                m["storage"] = "STM"
                m["significance"] = 0.5
                m["freshness"] = 1.0
                m["decay_rate"] = 0.1
                m["emotional_valence"] = 0.0
                m["schema_version"] = 1
                new_memories["memories"].append(m)
                
        if ltm_file.exists():
            shutil.copy(ltm_file, ltm_file.with_suffix(".json.bak"))
            with open(ltm_file, "r") as f:
                old_ltm = json.load(f)
            # old format was usually a list or a dict?
            if isinstance(old_ltm, list):
                ltms = old_ltm
            elif isinstance(old_ltm, dict):
                ltms = old_ltm.get("long_term_memories", [])
            else:
                ltms = []
                
            for m in ltms:
                if isinstance(m, dict):
                    m["storage"] = "LTM"
                    m["significance"] = 1.0
                    m["freshness"] = 1.0
                    m["decay_rate"] = 0.0
                    m["emotional_valence"] = 0.0
                    m["schema_version"] = 1
                    new_memories["memories"].append(m)
        
        with open(memories_file, "w") as f:
            json.dump(new_memories, f, indent=2)
            
        if ltm_file.exists():
            ltm_file.unlink()
            
if __name__ == "__main__":
    migrate_all_memories(Path(__file__).parent.parent.parent)
