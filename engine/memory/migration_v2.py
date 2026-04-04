import json
from pathlib import Path
import shutil

def migrate_all(root_dir: Path):
    npcs_dir = root_dir / "npcs"
    for npc_dir in npcs_dir.iterdir():
        if not npc_dir.is_dir(): continue
        ro_dir = npc_dir / "read_only"
        
        ident_file = ro_dir / "identity.json"
        if ident_file.exists():
            with open(ident_file, "r") as f:
                data = json.load(f)
            if "schema_version" not in data:
                data["schema_version"] = 1
                data["perception_modifiers"] = data.get("perception_modifiers", [])
                data["physical_capabilities"] = data.get("physical_capabilities", [])
                with open(ident_file, "w") as f:
                    json.dump(data, f, indent=2)
                    
    ws_dir = root_dir / "world_states"
    for ws_file in ws_dir.glob("*.json"):
        with open(ws_file, "r") as f:
            data = json.load(f)
        if "schema_version" not in data:
            data["schema_version"] = 1
            with open(ws_file, "w") as f:
                json.dump(data, f, indent=2)

if __name__ == "__main__":
    migrate_all(Path(__file__).parent.parent.parent)
