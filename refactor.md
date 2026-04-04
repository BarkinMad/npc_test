# Unified Codebase Review & Design Audit

---

## 1. CRITICAL FIXES

These must be addressed before any feature work. Each risks data loss, silent corruption, or hard-blocks planned capabilities.

---

### 1.1 Unbounded Memory Accumulation → Silent Prompt Overflow

**Where:** `engine/run_simulation.py` → `run_character_tick()`, the path that loads `short_term_memories`, injects the full list into the THINK prompt, then appends new entries.

**Problem:** Every tick appends new memory entries. The list grows monotonically. When serialized into the THINK prompt, it will eventually exceed the model's context window or crowd out the sensory packet and instructions. This is the single most dangerous runtime bug because it is **completely silent** — the LLM simply receives a truncated prompt and produces degraded output. After ~20–30 ticks, behavior will deteriorate unpredictably.

**Immediate fix:**
```python
# config.py
MAX_SHORT_TERM_MEMORIES = 25

# In run_character_tick(), before building the THINK prompt:
memories_for_prompt = short_term_memories[-MAX_SHORT_TERM_MEMORIES:]
```

**Proper fix (aligns with memory promotion plan):** Introduce a token-budget-aware memory selector in `engine/memory_manager.py` that picks the N most recent + K most significant memories within a configurable token budget. This directly enables the memory promotion/decay feature (see §5.4).

---

### 1.2 Duplicate Memory Writes on Retry

**Where:** `engine/run_simulation.py` → `run_character_tick()`, the retry loop wrapping THINK.

**Problem:** If the retry loop wraps `LLM call → validate → extend memories → save`, and failure happens after the in-memory `extend()` but before save completes, a retry re-runs the LLM, gets new memories, and extends again — but the first extension is still in the in-memory list. This produces duplicate entries that compound over ticks.

**Fix:** Stage all outputs; persist exactly once after the retry loop exits with a valid result:

```python
# Retry loop — only produces validated output
think_output = None
for attempt in range(VALIDATION_RETRIES + 1):
    raw = llm_call(think_prompt, NPC_MAX_TOKENS, NPC_TEMPERATURE)
    try:
        think_output = validate_think(json.loads(strip_fences(raw)), tick_id)
        break
    except ValidationError:
        if attempt == VALIDATION_RETRIES:
            raise
        continue

# Mutation happens exactly once, outside the retry loop
short_term_memories.extend(think_output["new_memories"])
atomic_write_json(memories_path, {"short_term_memories": short_term_memories})
```

Additionally, enforce idempotency: short-term memories should carry a unique key such as `(tick_id, memory_id)` so duplicates can be detected and rejected.

---

### 1.3 Non-Atomic File Writes → Memory Corruption

**Where:** `engine/run_simulation.py` → every `json.dump()` call that writes to `read_write/` directories.

**Problem:** If the process is interrupted (Ctrl-C, crash, OOM kill) during `json.dump()`, the file will be truncated. On next run, `json.load()` will fail or return partial data. The NPC permanently loses all memories.

**Fix:**
```python
import os, tempfile

def atomic_write_json(filepath, data):
    dir_name = os.path.dirname(filepath)
    with tempfile.NamedTemporaryFile('w', dir=dir_name, suffix='.tmp', delete=False) as f:
        json.dump(data, f, indent=2)
        tmp_path = f.name
    os.replace(tmp_path, filepath)  # Atomic on POSIX and Windows
```

Apply to every `json.dump` targeting `read_write/` directories and log files.

---

### 1.4 No Crash Recovery / Checkpointing

**Where:** `engine/run_simulation.py` → `main()`. The variable `current_situations` exists only in memory.

**Problem:** A 50-tick simulation that crashes at tick 37 loses all intermediate world state. The only artifacts are per-tick log files, which don't contain enough structured data to reconstruct `current_situations` for resumption.

**Fix:** After each tick completes, write a checkpoint:

```python
def save_checkpoint(tick_id, current_situations, world_state, run_dir):
    checkpoint = {
        "tick_id": tick_id,
        "current_situations": current_situations,
        "world_state": world_state,
        "timestamp": datetime.now().isoformat()
    }
    atomic_write_json(os.path.join(run_dir, "checkpoint.json"), checkpoint)
```

Add a `--resume` CLI flag that loads the checkpoint and continues from `tick_id + 1`. Once the structured `WorldState` object is introduced (§5.2), checkpointing becomes a simple serialization of its snapshot.

---

### 1.5 API Key Hardcoded in Source

**Where:** `config.py`, line 1.

**Problem:** This will be committed to version control. Every fork, collaborator, or accidental push leaks the key.

**Fix:**
```python
# config.py
import os
from dotenv import load_dotenv

load_dotenv()

OPENROUTER_API_KEY = os.environ["OPENROUTER_API_KEY"]  # Hard fail if missing
```

Add `.env` to `.gitignore`. Provide a `.env.example`:
```
OPENROUTER_API_KEY=your_key_here
```

---

### 1.6 `sys.path` Manipulation Instead of Package Structure

**Where:** Every module in `engine/`, `render/`, and likely all entry points.

**Problem:** `sys.path.insert(0, ...)` is fragile. It breaks when: the working directory changes, pytest discovers tests, the project is installed as a package, or imports are resolved from a different entry point.

**Fix:** Convert to a proper Python package:

```
npc_simulation/
├── pyproject.toml
├── .env
├── .env.example
├── .gitignore
├── npc_simulation/
│   ├── __init__.py
│   ├── config.py
│   ├── engine/
│   │   ├── __init__.py
│   │   ├── simulation_runner.py
│   │   ├── world_controller.py
│   │   ├── memory_manager.py
│   │   ├── validation.py
│   │   ├── llm_client.py
│   │   └── prompts/
│   │       ├── __init__.py
│   │       ├── npc_think.py
│   │       ├── npc_act.py
│   │       └── world_controller.py
│   ├── render/
│   │   ├── __init__.py
│   │   └── format_logs.py
│   └── schemas/
│       ├── __init__.py
│       └── definitions.py
├── data/
│   ├── npcs/
│   ├── world_states/
│   ├── situations/
│   └── simulations/        # Manifest files
├── logs/
└── tests/
```

