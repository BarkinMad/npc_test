import argparse
import json
import uuid
import sys
import time
import logging
from pathlib import Path
from datetime import datetime
from config import global_settings as config
from engine.llm_client import llm_call_with_validation
from engine.world_controller import generate_next_situations_multi
from engine.prompts import build_think_prompt, build_act_prompt
from engine.validation import validate_think, validate_act
from engine.repositories import NPCRepository, SceneRepository, SimulationStateRepository, LogRepository
from engine.memory.manager import MemoryManager
from engine.world.state import WorldStateManager

# ============================================================
#  PATHS
# ============================================================
_ROOT = Path(__file__).parent.parent
SITUATIONS_FOLDER   = _ROOT / "situations"
WORLD_STATES_FOLDER = _ROOT / "world_states"
LOGS_FOLDER         = _ROOT / "logs"
SIMULATIONS_FOLDER  = _ROOT / "simulations"

RUN_DIR = None # Will be set in main()

# ============================================================
#  UTILS
# ============================================================
from dataclasses import dataclass
from typing import Any, Dict

@dataclass
class TickContext:
    tick_id: str
    timestamp: str

@dataclass
class NPCTickInput:
    npc_name: str
    sensory_packet: Dict[str, Any]

@dataclass
class NPCTickOutput:
    think_output: Dict[str, Any]
    act_output: Dict[str, Any]
    debug_info: Dict[str, Any]

def load_json(path):
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)

def save_json(path, data):
    import tempfile
    import os
    path_obj = Path(path)
    path_obj.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile("w", dir=path_obj.parent, suffix=".tmp", delete=False, encoding="utf-8") as f:
        json.dump(data, f, indent=2)
        tmp_path = f.name
    os.replace(tmp_path, path)

def timestamp_now():
    return datetime.now().isoformat()

# ============================================================
#  CHARACTER TICK
# ============================================================
def run_character_tick(ctx: "TickContext", input_data: "NPCTickInput", repo: NPCRepository, mem_mgr: MemoryManager):
    npc_name = input_data.npc_name
    sensory_packet = input_data.sensory_packet
    tick_id = ctx.tick_id
    timestamp = ctx.timestamp

    # 1. load
    identity = repo.load_identity(npc_name)
    
    # 2. decay
    mem_mgr.run_decay(npc_name)
    
    # 3. retrieve
    stms, ltms = mem_mgr.get_context_memories(npc_name)

    # 4. bias (subconscious) - TODO in phase 5

    # 5. build prompt → THINK
    mem_dict = {"short_term_memories": stms}
    think_prompt = build_think_prompt(identity, sensory_packet, mem_dict, ltms, tick_id)
    think_output, think_debug = llm_call_with_validation(
        think_prompt,
        lambda data: validate_think(data, tick_id),
        label=f"{npc_name} THINK"
    )
    debug_info = {"think": think_debug}

    if think_output is None:
        logging.error(f"[{npc_name}] THINK returned None after validation")
        raise Exception(f"[{npc_name}] THINK returned None after validation")

    # 6. append memories
    mem_mgr.add_memories(npc_name, think_output.get("memories_updated", []))
    
    # 7. promote
    mem_mgr.run_promotion(npc_name)

    # 8. build prompt → ACT
    act_prompt = build_act_prompt(identity, sensory_packet, think_output, tick_id, timestamp)
    act_output, act_debug = llm_call_with_validation(
        act_prompt,
        lambda data: validate_act(data, tick_id, timestamp),
        label=f"{npc_name} ACT"
    )
    debug_info["act"] = act_debug

    if act_output is None:
        logging.error(f"[{npc_name}] ACT returned None after validation")
        raise Exception(f"[{npc_name}] ACT returned None after validation")

    return NPCTickOutput(
        think_output=think_output,
        act_output=act_output,
        debug_info=debug_info
    )

