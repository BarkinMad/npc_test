import json
from pathlib import Path

class NPCRepository:
    def __init__(self, root_dir: Path):
        self.root_dir = root_dir

    def npc_rw(self, name): return self.root_dir / f"npcs/{name}/read_write"
    def npc_ro(self, name): return self.root_dir / f"npcs/{name}/read_only"

    def load_identity(self, name):
        with open(self.npc_ro(name) / "identity.json", "r", encoding="utf-8") as f:
            return json.load(f)

    def load_memories(self, name):
        with open(self.npc_rw(name) / "memories.json", "r", encoding="utf-8") as f:
            return json.load(f)

    def save_memories(self, name, data):
        import tempfile, os
        path = self.npc_rw(name) / "memories.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile("w", dir=path.parent, suffix=".tmp", delete=False, encoding="utf-8") as f:
            json.dump(data, f, indent=2)
            tmp_path = f.name
        os.replace(tmp_path, path)

    def load_long_term_memories(self, name):
        with open(self.npc_rw(name) / "long_term_memories.json", "r", encoding="utf-8") as f:
            return json.load(f)


class SceneRepository:
    def __init__(self, root_dir: Path):
        self.root_dir = root_dir

    def load_situation(self, situation_name):
        with open(self.root_dir / "situations" / f"{situation_name}.json", "r", encoding="utf-8") as f:
            return json.load(f)


class SimulationStateRepository:
    def __init__(self, root_dir: Path):
        self.root_dir = root_dir

    def load_world_state(self, world_name):
        with open(self.root_dir / "world_states" / f"{world_name}.json", "r", encoding="utf-8") as f:
            return json.load(f)


class LogRepository:
    def __init__(self, run_dir: Path):
        self.run_dir = run_dir

    def save_log(self, filename, data):
        import tempfile, os
        path = self.run_dir / filename
        path.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile("w", dir=path.parent, suffix=".tmp", delete=False, encoding="utf-8") as f:
            json.dump(data, f, indent=2)
            tmp_path = f.name
        os.replace(tmp_path, path)