Install in dev mode: `pip install -e .`

All imports become clean:
```python
from npc_simulation.engine.llm_client import llm_call
from npc_simulation.schemas.definitions import BODY_PARTS
```

This is a **prerequisite** for testability, CI, and the parallel execution feature. Do it first.

---

### 1.7 No Error Isolation Between NPCs

**Where:** `engine/run_simulation.py` → `main()`, the loop calling `run_character_tick()`.

**Problem:** If any NPC's LLM call fails after all retries, the exception propagates and kills the entire simulation. In a 6-NPC simulation, one flaky response kills everyone's tick.

**Fix:**
```python
for npc in npcs:
    try:
        think, act = run_character_tick(npc["name"], current_situations[npc["name"]], tick_id, timestamp)
        all_actions[npc["name"]] = act
    except Exception as e:
        logger.error(f"NPC {npc['name']} failed at tick {tick_id}: {e}")
        all_actions[npc["name"]] = generate_idle_action(tick_id, timestamp)
```

The world controller then treats the failed NPC as having done nothing — physically valid ("they stood still and said nothing"). Other NPCs continue unaffected.

---

### 1.8 Raw LLM Responses Not Preserved

**Where:** `engine/validation.py`, `engine/llm_client.py`, `engine/run_simulation.py`.

**Problem:** Validation may silently "fix" bad model outputs without preserving the original. This causes debugging blindness and hides model drift over time.

**Fix:** Log **raw prompt**, **raw response**, **validated response**, and **fix count with reasons** for every THINK/ACT/WORLD call. Store raw + normalized forms in the per-tick log:

```python
log_entry = {
    "raw_response": raw_text,
    "validated_response": validated_output,
    "fixes_applied": fix_count,
    "fix_details": fix_reasons  # e.g., ["missing field: eyes → filled 'idle'", ...]
}
```

---

### Priority Order for Critical Fixes

1. Fix retry/persistence to prevent memory duplication (1.2)
2. Atomic file writes (1.3)
3. Package structure (1.6) — everything else depends on clean imports
4. Config from environment (1.5)
5. Memory accumulation cap (1.1)
6. NPC error isolation (1.7)
7. Checkpointing (1.4)
8. Raw response logging (1.8)

---

## 2. DESIGN LAYER VIOLATIONS

---

### 2.1 Engine Depends on Renderer

**Where:** `engine/run_simulation.py` imports `format_tick` from `render/format_logs.py`.

**Problem:** The simulation engine's execution path depends on a presentation module. A bug in the renderer crashes the simulation. You can't run the engine headless without render/. The render module can't be refactored independently.

**Fix:** The engine should only produce structured JSON logs. Move formatting to a separate CLI command:

```bash
# Engine only writes JSON:
python -m npc_simulation.engine.simulation_runner --manifest simulations/bar_scene.json

# Separate rendering:
python -m npc_simulation.render.format_logs --input logs/run_xxx/ --output readable/
```

If real-time readable output is desired during simulation, use a callback/hook pattern:

```python
def main(on_tick_complete=None):
    ...
    if on_tick_complete:
        on_tick_complete(tick_data)
```

The CLI entry point wires in a formatting callback; the engine itself never imports render.

---

### 2.2 Simulation Scenario Defaults Hardcoded in Engine

**Where:** `engine/run_simulation.py`, the top-level `NPCS`, `WORLD_STATE_NAME`, `NUM_TICKS` constants.

**Problem:** These are *scenario configuration*, not engine code. They tangle "what simulation to run" with "how to run a simulation."

**Fix:** Extract to a simulation manifest file:

```json
// data/simulations/bar_scene.json
{
  "world_state": "bar_late_night",
  "num_ticks": 5,
  "npcs": [
    {"name": "DanDan", "starting_situation": "the_mark_01"},
    {"name": "Liora",  "starting_situation": "liora_bar_01"}
  ]
}
```

CLI: `python -m npc_simulation.engine.simulation_runner --manifest data/simulations/bar_scene.json --ticks 10`

CLI flags override manifest values. The engine has no hardcoded scenario knowledge.

---

### 2.3 Schemas Defined Inside Validation Logic

**Where:** `engine/validation.py` defines `BODY_PARTS`, `MEMORY_FIELDS`, `SENSORY_FIELDS`, `THINK_REQUIRED`, `ACT_REQUIRED`.

**Problem:** These are data model definitions that should be shared across the codebase. The world controller needs body parts. The memory manager needs memory fields. Prompt builders need sensory fields. Having them in `validation.py` forces everything to import from the validator.

**Fix:** Create `schemas/definitions.py` using Pydantic models. Validation wraps these models with the FIX_TOLERANCE auto-fix loop. See §4 for the full schema definitions.

---

### 2.4 Prompt Construction Embedded in Domain Logic

**Where:** `engine/world_controller.py` → `generate_next_situations_multi()` builds prompts inline. `engine/run_simulation.py` → `run_character_tick()` builds THINK and ACT prompts inline.

**Problem:** Prompt engineering is a rapidly iterated concern. Embedding it in business logic means every prompt tweak requires modifying core engine files. It also makes prompts untestable in isolation.

**Fix:** Create `engine/prompts/`:
```
engine/prompts/
├── __init__.py
├── npc_think.py      # build_think_prompt(identity, memories, sensory, tick_context) → str
├── npc_act.py        # build_act_prompt(identity, think_output, sensory, tick_context) → str
└── world_controller.py  # build_world_prompt(world_state, situations, actions, tick) → str
```

Each returns a plain string. Engine modules call these builders but never construct prompt text directly. This enables versioning, A/B testing, and isolated prompt testing.

---

### 2.5 `run_character_tick()` Conflates Too Many Responsibilities

**Where:** `engine/run_simulation.py` → `run_character_tick()`.

**Problem:** One function handles file I/O, prompt assembly, LLM calls, validation, memory mutation, and persistence. This prevents clean testing, parallelization, or swapping any single concern.

**Boundaries to enforce:**
- **Repository layer** for loading/saving NPC state (file I/O)
- **Prompt builders** for THINK/ACT prompts
- **LLM client** for API calls with retry
- **Validation** for schema enforcement
- **Memory service** for promotion/decay/retrieval
- **Orchestration** function that composes them

