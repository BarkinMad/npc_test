import json

def build_think_prompt(identity, sensory_packet, memories, long_term_memories, tick_id):
    return f"""
NPC IDENTITY:
{json.dumps(identity)}

SENSORY INPUT:
{json.dumps(sensory_packet)}

MEMORIES:
Short-term: {json.dumps(memories["short_term_memories"])}
Long-term: {json.dumps(long_term_memories)}

TASK:
You are an NPC. Process the sensory input, update memories, form opinions.
Only add NEW short-term memories from this sensory input. Do not repeat existing memories.
Each memory must use ONLY these fields: id, desc, date, feelings, long_term_effect. No other fields.
Return ONLY valid JSON:
{{"tick_id": "{tick_id}", "memories_updated": [...], "opinions_formed": [...], "internal_monologue": "..."}}
"""