# ============================================================
#  LOGGING
# ============================================================
def log_tick(npc_name, tick_id, timestamp, situation_name, sensory_packet, think_output, act_output, repo: LogRepository, debug_info=None, on_tick_logged=None):
    log_entry = {
        "tick_id":            tick_id,
        "timestamp":          timestamp,
        "npc":                npc_name,
        "situation":          situation_name,
        "sensory_input":      sensory_packet,
        "memories_updated":   think_output.get("memories_updated", []),
        "opinions_formed":    think_output.get("opinions_formed", []),
        "internal_monologue": think_output.get("internal_monologue", ""),
        "body_actions":       act_output.get("body", {}),
    }
    if debug_info:
        log_entry["debug_info"] = debug_info
        
    time_str      = timestamp[11:19].replace(":", "-")
    filename      = f"{timestamp[:10]}_{time_str}_{npc_name}_{tick_id[:8]}.json"
    repo.save_log(filename, log_entry)
    
    if on_tick_logged:
        output_dir = RUN_DIR if RUN_DIR else LOGS_FOLDER
        on_tick_logged(log_entry, output_dir, output_dir / filename)

# ============================================================
#  CLI
# ============================================================
def parse_args():
    parser = argparse.ArgumentParser(description="Run the NPC simulation engine.")
    parser.add_argument(
        "--manifest",
        default="default",
        help="Simulation manifest name (default: default)",
    )
    parser.add_argument(
        "-w", "--world",
        help="Override world state name from manifest",
    )
    parser.add_argument(
        "-t", "--ticks",
        type=int,
        help="Override number of ticks from manifest",
    )
    parser.add_argument(
        "-n", "--npc",
        action="append",
        metavar="NAME:SITUATION",
        dest="npcs",
        help="Add an NPC as Name:starting_situation. Can be repeated. Overrides manifest NPCS list if provided.",
    )
    parser.add_argument(
        "--model",
        default=None,
        help="Override the LLM model from config (e.g. deepseek/deepseek-v3.2)",
    )
    parser.add_argument(
        "--delay",
        type=float,
        default=None,
        help=f"Seconds between NPC ticks (default: {config.NPC_TICK_DELAY})",
    )
    parser.add_argument(
        "--resume",
        action="store_true",
        help="Resume simulation from the latest checkpoint if it exists",
    )
    parser.add_argument(
        "--fresh-memories",
        action="store_true",
        dest="fresh_memories",
        help="Back up and clear all NPC memories before running",
    )
    return parser.parse_args()


def clear_memories(npc_names: list[str], repo: NPCRepository, timestamp: str):
    """Back up each NPC's memories.json then reset it to an empty state."""
    for name in npc_names:
        rw_dir = repo.npc_rw(name)
        memories_path = rw_dir / "memories.json"
        if not memories_path.exists():
            continue
        backup_path = rw_dir / f"memories.backup.{timestamp}.json"
        backup_path.write_text(memories_path.read_text(encoding="utf-8"), encoding="utf-8")
        logging.info(f"[{name}] memories backed up → {backup_path.name}")
        repo.save_memories(name, {"schema_version": 1, "memories": []})
        logging.info(f"[{name}] memories cleared")