---

### 2.6 `world_controller.py` Mixes Physics, Prompting, LLM Access, and Validation

**Where:** `engine/world_controller.py`.

**Problem:** This module simultaneously acts as simulation resolver, LLM adapter, sensory generator, and validator caller. You can't later replace LLM adjudication with deterministic physics without rewriting the whole module.

**Target boundaries:**
- `WorldState` → applies actions, mutates state (deterministic code)
- `PerceptionService` → derives per-NPC sensory packets (deterministic code)
- `WorldNarratorLLM` → converts structured state changes into natural language (LLM call)
- `Validation` → schema enforcement only

---

### 2.7 Sensory Packets Used as Continuity State

**Where:** `engine/world_controller.py` + `engine/run_simulation.py`.

**Problem:** Per-NPC perception is a **derived view**, not the source of truth. Currently it carries the continuity burden that belongs to world state.

**Boundary to enforce:** `WorldState` → `PerceptionService` → `SensoryPacket`. Never the reverse. The mutable `WorldState` object is the single source of truth for world continuity.

---

### 2.8 `config.py` as Global Runtime State

**Where:** `config.py`.

**Problem:** Infrastructure config is imported directly as module-level globals throughout the codebase. This prevents environment-specific configuration, per-component settings, and testing with alternate configs.

**Fix:** Use a typed settings class:

```python
from dataclasses import dataclass

@dataclass
class LLMSettings:
    model_name: str
    endpoint: str
    max_tokens: int
    temperature: float

@dataclass
class Settings:
    openrouter_api_key: str
    npc_llm: LLMSettings
    world_llm: LLMSettings
    validation_retries: int
    fix_tolerance: int
    npc_tick_delay: int
```

Inject the `Settings` instance into services. CLI/environment determines settings; domain code should not rely on module-level global imports.

---

## 3. REFACTOR RECOMMENDATIONS

---

### 3.1 Introduce `engine/memory_manager.py`

**What:** Extract all memory operations from `run_character_tick()` into a dedicated module.

**Why:** Memory loading, saving, truncation, promotion, and decay are about to become complex. Currently they're scattered lines in `run_character_tick()`. As promotion/decay is added, this will bloat the simulation loop.

**Interface:**
```python
class MemoryManager:
    def __init__(self, npc_name: str, data_dir: Path):
        ...

    def load(self) -> tuple[list, list]:
        """Load short-term and long-term memories from disk."""

    def get_context_memories(self, token_budget: int) -> list:
        """Select memories for prompt injection within token budget."""

    def append_short_term(self, new_memories: list[dict]):
        """Add new short-term memories."""

    def run_decay(self, tick_id: int):
        """Decay freshness on all memories. Expire dead ones."""

    def run_promotion(self, tick_id: int):
        """Promote significant short-term memories to long-term."""

    def save(self):
        """Atomic write both memory files."""
```

---

### 3.2 Replace Print Statements with Structured Logging

**Where:** `engine/run_simulation.py` uses `print()` throughout.

**Why:** `print()` can't be filtered by severity, redirected, or disabled. With parallel NPCs or long simulations, unstructured stdout becomes noise.

**Fix:**
```python
import logging
logger = logging.getLogger("npc_simulation")

logger.info(f"Tick {tick_id}: {npc_name} THINK complete")
logger.debug(f"Raw LLM response: {raw_output[:200]}")
logger.error(f"Validation failed for {npc_name} at tick {tick_id}")
```

---

### 3.3 Centralize Retry Logic

**Where:** `engine/llm_client.py` has inline HTTP retry logic. `engine/run_simulation.py` and `engine/world_controller.py` have their own validation retry loops.

**Why:** There are two different retry layers (network retry vs. semantic retry) with different configurations. The pattern is correct in principle but duplicated inconsistently in every caller.

**Fix:** Create a shared `llm_call_with_validation` helper:

```python
def llm_call_with_validation(prompt, max_tokens, temperature, validator, max_retries):
    """Call LLM, parse JSON, validate. Retry on validation failure."""
    for attempt in range(max_retries + 1):
        raw = llm_call(prompt, max_tokens, temperature)
        parsed = json.loads(strip_fences(raw))
        try:
            return validator(parsed), raw  # Return both validated and raw for logging
        except ValidationError:
            if attempt == max_retries:
                raise
```

Keep HTTP retries inside `llm_call()`. Semantic retries use this shared helper. Consider using the `tenacity` library for the HTTP layer if retry logic becomes more complex.

---

### 3.4 Consolidate Tick Context into Dataclasses

**Where:** `run_character_tick()` passes `npc_name`, `sensory_packet`, `tick_id`, `timestamp` as separate arguments. `log_tick()` takes even more.

**Why:** As features are added (subconscious bias, emotional state, world context), argument lists grow uncontrollably.

**Fix:**
```python
from dataclasses import dataclass, field

@dataclass
class TickContext:
    tick_id: int
    timestamp: str
    world_state_name: str
    scene_id: str
    tick_duration_seconds: int

@dataclass
class NPCTickInput:
    npc_name: str
    sensory_packet: dict
    tick_context: TickContext
    identity: dict = field(default_factory=dict)
    memories: list = field(default_factory=list)
    subconscious_bias: dict = field(default_factory=dict)

@dataclass
class NPCTickOutput:
    npc_name: str
    tick_id: int
    think: dict
    act: dict
    new_memories: list = field(default_factory=list)
    raw_think_response: str = ""
    raw_act_response: str = ""
```

---

### 3.5 Create Repository Classes for JSON Persistence

**What:** Move all JSON file reads/writes out of orchestration functions into dedicated repository classes.

**Why:** File I/O mixed into simulation flow is the main reason retries, concurrency, and state evolution are risky.

**Suggested repositories:**
```python
class NPCRepository:
    def load_identity(self, npc_name: str) -> dict: ...
    def load_memories(self, npc_name: str) -> tuple[list, list]: ...
    def save_memories(self, npc_name: str, short_term: list, long_term: list): ...

class SceneRepository:
    def load_world_state(self, name: str) -> dict: ...
    def load_situation(self, name: str) -> dict: ...

class SimulationStateRepository:
    def save_checkpoint(self, run_id: str, tick_id: int, state: dict): ...
    def load_checkpoint(self, run_id: str) -> dict: ...

class LogRepository:
    def save_tick_log(self, run_id: str, tick_data: dict): ...
```

