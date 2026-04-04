"""
Post-process renderer: converts structured tick logs to human-readable text.

This is an optional layer on top of the simulation engine.
It reads from logs/ and writes to logs/readable/.
It must not invent new events or alter causality — output reflects only what is in the logs.
"""

import json
from pathlib import Path

_ROOT           = Path(__file__).parent.parent
LOGS_FOLDER     = _ROOT / "logs"
READABLE_FOLDER = _ROOT / "logs" / "readable"


def format_tick(log):
    tick_short = log["tick_id"][:8]
    timestamp  = log["timestamp"]
    npc        = log["npc"]
    situation  = log["situation"].replace("_", " ").title()

    senses    = log["sensory_input"]
    memories  = log.get("memories_updated", [])
    opinions  = log.get("opinions_formed", [])
    monologue = log.get("internal_monologue", "")

    lines = []

    lines.append("=" * 60)
    lines.append(f"  TICK: {tick_short}   |   NPC: {npc}   |   {timestamp}")
    lines.append(f"  SCENE: {situation}")
    lines.append("=" * 60)

    lines.append("\n[ SENSORY INPUT ]")
    for sense, value in senses.items():
        if sense == "situation_name":
            continue
        lines.append(f"  {sense.upper():<10} {value}")

    if memories:
        lines.append("\n[ NEW MEMORIES FORMED ]")
        for m in memories:
            lines.append(f"  ID       : {m.get('id', 'N/A')}")
            lines.append(f"  Memory   : {m.get('desc', '')}")
            lines.append(f"  Date     : {m.get('date', '')}")
            feelings = m.get("feelings", "")
            if feelings:
                lines.append(f"  Feelings : {feelings}")
            effect = m.get("long_term_effect", "")
            if effect:
                lines.append(f"  Effect   : {effect}")
            lines.append("")
    else:
        lines.append("\n[ NEW MEMORIES FORMED ]\n  None this tick.\n")

    if opinions:
        lines.append("[ OPINIONS FORMED ]")
        for i, op in enumerate(opinions, 1):
            if isinstance(op, dict):
                target       = op.get("target", "unknown")
                opinion_text = op.get("opinion", op.get("value", str(op)))
                lines.append(f"  {i}. On {target.upper()}: {opinion_text}")
            else:
                lines.append(f"  {i}. {op}")
        lines.append("")
    else:
        lines.append("[ OPINIONS FORMED ]\n  None this tick.\n")

    lines.append("[ INTERNAL MONOLOGUE ]")
    lines.append(f'  "{monologue}"' if monologue else "  (none)")

    body = log.get("body_actions", {})
    lines.append("\n[ BODY ACTIONS ]")
    if body:
        for part, action in body.items():
            if action and action.lower() != "idle":
                lines.append(f"  {part.upper():<10} {action}")
        idle_parts = [p for p, a in body.items() if not a or a.lower() == "idle"]
        if idle_parts:
            lines.append(f"  idle       : {', '.join(idle_parts)}")
    else:
        lines.append("  (no ACT data)")

    lines.append("\n" + "=" * 60 + "\n")

    return "\n".join(lines)


def main():
    READABLE_FOLDER.mkdir(parents=True, exist_ok=True)

    log_files = sorted(LOGS_FOLDER.glob("*.json"))
    if not log_files:
        print("No tick logs found in logs/")
        return

    processed = 0
    for log_file in log_files:
        try:
            with open(log_file, "r", encoding="utf-8") as f:
                log = json.load(f)
        except Exception as e:
            print(f"Skipping {log_file.name}: {e}")
            continue

        readable_text = format_tick(log)
        out_path      = READABLE_FOLDER / (log_file.stem + ".txt")
        with open(out_path, "w", encoding="utf-8") as f:
            f.write(readable_text)

        print(readable_text)
        processed += 1

    print(f"Done. {processed} tick(s) formatted and saved to logs/readable/")


if __name__ == "__main__":
    main()
