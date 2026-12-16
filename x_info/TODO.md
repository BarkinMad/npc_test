# NPC Simulation Engine — TODO

> Phases are ordered by dependency. Do not skip ahead.
> Check boxes as you go: `- [x]`

---

## GUARDRAILS — Do Not Break
> These structural invariants must be preserved throughout the refactor.

- [ ] **Preserve the 13-Limb Body Model:** Keep it as the foundation; augment it with `action_intents`, do not replace it.
- [ ] **Maintain the `read_only` vs. `read_write` Split:** `identity.json` must remain strictly immutable.
- [ ] **Enforce the Information Barrier:** The World Controller must never access an NPC's internal state.
- [ ] **Keep FIX_TOLERANCE:** Retain the validation approach to absorb minor LLM inconsistencies.
- [ ] **Protect Observability Constraints:** Retain the strict principle of `extract_observable()` — internal thoughts never leak into the physical world.

---

## PHASE 1 — Critical Fixes
> Must complete before any feature work. Addressed in priority order based on system stability.

- [X] Fix retry loop: move `memories.extend()` **outside** the retry loop in `run_character_tick()` to prevent duplicates.
- [X] Implement `atomic_write_json()`: replace all `json.dump()` calls on `read_write/` files and logs.
- [X] Add `__init__.py` to `engine/`, `render/`, etc., to convert to a proper Python package and fix fragile `sys.path` hacks.
- [X] Move API key to `.env` + load via `python-dotenv` in `config.py` — add `.env.example`.
- [X] Add `MAX_SHORT_TERM_MEMORIES = 25` to `config.py`, slice before building THINK prompt to prevent silent context overflow.
- [X] NPC error isolation: a failed NPC tick produces an idle action instead of crashing the entire simulation.
- [X] Add per-tick checkpoint write to disk + `--resume` CLI flag for crash recovery.
- [X] Add raw LLM response + fix count + fix details to tick log JSON for debugging visibility.

---

## PHASE 2 — Architecture Cleanup
> Clean structure and clear module boundaries before adding features.

- [x] Move all schema constants (`BODY_PARTS`, `MEMORY_FIELDS`, `SENSORY_FIELDS`, etc.) out of `validation.py` into `engine/schemas.py`.
- [x] Extract all prompt strings into `engine/prompts/` (`npc_think.py`, `npc_act.py`, `world_controller.py`).
- [x] Create `llm_call_with_validation()` in `llm_client.py` to consolidate the duplicated retry+validate pattern.
- [x] Decouple engine from render: remove `format_tick` import from `run_simulation.py`, replace with an optional callback hook.
- [x] Simulation manifest files in `simulations/`: move `NPCS`, `WORLD_STATE_NAME`, `NUM_TICKS` out of engine code, load via `--manifest` flag.
- [x] Group logs under `logs/run_YYYY-MM-DD_HH-MM-SS/` with a `manifest.json` per run.
- [x] Replace all `print()` with Python `logging` module.
- [x] Replace flat `config.py` globals with a typed `Settings` dataclass — inject into services instead of importing globals.
- [x] Consolidate tick function args into dataclasses: `TickContext`, `NPCTickInput`, `NPCTickOutput`.
- [x] Repository classes for all JSON persistence: `NPCRepository`, `SceneRepository`, `LogRepository`, `SimulationStateRepository`.
- [x] Add minimal test suite in `tests/` — cover validators, `extract_observable()`, atomic file write, and prompt builders. **Maintain a set of "golden" input/output test fixtures for prompt regression testing.**
- [x] Replace `os.path` usage with `pathlib.Path` everywhere (incremental — flag any new `os.path` in review).

---

## PHASE 3 — Memory System
> Unified schema and memory lifecycle. Prerequisite for subconscious layer.

- [x] Design unified `MemoryRecord` schema — single schema for STM + LTM with fields: `storage`, `significance`, `freshness`, `decay_rate`, `emotional_valence`, `schema_version`.
- [x] Write one-time migration script: convert existing `memories.json` + `long_term_memories.json` to new schema.
- [x] Add `schema_version` field to all JSON files (identity, memories, world state, logs).
- [x] Create `engine/memory_manager.py` with: `load()`, `save()`, `get_context_memories()`, `run_decay()`, `run_promotion()`. **Ensure `run_promotion()` significance scoring uses a deterministic engine heuristic, NOT an LLM call.**
- [x] Integrate `MemoryManager` into NPC tick pipeline.
- [x] Decompose `run_character_tick()` into explicit 10-step composable pipeline: load → decay → retrieve → bias → build prompt → THINK → build prompt → ACT → append memories → promote → save atomically.
- [x] Split `world_controller.py` into distinct responsibilities: physics resolver (deterministic), world narrator LLM (language), validation (schema only).
- [x] Extend `identity.json` with `perception_modifiers`, `physical_capabilities`, and `schema_version`.

---

## PHASE 4 — Structured World State
> Replace prose-only world descriptions with structured, mutable state. Prerequisite for perception filtering.

- [x] Split `world_states/` schema into: `SceneDefinition` (static — zones, visibility graph, ambient) + `WorldState` (mutable — entity positions, object states per tick).
- [x] Migrate `bar_late_night.json` to new split schema.
- [x] Create `engine/world_state.py` — `WorldState` class with `apply_actions()`, `snapshot()`, `move_entity()`.
- [x] Update `world_controller.py` to consume `WorldState` object instead of raw prose dict.

---

## PHASE 5 — Perception & Subconscious
> Deterministic filtering of what each NPC can perceive. Personality-driven internal bias layer.

- [ ] Create `engine/perception.py` — `get_visible_entities()`, `get_audible_entities()`, `build_filtered_world_slice()`.
- [ ] Wire perception filter into tick pipeline: between world resolution and THINK prompt construction.
- [ ] Extend sensory packet schema to include structured `observations`, `summary_text`, **and `self_state` (zone and posture)**.
- [ ] Evolve body action schema: add `action_intents` layer (resolver-friendly) + structured body-part objects alongside current string model — speech becomes a first-class field.
- [ ] Create `engine/subconscious.py` — deterministic bias/impulse injection based on emotional state + personality traits.
- [ ] Wire subconscious layer into NPC pipeline: after memory retrieval, before THINK prompt is built.

---

## PHASE 6 — Performance
> Parallel execution and scale. Do last — everything else must be stable first.

- [ ] Make `llm_call()` async using `aiohttp` or `httpx` — keep a sync wrapper for backward compat.
- [ ] Parallel NPC execution via `asyncio.gather()` with a rate-limit semaphore (max concurrent calls).
- [ ] Conflict resolution in `WorldState.apply_actions()` for simultaneous NPC actions.
- [ ] **Deprecate and remove `NPC_TICK_DELAY`** (no longer needed with parallel execution).
- [ ] Story renderer upgrade: sequence rendering across multiple ticks with scene-aware chapter breaks.

---

## BACKLOG — Open Considerations
> Not blocking, but track these. See `refactor.md` § 7 for full context.

- [ ] Log input/output token counts per LLM call — establish cost-per-tick metric, set token budget caps per prompt type.
- [ ] Decide world NPC policy: static state machine vs. lightweight LLM vs. full pipeline.
- [ ] Include `tick_duration_seconds` in NPC THINK prompt — LLM needs temporal scope to avoid generating multi-hour actions in a 90-second tick.
- [ ] Operational monitoring for long runs: validation failure rate per NPC, avg LLM latency per call type, memory count trends.
- [ ] `migrations/` directory with versioned scripts — run alongside each schema change, keep backups of pre-migration files.