---

### 3.6 Group Logs Under Per-Run Directories

**Where:** `log_tick()` in `engine/run_simulation.py`.

**Why:** Current flat log filenames are manageable for tiny runs, but sequence rendering, replay, and analysis need grouping.

**Fix:**
```
logs/
  run_2026-04-04_23-10-11/
    manifest.json          # Run config: world state, NPCs, model, etc.
    checkpoint.json        # Latest checkpoint for resume
    ticks/
      tick_001_DanDan.json
      tick_001_Liora.json
    raw_responses/         # Raw LLM outputs for debugging
    readable/              # Optional rendered text
```

Inject `scene_id` into every tick log entry. The Story Renderer can detect scene transitions and trigger chapter breaks automatically when `scene_id` changes.

---

### 3.7 Use `pathlib.Path` Instead of `os.path` Strings

**Where:** All file path construction across the codebase.

**Why:** `os.path.join(os.path.dirname(__file__), '..', 'npcs', name, 'read_write', 'memories.json')` is unreadable. `pathlib` is clearer and less error-prone:

```python
from pathlib import Path
DATA_DIR = Path(__file__).resolve().parent.parent / "data"
MEMORIES_FILE = DATA_DIR / "npcs" / npc_name / "read_write" / "memories.json"
```

Low-risk, high-readability refactor. Do it incrementally.

---

### 3.8 Decompose `run_character_tick()` into Composable Steps

**What:** Replace one monolithic function with a clear pipeline:

1. Load NPC state (Repository)
2. Run memory decay (MemoryManager)
3. Retrieve relevant memories (MemoryManager)
4. Apply subconscious bias (future: SubconsciousService)
5. Build THINK context (PromptBuilder)
6. LLM THINK + validate (llm_call_with_validation)
7. Build ACT context (PromptBuilder)
8. LLM ACT + validate (llm_call_with_validation)
9. Record new short-term memories (MemoryManager)
10. Run memory promotion (MemoryManager)
11. Persist NPC state — once, atomically (Repository)

Each step is independently testable and swappable.

---

### 3.9 Add a Minimal Test Suite Before Larger Architecture Work

**What:** Create a `tests/` directory with tests for the most critical components.

**Why:** You are about to change core schemas and data flow. Without tests, regressions will be constant. Tests also force better module boundaries.

**Minimum test targets:**
- `validate_think` / `validate_act` — known-good and known-bad payloads
- `extract_observable` (or its replacement) — speech extraction, observability filtering
- Memory promotion/decay — threshold behavior, freshness curves
- Atomic file write — crash-safety behavior
- Prompt builders — output structure verification

**LLM-dependent testing strategy:** For integration tests, use deterministic replay: record raw LLM responses during development runs and replay them in tests. Mock `llm_call()` to return recorded responses. This makes tests fast, free, and deterministic while still validating the full pipeline.

---

## 4. SCHEMA & DATA MODEL

---

### 4.1 Unified Memory Schema

**Current state:** Short-term and long-term memories use incompatible schemas with no promotion path, no shared significance metric, and inconsistent fields.

**Proposed unified `MemoryRecord`:**

```json
{
  "schema_version": 1,
  "memory_id": "mem_dandan_042",
  "npc_id": "npc_dandan",
  "created_tick": 42,
  "created_at": "2025-01-15T23:12:00Z",
  "scene_id": "bar_late_night",
  "location_ref": "entrance",

  "source": {
    "type": "perception",
    "entity_ids": ["businessman"],
    "event_ref": "tick42_obs_3"
  },

  "desc": "The bartender refused to serve me another drink.",
  "feelings": "frustrated, embarrassed",
  "emotional_valence": -0.6,
  "significance": 0.7,

  "storage": "short_term",
  "freshness": 1.0,
  "decay_rate": 0.05,
  "last_recalled_tick": 42,
  "long_term_effect": "Developing distrust of authority figures",

  "promoted_at_tick": null,
  "source_memory_id": null,
  "tags": ["bartender", "rejection", "authority"]
}
```

**Key design decisions:**
- **Single schema** for both memory types. `storage` field (`"short_term"` or `"long_term"`) distinguishes them. Both can live in one file or two files with the same schema.
- **`significance`** is computed by the engine (not the LLM) from the LLM's `feelings` and `long_term_effect` output, using a scoring heuristic. The LLM generates the qualitative content; the engine scores it quantitatively.
- **`freshness`** starts at 1.0, decays by `decay_rate` per tick. Default decay rates: short-term = 0.08 (~12 ticks to expire), long-term = 0.005 (~200 ticks).
- **`emotional_valence`** (-1 to +1) feeds the subconscious layer for perception bias.
- **`promoted_at_tick`** and **`source_memory_id`** create an audit trail for promotion.
- **`tags`** enable future retrieval optimization (relevant memories for current context).
- **`schema_version`** on every record enables safe migrations.

**Migration:** Write a one-time script converting existing `memories.json` and `long_term_memories.json` to the unified schema, filling defaults for missing fields. Keep the old files as backup.

---

### 4.2 Identity Schema — Needs Extension

**Current:**
```json
{
  "id": "npc_dandan",
  "personality_traits": ["impulsive", "paranoid", "erratic", "manipulative"],
  "backstory": "...",
  "memory_strength": 1.0,
  "emotional_resilience": 0.6
}
```

**Problems:** No `schema_version`, no stable `display_name`, no physical or perception constraints, no capability metadata for the subconscious layer.

**Proposed additions (keep identity immutable):**
```json
{
  "schema_version": 1,
  "id": "npc_dandan",
  "display_name": "DanDan",
  "personality_traits": ["impulsive", "paranoid", "erratic", "manipulative"],
  "backstory": "...",
  "memory_strength": 1.0,
  "emotional_resilience": 0.6,
  "perception_modifiers": {
    "anxiety_baseline": 0.6,
    "aggression_baseline": 0.4,
    "trust_baseline": 0.3
  },
  "physical_capabilities": {
    "can_see": true,
    "can_hear": true,
    "mobility": "full"
  }
}
```

