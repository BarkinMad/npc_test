import sys
import json
from pathlib import Path

from config import global_settings as config
from engine.llm_client import llm_call, strip_fences, llm_call_with_validation
from engine.prompts import build_world_controller_prompt
from engine.validation import validate_sensory, ValidationError
from engine.world.state import WorldStateManager


def extract_observable(body_actions):
    """Pull only what the world can see/hear from a body_actions dict."""
    observable = {}
    speech = None
    for part, action in body_actions.items():
        if not action or action.lower() == "idle":
            continue
        if part == "mouth" and "say:" in action.lower():
            speech = action[action.lower().index("say:") + 4:].strip().strip("'\"")
        else:
            observable[part] = action
    return observable, speech


def generate_next_situations_multi(world_state_mgr: WorldStateManager, all_npc_actions, tick_number):
    """
    Generate the next sensory packet for each NPC.

    world_state_mgr : WorldStateManager instance
    all_npc_actions : {npc_name: body_actions dict}
    tick_number     : the upcoming tick number (for situation_name field)
    Returns         : {npc_name: next sensory_packet}
    """
    # 1. Deterministic state updates
    world_state_mgr.apply_actions(all_npc_actions)
    
    # 2. LLM Narrative resolution
    npc_names = list(all_npc_actions.keys())

    # Anonymize player NPC names before they reach the LLM.
    # World NPCs (bartender, businessman, etc.) keep their names — they're part of
    # the scene description and Liora/DanDan can reasonably learn them.
    # Player NPCs should only be known by physical description.
    npc_labels   = {name: f"NPC_{i+1}" for i, name in enumerate(npc_names)}
    label_to_name = {v: k for k, v in npc_labels.items()}

    # Anonymize observables keys
    anon_observables = {}
    for name, actions in all_npc_actions.items():
        phys, speech = extract_observable(actions)
        anon_observables[npc_labels[name]] = {
            "physical": phys if phys else "no significant movement",
            "speech":   f'"{speech}"' if speech else "said nothing",
        }

    # Anonymize entity keys in the world state snapshot
    snapshot = world_state_mgr.snapshot()
    anon_entities = {}
    for eid, edata in snapshot.get("entities", {}).items():
        label = npc_labels.get(eid, eid)
        anon_entities[label] = {**edata, "id": label}
    anon_snapshot = {**snapshot, "entities": anon_entities}

    # Output format uses labels — we remap back after
    output_format = "{" + ", ".join(
        f'"{npc_labels[n]}": {{"situation_name": "auto_tick_{tick_number}", "sight": "...", "hearing": "...", "feel": "...", "smell": "...", "taste": "..."}}'
        for n in npc_names
    ) + "}"

    prompt = build_world_controller_prompt(
        anon_snapshot,
        anon_observables,
        world_state_mgr.tick_duration,
        tick_number,
        output_format
    )

    result, debug_info = llm_call_with_validation(
        prompt,
        lambda data: validate_sensory(data, list(npc_labels.values())),
        label="WORLD",
        max_tokens=config.WORLD_MAX_TOKENS,
        temperature=config.WORLD_TEMPERATURE
    )
    
    if result is None:
        raise Exception("WORLD returned None after validation")

    # Remap label keys back to real NPC names
    return {label_to_name[label]: packet for label, packet in result.items()}