# ============================================================
#  MAIN LOOP
# ============================================================
def main():
    global RUN_DIR
    args = parse_args()

    # Load manifest
    manifest_path = SIMULATIONS_FOLDER / f"{args.manifest}.json"
    if not manifest_path.exists():
        logging.error(f"Manifest not found: {manifest_path}")
        return
    manifest = load_json(manifest_path)

    world_name = args.world if args.world is not None else manifest.get("world_state_name", "bar_late_night")
    num_ticks  = args.ticks if args.ticks is not None else manifest.get("num_ticks", 5)
    delay      = args.delay if args.delay is not None else config.NPC_TICK_DELAY

    if args.model:
        config.MODEL_NAME = args.model

    npcs = manifest.get("npcs", [])
    if args.npcs:
        npcs = []
        for entry in args.npcs:
            if ":" not in entry:
                logging.error(f"Invalid --npc format '{entry}' — expected Name:starting_situation")
                return
            name, situation = entry.split(":", 1)
            npcs.append({"name": name.strip(), "starting_situation": situation.strip()})

    checkpoint_path = _ROOT / "checkpoint.json"
    start_tick = 1

    if args.resume and checkpoint_path.exists():
        logging.info("Resuming from checkpoint...")
        checkpoint = load_json(checkpoint_path)
        world_state_mgr = WorldStateManager(checkpoint["world_state"])
        current_situations = checkpoint["current_situations"]
        start_tick = checkpoint["next_tick_num"]
        npc_names = list(current_situations.keys())
    else:
        scene_repo = SceneRepository(_ROOT)
        state_repo = SimulationStateRepository(_ROOT)
        world_state_dict = state_repo.load_world_state(world_name)
        world_state_mgr = WorldStateManager(world_state_dict)
        current_situations = {
            cfg["name"]: scene_repo.load_situation(cfg["starting_situation"])
            for cfg in npcs
        }
        npc_names = [cfg["name"] for cfg in npcs]

    run_timestamp = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
    RUN_DIR = LOGS_FOLDER / f"run_{run_timestamp}"
    RUN_DIR.mkdir(parents=True, exist_ok=True)
    
    run_manifest = {
        "world_state": world_name,
        "num_ticks": num_ticks,
        "npcs": npcs,
        "start_time": datetime.now().isoformat()
    }
    save_json(RUN_DIR / "manifest.json", run_manifest)

    logging.info(f"SIMULATION  |  World: {world_name}  |  {num_ticks} ticks")
    logging.info(f"NPCs: {', '.join(npc_names)}")
    logging.info(f"Logs: {RUN_DIR}")
    if start_tick > 1:
        logging.info(f"Resuming from tick {start_tick}")

    npc_repo = NPCRepository(_ROOT)
    log_repo = LogRepository(RUN_DIR)

    if args.fresh_memories:
        clear_memories(npc_names, npc_repo, run_timestamp)
    mem_mgr = MemoryManager(npc_repo, config)

    for tick_num in range(start_tick, num_ticks + 1):
        logging.info(f"--- TICK {tick_num}/{num_ticks} ---")

        tick_id   = str(uuid.uuid4())
        timestamp = timestamp_now()
        all_act_outputs = {}

        for npc_name in npc_names:
            logging.info(f"[{npc_name}] running character tick...")
            try:
                ctx = TickContext(tick_id=tick_id, timestamp=timestamp)
                tick_input = NPCTickInput(npc_name=npc_name, sensory_packet=current_situations[npc_name])
                tick_output = run_character_tick(ctx, tick_input, npc_repo, mem_mgr)
                think_output = tick_output.think_output
                act_output = tick_output.act_output
                debug_info = tick_output.debug_info
            except Exception as e:
                logging.error(f"[{npc_name}] FAILED: {e}. Defaulting to idle action.")
                think_output = {
                    "tick_id": tick_id,
                    "memories_updated": [],
                    "opinions_formed": [],
                    "internal_monologue": f"Error processing thought: {e}"
                }
                act_output = {
                    "tick_id": tick_id,
                    "timestamp": timestamp,
                    "body": {
                        "head": "idle", "neck": "idle", "eyes": "idle", "mouth": "idle",
                        "torso": "idle", "arm1": "idle", "hand1": "idle", "arm2": "idle",
                        "hand2": "idle", "leg1": "idle", "foot1": "idle", "leg2": "idle",
                        "foot2": "idle"
                    }
                }
                debug_info = {}
            
            def default_on_tick_logged(log_entry, logs_folder, log_path):
                from render.format_logs import format_tick
                # fallback output
                out_folder = logs_folder if logs_folder else LOGS_FOLDER
                readable_path = out_folder / "readable" / (log_path.stem + ".txt")
                readable_text = format_tick(log_entry)
                Path(readable_path).parent.mkdir(parents=True, exist_ok=True)
                with open(readable_path, "w", encoding="utf-8") as f:
                    f.write(readable_text)
                # Note: keeping print for readable output rendering, but standardizing simulation progress to logging

            all_act_outputs[npc_name] = act_output
            log_tick(npc_name, tick_id, timestamp,
                     current_situations[npc_name].get("situation_name", f"tick_{tick_num}"),
                     current_situations[npc_name], think_output, act_output, log_repo, debug_info,
                     on_tick_logged=default_on_tick_logged)
            time.sleep(delay)

        if tick_num < num_ticks:
            logging.info(f"[WORLD] generating tick {tick_num + 1} for all NPCs...")
            try:
                current_situations = generate_next_situations_multi(
                    world_state_mgr,
                    {name: out.get("body", {}) for name, out in all_act_outputs.items()},
                    tick_num + 1,
                )
            except Exception as e:
                logging.error(f"[WORLD] FAILED: {e}")
                return
            
            save_json(checkpoint_path, {
                "world_state": world_state_mgr.snapshot(),
                "current_situations": current_situations,
                "next_tick_num": tick_num + 1
            })

    if checkpoint_path.exists():
        checkpoint_path.unlink()

    logging.info("SIMULATION COMPLETE")


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    main()