Keep this immutable in `read_only/`. The `perception_modifiers` feed the subconscious layer. The `physical_capabilities` feed the perception filter.

---

### 4.3 Sensory Packet Schema

**Current:** Implicitly `{sight: str, hearing: str, feel: str, smell: str, taste: str}`. Only enforced in `validate_sensory()`.

**Problem:** No metadata, no source entities, no position of observer, no way to support deterministic perception filtering.

**Proposed schema:**
```json
{
  "schema_version": 1,
  "npc_id": "Liora",
  "tick_id": 12,
  "sim_time": "2026-04-04T23:18:00Z",
  "scene_id": "bar_late_night",

  "self_state": {
    "zone": "back_booth",
    "posture": "sitting",
    "status_effects": []
  },

  "observations": {
    "sight": [
      {
        "entity_id": "DanDan",
        "zone": "entrance",
        "description": "standing near the entrance, glancing around",
        "distance": "far",
        "visibility": 0.82
      }
    ],
    "hearing": [
      {
        "source_id": "bartender",
        "description": "glass clinking behind the bar",
        "loudness": 0.45,
        "direction": "front"
      }
    ],
    "feel": [],
    "smell": [],
    "taste": []
  },

  "summary_text": "You are seated at the back booth. You can see DanDan near the entrance..."
}
```

**Why include both `observations` and `summary_text`?** The engine needs structured data for deterministic filtering and resolution. The NPC LLM needs natural language for reasoning. Include both: the perception engine generates the structured `observations`, then the world narrator LLM (or a template) produces the `summary_text` from them. The NPC's THINK prompt uses the `summary_text`; the engine uses `observations` for logic.

Adding `self_state` with zone/posture gives NPCs spatial self-awareness — bridging narrative description and structured world physics. This acts as a sixth perceptual channel without overloading the five senses.

---

### 4.4 Body Action Schema

**Current:** 13 body parts mapping to free-text strings. Mouth includes speech via `"say: '...'"` convention.

**Assessment:** The 13-limb model is a strong design choice. It forces physically specific output and the validation that fills missing limbs with `"idle"` is correct. However, three improvements are needed.

**Resolved position on body action evolution:**

The best approach combines structured body parts with a separate action-intent layer:

```json
{
  "schema_version": 1,
  "npc_id": "DanDan",
  "tick_id": 12,

  "action_intents": [
    {"type": "move", "destination": "bar_counter", "urgency": 0.6},
    {"type": "speak", "audience": ["bartender"], "speech_text": "Another drink."}
  ],

  "body": {
    "head": {"action": "turn", "target": "bartender"},
    "eyes": {"action": "look", "target": "bartender"},
    "mouth": {"action": "speak", "speech_text": "Another drink.", "volume": "normal"},
    "neck": {"action": "idle"},
    "torso": {"action": "lean", "direction": "forward"},
    "left_arm": {"action": "reach", "target": "bar_counter"},
    "right_arm": {"action": "idle"},
    "left_hand": {"action": "open"},
    "right_hand": {"action": "idle"},
    "left_leg": {"action": "step", "direction": "forward"},
    "right_leg": {"action": "step", "direction": "forward"},
    "left_foot": {"action": "idle"},
    "right_foot": {"action": "idle"}
  }
}
```

**Key decisions:**

1. **Structured body parts** (each part is an object with `action`, optional `target`/`direction`) instead of free-text strings. This eliminates brittle regex parsing in `extract_observable()`.

2. **Separate `action_intents`** for resolver-friendly semantics. The world state resolver uses `action_intents` for determining outcomes; `body` provides expressive detail. This cleanly separates "what do I want to do" from "what does my body look like doing it."

3. **Speech extracted from mouth as a first-class field.** `speech_text` appears both in `action_intents` and in `mouth`, eliminating the `"say: '...'"` parsing pattern.

4. **Sparse updates as a future optimization, not the default.** Start with all 13 limbs in every output (the validator still fills missing with `{"action": "idle"}`). Once the system is stable, introduce an optional sparse mode where the LLM only outputs changed limbs and the engine merges against the previous body state. This is a token optimization, not a schema change — the canonical internal representation is always all 13 limbs.

---

### 4.5 World State Schema — Split Static from Mutable

**Current:** `world_states/bar_late_night.json` mixes immutable scene definition with mutable entity state in prose format.

**Proposed split:**

#### `SceneDefinition` (immutable):
```json
{
  "schema_version": 1,
  "scene_id": "bar_late_night",
  "tick_duration_seconds": 90,

  "zones": {
    "entrance": {"adjacent": ["main_floor"], "description": "..."},
    "main_floor": {"adjacent": ["entrance", "bar_counter", "booths", "restroom_hall"], "description": "..."},
    "bar_counter": {"adjacent": ["main_floor", "behind_bar"], "description": "..."},
    "booths": {"adjacent": ["main_floor"], "description": "..."},
    "behind_bar": {"adjacent": ["bar_counter"], "access": "staff_only", "description": "..."},
    "restroom_hall": {"adjacent": ["main_floor"], "description": "..."}
  },

  "visibility_graph": {
    "entrance": ["main_floor"],
    "main_floor": ["entrance", "bar_counter", "booths"],
    "booths": ["main_floor"],
    "bar_counter": ["main_floor", "behind_bar"],
    "behind_bar": ["bar_counter"]
  },

  "sound_propagation": {
    "max_zones": 2,
    "attenuation_per_zone": 0.4
  },

  "ambient": {
    "sound_level": "moderate",
    "lighting": "dim",
    "temperature": "warm",
    "smell": "stale beer and cigarette smoke"
  },

  "world_npcs": {
    "bartender": {"home_zone": "behind_bar", "description": "..."},
    "businessman": {"home_zone": "bar_counter", "description": "wife left him this morning..."}
  },

  "objects": {
    "jukebox": {"zone": "main_floor", "description": "..."},
    "neon_sign": {"zone": "entrance", "description": "..."}
  },

  "rules": ["Characters only react to what they can observe", "..."],

  "flavor": {
    "setting": "...",
    "atmosphere": "..."
  }
}
```

