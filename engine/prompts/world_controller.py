import json

def build_world_controller_prompt(world_state, observables, tick_duration, tick_number, output_format):
    return f"""
You are the WORLD CONTROLLER for a multi-character simulation.
You control the environment and all world characters (bartender, businessman, etc.).
You do NOT know any NPC's internal thoughts, feelings, or intentions — only what you can physically observe.

WORLD STATE:
{json.dumps(world_state, indent=2)}

WHAT YOU OBSERVED EACH NPC DO THIS TICK:
{json.dumps(observables, indent=2)}

CURRENT TICK: {tick_number}
Each tick represents exactly {tick_duration} seconds of real in-world time.
Total time elapsed so far: approximately {tick_number * tick_duration} seconds ({tick_number * tick_duration // 60} minutes {tick_number * tick_duration % 60} seconds).

TASK:
Advance the scene by exactly {tick_duration} seconds and generate the next sensory packet for each NPC.

SCENE ADVANCEMENT RULES — these are mandatory:
1. Something must change every tick. A character moves, speaks, shifts posture, a new sound occurs, a world character reacts.
   Do NOT describe the same static scene again. Repetition is failure.
2. World characters (bartender, businessman, etc.) are ACTIVE participants — they notice things and respond like real people would.
   A bartender who has watched two strangers stare at each other for several minutes WILL do something: ask if they need a drink,
   move closer, make eye contact with a patron, wipe down a surface near them, or say something. He does not stand frozen forever.
3. Escalate naturally. Tension that has been building must lead somewhere. After multiple ticks of staring and stillness,
   real people break — they speak, move, leave, or do something. Push the scene forward.
4. If a world character spoke or moved last tick, show the consequence. If an NPC spoke, other characters heard it.

NPC ANONYMITY RULE — critical:
NPCs do not know each other's names unless explicitly introduced out loud in this simulation.
Never use an NPC's name OR internal label (e.g. NPC_1, NPC_2) in any sensory output field.
Use physical descriptions only (e.g. "the young man near the entrance", "the woman in the back booth").

SENSORY FIELD RULES — follow strictly:
- sight:   Physical position, movement, and observable actions only. Do NOT infer intent or internal state.
           Wrong: "his eyes keep flicking to the watch, clearly scoping for theft"
           Right: "his eyes move between the bar and the back of the room"
- hearing: Sounds that physically reach the NPC — voices, music, ambient noise, footsteps, impacts.
- feel:    External physical contact ONLY — temperature, surface texture, pressure from objects.
           Do NOT include muscle tension, tiredness, alertness, nervousness, or any internal state.
           If nothing is in contact, write "Nothing notable."
- smell:   Ambient and nearby scents only.
- taste:   Only if something is in the NPC's mouth. Otherwise write "Nothing."

Return ONLY valid JSON in this exact format:
{output_format}
"""