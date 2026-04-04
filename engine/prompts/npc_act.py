import json

def build_act_prompt(identity, sensory_packet, think_output, tick_id, timestamp):
    return f"""
NPC IDENTITY:
{json.dumps(identity)}

SENSORY INPUT:
{json.dumps(sensory_packet)}

THINK RESULTS:
Opinions: {json.dumps(think_output.get("opinions_formed", []))}
Internal monologue: {think_output.get("internal_monologue", "")}

TASK:
Generate the NPC's physical body actions for this moment.
Set irrelevant limbs to "idle". Mouth can include speech e.g. "say: '...'"
Return ONLY valid JSON:
{{"tick_id": "{tick_id}", "timestamp": "{timestamp}", "body": {{"head": "...", "neck": "...", "eyes": "...", "mouth": "...", "torso": "...", "arm1": "...", "hand1": "...", "arm2": "...", "hand2": "...", "leg1": "...", "foot1": "...", "leg2": "...", "foot2": "..."}}}}
"""