#### `WorldState` (mutable, persisted per tick):
```json
{
  "schema_version": 1,
  "scene_id": "bar_late_night",
  "tick_id": 12,
  "sim_time": "2026-04-04T23:18:00Z",

  "entity_states": {
    "DanDan": {"zone": "entrance", "facing": "main_floor", "posture": "standing", "inventory": []},
    "Liora": {"zone": "booths", "facing": "main_floor", "posture": "seated", "inventory": []},
    "bartender": {"zone": "behind_bar", "facing": "bar_counter", "posture": "standing", "state": "wiping glasses"},
    "businessman": {"zone": "bar_counter", "facing": "behind_bar", "posture": "seated_slumped", "state": "nursing a drink"}
  },

  "object_states": {
    "jukebox": {"state": "playing_softly"},
    "neon_sign": {"state": "flickering"}
  },

  "world_flags": {},
  "pending_events": []
}
```

**Why zone-based, not x/y?** Zones map naturally to how humans and LLMs describe spaces. They enable deterministic perception queries ("Can DanDan see Liora?" → Check zone adjacency + visibility graph) without requiring coordinate geometry that the LLM can't reason about. The zone model is extensible — you can add sub-zones or even coordinate overlays later without breaking the zone contract.

---

### 4.6 Add `schema_version` Everywhere

This applies to: identity, memories, sensory packets, actions, scene definitions, world state, and logs. Without versioning, migration gets painful quickly. Every JSON schema should include a `schema_version` integer field. Validation should check version and apply migration if needed.

---

## 5. ARCHITECTURE RECOMMENDATIONS FOR PLANNED FEATURES

---

### 5.1 Perception Filtering

**What it needs:** Each NPC receives only the sensory information they could physically perceive given their zone, facing direction, and physical state.

**Where it fits:** New module: `engine/perception.py`. Sits between world state mutation and NPC THINK step.

**Architecture:**

```
World State (structured, post-action-resolution)
    │
    ├──── For each NPC:
    ▼
┌──────────────────────────┐
│  Perception Filter        │  ← engine/perception.py (DETERMINISTIC CODE, not LLM)
│  Zone adjacency + facing  │     
│  + visibility graph →     │     Determines WHAT is perceivable
│  visible entities         │
│  Sound propagation →      │
│  audible entities         │
│  Contact → feelable       │
└──────────────────────────┘
    │
    ▼
Filtered World Slice (structured)
    │
    ▼
┌──────────────────────────┐
│  World Narrator LLM       │  ← Converts structured slice → natural language
│  (simplified world ctrl)  │     Determines HOW to describe it
└──────────────────────────┘
    │
    ▼
Sensory Packet (with both observations + summary_text) → NPC THINK step
```

**Key interface:**
```python
# engine/perception.py

def get_visible_entities(scene: SceneDefinition, world_state: WorldState, npc_id: str) -> list[dict]:
    """Entities the NPC can see based on zone, facing, visibility graph."""

def get_audible_entities(scene: SceneDefinition, world_state: WorldState, npc_id: str) -> list[dict]:
    """Entities/sounds the NPC can hear. Sound propagates through adjacent zones with attenuation."""

def build_filtered_world_slice(scene: SceneDefinition, world_state: WorldState, npc_id: str) -> dict:
    """Combine all perceptual channels into a structured slice for the narrator."""
```

**Critical design principle:** The LLM must **not** decide whether Liora can see DanDan through a wall. Perception filtering is deterministic from world state. The LLM only adds descriptive flavor to what the engine has already determined is perceivable.

**Prerequisites:** Structured world state (§4.5) must be implemented first. Without zones and entity positions, perception filtering is impossible to do deterministically.

---

### 5.2 Formalized World State

**What it needs:** Replace the current static, prose-only world state with a mutable structured state that updates every tick.

**Where it fits:** New module: `engine/world_state.py`.

**Architecture:**
```python
class WorldState:
    def __init__(self, scene: SceneDefinition, initial_state: dict):
        self._scene = scene
        self._state = deepcopy(initial_state)
        self._history = []  # Append-only mutation log

    @property
    def zones(self) -> dict: ...
    @property
    def entities(self) -> dict: ...

    def move_entity(self, entity_id: str, from_zone: str, to_zone: str):
        """Move entity between adjacent zones. Raises if not adjacent."""
        self._validate_adjacency(from_zone, to_zone)
        self._state["entity_states"][entity_id]["zone"] = to_zone
        self._history.append({"type": "move", "entity": entity_id, "from": from_zone, "to": to_zone})

    def update_entity_state(self, entity_id: str, key: str, value: Any): ...

    def apply_actions(self, all_npc_actions: dict[str, dict]):
        """Resolve all NPC actions into state mutations.
        Deterministic resolution for: movement, object interaction, posture changes.
        Calls LLM only for ambiguous social/creative outcomes."""

    def snapshot(self) -> dict:
        """Return immutable snapshot for logging/checkpointing."""
```

**What changes:**
- The world controller's role splits. Currently it does both physics resolution and narration. After this change: physics → deterministic code in `WorldState.apply_actions()`; narration → LLM call receiving a pre-filtered structured world slice.
- `current_situations` is replaced by the `WorldState` object as the simulation's primary state.
- Checkpointing becomes trivial: just serialize `WorldState.snapshot()`.
- Scene transitions become `WorldState` swaps.

---

### 5.3 Subconscious Layer

**What it needs:** A system that modifies what the NPC "perceives" or "feels" before the THINK step, based on personality, emotional state, and memory patterns — without the NPC's conscious reasoning being aware of the modification.

**Where it fits:** New module: `engine/subconscious.py`. Runs inside the NPC pipeline between perception/memory retrieval and THINK prompt construction.

**Resolved position on implementation approach:** The subconscious layer should be **primarily deterministic rule-based code**, not an LLM call. Using an LLM here would double the cost per NPC per tick and add another failure point. For rare high-significance events (trauma triggers, phobia activation), an optional lightweight LLM call to generate nuanced perception distortion text may be justified — but this should be configurable and off by default.

