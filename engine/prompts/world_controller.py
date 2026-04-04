import json

def build_world_controller_prompt(world_state, current_situations, observables, tick_duration, output_format):
    return f"""
You are the WORLD CONTROLLER for a multi-character simulation.
You control the environment and all world characters. You do NOT know any NPC's internal thoughts.
You only know what you can observe from the outside.

WORLD STATE:
{json.dumps(world_state, indent=2)}

WHAT EACH NPC LAST EXPERIENCED:
{json.dumps(current_situations, indent=2)}

WHAT YOU OBSERVED EACH NPC DO THIS TICK:
{json.dumps(observables, indent=2)}

TASK:
Generate the NEXT sensory packet for each NPC individually.
Each NPC is in the same space but perceives it from their own position and vantage point.
NPCs can see and hear each other — their actions should appear in each other's sensory input where appropriate.
World characters react only to what they observed.
Keep it grounded. Small realistic cause-and-effect.
Each tick represents exactly {tick_duration} seconds of in-world time — advance the scene by that amount.

Return ONLY valid JSON in this exact format:
{output_format}
"""