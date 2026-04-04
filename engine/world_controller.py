import sys
import json
from pathlib import Path

from config import global_settings as config
from engine.llm_client import llm_call, strip_fences, llm_call_with_validation
from engine.prompts import build_world_controller_prompt
from engine.validation import validate_sensory, ValidationError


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


def generate_next_situations_multi(world_state, current_situations, all_npc_actions, tick_number):
    """
    Generate the next sensory packet for each NPC.

    world_state        : world state dict (loaded from world_states/)
    current_situations : {npc_name: sensory_packet}
    all_npc_actions    : {npc_name: body_actions dict}
    tick_number        : the upcoming tick number (for situation_name field)
    Returns            : {npc_name: next sensory_packet}
    """
    npc_names = list(all_npc_actions.keys())

    observables = {}
    for name, actions in all_npc_actions.items():
        phys, speech = extract_observable(actions)
        observables[name] = {
            "physical": phys if phys else "no significant movement",
            "speech":   f'"{speech}"' if speech else "said nothing",
        }

    output_format = "{" + ", ".join(
        f'"{n}": {{"situation_name": "auto_tick_{tick_number}", "sight": "...", "hearing": "...", "feel": "...", "smell": "...", "taste": "..."}}'
        for n in npc_names
    ) + "}"

    tick_duration = world_state.get("tick_duration_seconds", 60)

    prompt = build_world_controller_prompt(
        world_state,
        current_situations,
        observables,
        tick_duration,
        output_format
    )

    result, debug_info = llm_call_with_validation(
        prompt,
        lambda data: validate_sensory(data, npc_names),
        label="WORLD",
        max_tokens=config.WORLD_MAX_TOKENS,
        temperature=config.WORLD_TEMPERATURE
    )
    
    if result is None:
        raise Exception("WORLD returned None after validation")
        
    return result