**Interface:**
```python
@dataclass
class SubconsciousOutput:
    modified_sensory: dict        # Sensory packet with perception distortion applied
    biased_memories: list[dict]   # Re-ranked/filtered memories
    impulses: list[str]           # e.g., ["You feel a rising unease", "Something feels wrong"]
    emotional_state: dict         # {"valence": -0.3, "arousal": 0.7, "dominant_emotion": "anxiety"}

def process_subconscious(
    identity: dict,
    sensory_packet: dict,
    selected_memories: list[dict],
    emotional_history: list[float]
) -> SubconsciousOutput:
    """
    1. Compute emotional state from recent memory emotional_valence values
    2. Apply perception bias (anxious NPC notices threats more, misses neutral details)
    3. Re-rank memories (anxious → threat-memories surface first)
    4. Generate impulse text based on personality traits + emotional state
    """
```

**Key design decisions:**
- The NPC's THINK prompt never mentions the subconscious layer. It just receives slightly modified inputs. The NPC "doesn't know" its perception is biased.
- **Log the distortion/bias applied.** Without this, debugging NPC behavior becomes impossible. Store the delta between raw and modified sensory input in the tick log.
- The subconscious layer should **not** mutate world state. It influences salience, memory retrieval priority, interpretation framing, emotional distortion, and action impulse weighting — all internal to the NPC.

**Prerequisites:** Unified memory schema with `emotional_valence` (§4.1). Identity schema with `perception_modifiers` (§4.2).

---

### 5.4 Memory Promotion & Decay

**What it needs:** Short-term memories exceeding a significance threshold get promoted to long-term. All memories decay in freshness. Dead memories are archived or deleted.

**Where it fits:** `engine/memory_manager.py` (§3.1). Runs as a per-tick step in the NPC pipeline.

**Per-tick flow:**
1. Decay old memories (`freshness -= decay_rate`)
2. Retrieve relevant memories for THINK prompt
3. THINK → new memories
4. Score significance of new memories (engine heuristic, not LLM)
5. Append new short-term memories
6. Promote eligible memories (`significance >= threshold` → `storage="long_term"`, reduce `decay_rate`)
7. Expire dead memories (`freshness < 0.05` → archive or delete)
8. Persist atomically

**Significance scoring heuristic:**
```python
def score_significance(memory: dict, identity: dict) -> float:
    base_score = 0.3  # Mundane observation baseline

    # Emotional intensity
    intense_words = {"terrified", "ecstatic", "furious", "devastated", "shocked"}
    if any(w in memory.get("feelings", "").lower() for w in intense_words):
        base_score += 0.3

    # Non-empty long_term_effect
    if memory.get("long_term_effect") and memory["long_term_effect"].lower() != "none":
        base_score += 0.2

    # Personality-specific boosts
    if "paranoid" in identity.get("personality_traits", []):
        threat_words = {"danger", "threat", "suspicious", "watching"}
        if any(w in memory.get("desc", "").lower() for w in threat_words):
            base_score += 0.15

    return min(base_score, 1.0)
```

Start with heuristics. Upgrade to an LLM-based scorer later if needed (as a separate micro-call, not part of THINK).

**Prerequisites:** Unified memory schema (§4.1).

---

### 5.5 Parallel NPC Execution

**What it needs:** Run all NPC ticks within a simulation tick concurrently.

**Where it fits:** The tick orchestration layer in `engine/simulation_runner.py`.

**Execution model — barriered parallelism:**
1. Freeze world snapshot for tick N
2. Generate per-NPC sensory packets (can also be parallelized)
3. Run all NPC THINK/ACT steps concurrently against the frozen snapshot
4. Collect all actions (barrier: all must complete)
5. Resolve world once (single-threaded)
6. Generate packets for tick N+1

**Implementation:**
```python
import asyncio

async def run_character_tick_async(npc_input: NPCTickInput) -> NPCTickOutput:
    """Async version using async llm_call."""
    ...

async def run_tick(npcs: list[NPCTickInput]) -> list[NPCTickOutput]:
    results = await asyncio.gather(
        *[run_character_tick_async(npc) for npc in npcs],
        return_exceptions=True
    )
    outputs = []
    for npc, result in zip(npcs, results):
        if isinstance(result, Exception):
            logger.error(f"{npc.npc_name} failed: {result}")
            outputs.append(generate_idle_output(npc))
        else:
            outputs.append(result)
    return outputs
```

**Prerequisites:**
1. Make `llm_call()` async using `aiohttp` or `httpx`. Keep a sync wrapper for backward compatibility.
2. Each NPC must access only its own files — already the case.
3. Memory writes must complete before the world controller runs — satisfied by `asyncio.gather()`.
4. **API rate limiting:** Firing N NPCs × 2 calls (THINK + ACT) concurrently may hit provider rate limits. Add a semaphore:
```python
API_SEMAPHORE = asyncio.Semaphore(4)  # Max 4 concurrent LLM calls

async def llm_call_async(prompt, ...):
    async with API_SEMAPHORE:
        ...
```

**What changes:** `NPC_TICK_DELAY` is removed (no longer needed). The world controller call remains sequential (depends on all NPC outputs).

---

### 5.6 Conflict Resolution for Simultaneous Actions

When parallel execution is enabled, conflicting actions become possible: two NPCs reaching for the same object, contradictory movement into blocked zones, or NPCs trying to interact with the same world NPC simultaneously.

**Recommendation:** Handle this in `WorldState.apply_actions()`:
- **Deterministic priority rules** for simple physical conflicts (first-declared NPC wins, or random tiebreak per tick)
- **LLM adjudicator** for complex social/creative conflicts (optional, only invoked when deterministic rules are insufficient)
- Log all conflict resolutions for debugging

This is not needed immediately but should be designed into the `apply_actions()` interface from the start.

---

### 5.7 Feature Dependency Graph & Implementation Order

