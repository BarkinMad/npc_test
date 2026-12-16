# AI NPC System — Full Overview

## 1. Concept

This system is designed to create realistic, autonomous NPCs using large language models (LLMs). Each NPC:
- Has its own personality and identity (identity.json)
- Maintains memories (short-term and long-term)
- Forms opinions based on sensory input and past experiences
- Can output actions in a structured format, like body movements or speech
- Receives input only via senses, simulating human perception
- Updates its memory dynamically, with freshness, intensity, and decay mechanics

The goal: NPCs that behave realistically and respond uniquely to player interaction.

## 2. File Structure

W:.
├───feed
│   ├───input
│   │       instructions.txt
│   │       template_sensory_packet.json
│   │       
│   └───output
│           template_act.json
│           template_memory.json
│           template_opinion.json
│           
├───npcs
│   ├───DanDan
│   │   ├───read_only
│   │   │       identity.json
│   │   │       
│   │   └───read_write
│   │           long_term_memories.json
│   │           memories.json
│   │           
│   └───Liora
│       ├───read_only
│       │       identity.json
│       │       
│       └───read_write
│               long_term_memories.json
│               memories.json
│               
└───simulation
        llm_act.py
        llm_think.py
        llm_think_openrouter.py
        run.py
        update_memories.py

## 3. Core Components

### A. NPC Files
- read_only/identity.json
  Stores the NPC’s identity, personality, appearance, and backstory.

- read_write/memories.json
  Short-term memories during gameplay.

- read_write/long_term_memories.json
  Pre-existing memories.
  - Freshness values start at 1.0
  - Magnitude/intensity defined by LLM at creation
  - Can decay or increase over time depending on external algorithm or LLM reminder

### B. Feed Files
- feed/input/template_sensory_packet.json
  NPC receives all input through this structure (simulates 5 senses):

{
  "sight": "...",
  "hearing": "...",
  "feel": "...",
  "smell": "...",
  "taste": "..."
}

- feed/output/template_memory.json
  LLM outputs updated memories this tick.

- feed/output/template_opinion.json
  LLM outputs opinions formed this tick.

- feed/output/template_act.json
  LLM outputs action API, detailing each limb, movement, or speech.

### C. Memory Structure
Each memory object has:

{
  "id": "mem_001",
  "desc": "Description of memory",
  "date": "YYYY-MM-DD",
  "feelings": "...",
  "long_term_effect": "...",
  "mag": 0.0,       // LLM decides intensity
  "fresh": 1.0,     // starts at 1.0
  "freshdiff": 0.0, // change in freshness since last processing
  "expiration": null // optional expiration date
}

- Freshness decay is handled by a script (update_memories.py)
- Memories can increase in freshness if reminded or triggered by events
- Memories can change content without changing freshness (misremembered, altered, etc.)

### D. Action Output Template
LLM outputs actions in JSON format:

{
  "tick_id": "...",
  "body": {
    "arm1": "...",
    "arm2": "...",
    "leg1": "...",
    "leg2": "...",
    "mouth": "...",
    "eyes": "...",
    "head": "...",
    "neck": "...",
    ...
  }
}

- Not all fields must be filled every tick
- Output is fed into the simulation/game engine

### E. THINK / ACT Cycle
- THINK:
  - Receives sensory packet
  - Updates memories and long-term memories
  - Forms opinions
  - Produces internal monologue (optional)
- ACT:
  - Reads last THINK output
  - Generates body action outputs using template_act.json
  - Tick ID is used to link THINK → ACT

### F. Memory Mechanics
- Each memory has:
  - Magnitude (mag) defined by LLM at creation
  - Freshness (fresh) starts at 1.0
  - Freshdiff (change since last update)
- External script decays freshness over time
- Memories can:
  - Decay
  - Be reinforced (freshness increases)
  - Be altered without freshness changing

### G. LLM Integration
- Current testing uses OpenRouter API (or any CLI LLM)
- LLM is fed:
  - Identity JSON
  - Sensory packet
  - Memories JSON
  - Long-term memories JSON
- LLM outputs:
  - Updated memories
  - Opinions
  - Internal monologue (for testing)
- ACT can be implemented similarly

## 4. Testing Setup
1. Populate NPC identity and empty memories.
2. Create sensory packet template.
3. Run `simulation/llm_think_openrouter.py`
4. Check outputs:
   - feed/output/template_memory.json
   - feed/output/template_opinion.json
   - NPC memories.json updated
5. Swap LLM models or API endpoints as needed.
6. Optional: implement ACT cycle later.