```
                    ┌──────────────────┐
                    │  Package Structure│ ← Must be first
                    │  + proper imports │
                    └────────┬─────────┘
                             │
              ┌──────────────┼──────────────┐
              ▼              ▼              ▼
     ┌────────────┐  ┌─────────────┐  ┌──────────────┐
     │ Unified     │  │ Atomic      │  │ Config from   │
     │ Memory      │  │ File Writes │  │ Environment   │
     │ Schema      │  │ + Repos     │  │ + Settings    │
     └──────┬─────┘  └─────────────┘  └──────────────┘
            │
     ┌──────┴──────┐
     ▼             ▼
┌──────────┐ ┌───────────┐
│ Memory   │ │ Structured│
│ Manager  │ │ World     │
│          │ │ State     │
└────┬─────┘ └─────┬─────┘
     │             │
     ▼             ▼
┌──────────┐ ┌───────────┐
│ Memory   │ │ Perception│
│ Promotion│ │ Filtering │
│ & Decay  │ │           │
└──────────┘ └───────────┘
     │             │
     ▼             ▼
┌───────────────────────┐
│   Subconscious Layer  │  ← Depends on both
└───────────────────────┘

┌────────────────────────┐
│ Parallel NPC Execution │  ← Independent track
└────────────────────────┘
```

**Phase 1 (immediate):** Critical fixes (§1.1–1.8). Package structure. Config from environment. Minimal test suite.

**Phase 2 (next sprint):** Unified memory schema. Memory Manager module. Prompt extraction. Schema module. Simulation manifest. Repository classes. Per-run log directories.

**Phase 3:** Structured world state (static/mutable split). WorldState class. Checkpoint/resume. Dataclass consolidation.

**Phase 4:** Perception filtering. Memory promotion & decay.

**Phase 5:** Subconscious layer. Parallel execution (can overlap with Phase 4). Story renderer upgrade with scene-aware chapter breaks.

---

## 6. WHAT NOT TO CHANGE

---

### 6.1 The Core Simulation Loop

**Sense → Think → Act → Resolve → Repeat.** This is the correct architecture for a multi-agent simulation. It cleanly separates perception from cognition from action from physics. Do not add steps between Think and Act or merge them into a single LLM call. The separation is what enables the subconscious layer (modifies Think input) and perception filtering (modifies Sense input) to be added cleanly.

### 6.2 World Controller Information Barrier

The design decision that the World Controller has **no access to NPC internal state** — only observable actions — is architecturally critical. It enforces the information barriers fundamental to the simulation's validity. Preserve this even as the World Controller role is refactored into physics resolver + narrator.

### 6.3 The `read_only` / `read_write` Split

`identity.json` is immutable; `memories.json` is mutable. This prevents identity drift from LLM outputs, ensures personality reproducibility across runs, and provides a clear contract: the engine never writes to `read_only/`. Leave this directory structure exactly as-is.

### 6.4 The 13-Limb Body Action API

The body model is expressive, grounded, and finite. It forces the LLM to produce physically specific output rather than vague narrative. The validation that fills missing limbs with idle is correct — it produces a complete physical state every tick. Keep the 13-part model. Add `action_intents` and structured body-part objects alongside it, not as replacements.

### 6.5 The FIX_TOLERANCE Validation Approach

Auto-fixing minor LLM output issues up to a tolerance threshold, then failing hard above it, is pragmatic and correct for LLM-driven systems. It absorbs inherent LLM variability without silently accepting garbage. Migrate the implementation to use Pydantic models underneath for cleaner schema enforcement, but keep the tolerance mechanism. The threshold value (currently 3) can be tuned per call type.

### 6.6 `extract_observable()` Principle

Filtering NPC actions to only physically observable outputs is the right information-barrier enforcement. Even when refactored (separating speech from mouth per §4.4), the *principle* that NPC internal state never leaks to the world must be preserved.

### 6.7 Tick-Based Discrete Time Model

Configurable `tick_duration_seconds` per world state is the right choice. LLMs reason well about discrete events, poorly about continuous time. Different temporal granularities for different scenarios (90-second bar interactions vs. day-long travel) is a feature, not a limitation.

### 6.8 `situations/` as Seed Fixtures

Hand-authored starting sensory packets are valuable for scenario setup, testing, and regression cases. Later they may become test fixtures rather than core runtime state, but their value is clear. Keep them.

---

## 7. OPEN CONSIDERATIONS

These are areas not fully addressed above that should be tracked for future attention.

### 7.1 LLM Cost Management

As simulations scale (more NPCs, richer world state, longer memory contexts), token costs per tick will grow significantly. Establish a **cost-per-tick metric** early: log input/output token counts per LLM call. Set token budget caps per prompt type (THINK, ACT, WORLD narration). The memory manager's `get_context_memories(token_budget)` interface is designed for this — use it to keep composite prompts within context window limits.

### 7.2 World NPCs vs. Player NPCs

The system currently treats world NPCs (bartender, businessman) as static entries in the world state, while player NPCs get full LLM-driven cognition. As the simulation matures, decide whether world NPCs should: (a) remain scripted/static with state machines, (b) use a lighter/cheaper LLM model, or (c) run the same full pipeline as player NPCs. The `WorldState` schema already separates them (`player_npcs` vs. `world_npcs`), which is a good foundation for differentiated treatment.

### 7.3 `tick_duration_seconds` in NPC Reasoning

Currently, `tick_duration_seconds` exists in the world state but it's unclear whether NPCs are made aware of how much time passes per tick. Include it in the THINK prompt context so the LLM can reason about temporal scope ("In the next 90 seconds..."). This prevents the LLM from generating actions that span hours within a single tick.

### 7.4 Observability for Long-Running Simulations

For simulations exceeding ~50 ticks or involving many NPCs, add basic operational monitoring: validation failure rate per NPC, average LLM latency per call type, total token consumption per tick, and memory count trends. Start with structured logging (§3.2) and build dashboards later.

### 7.5 Backward Compatibility / Migration Tooling

As schemas evolve per §4, existing NPC data, world states, and situation files will need migration. Build migration scripts alongside each schema change. The `schema_version` field (§4.6) enables version detection and automated migration. Keep old data files backed up during migration. Consider a `migrations/` directory with versioned scripts.

### 7.6 Testing LLM-Dependent Components

Mock `llm_call()` in unit tests using recorded responses from actual development runs. Store representative raw LLM outputs as test fixtures. For regression testing against prompt changes, maintain a small set of "golden" input/output pairs that verify the prompt builder + validator pipeline produces expected results. Integration tests should be runnable without API access using these recorded fixtures.

---

*End of consolidated review. Implementation priority: Phase 1 critical fixes first — everything else builds on a stable, properly packaged foundation.*