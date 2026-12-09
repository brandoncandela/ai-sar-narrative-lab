"""Save drafts written by Claude in a Claude Code session, with no API call and no API key.

The Claude API bills separately from a Claude plan. To publish results without that bill, the committed
drafts were written by Claude Opus 5.5 inside a Claude Code session. It got the same system prompt and the
same evidence packet that src/generate.py sends, and answered in the same JSON shape. This script checks each
reply against the output schema and saves it in drafts/ in the same record format, marked so the demo and the
results files say how it was made. Token counts and cost are left empty because no API call was made.

  python3 src/session_drafts.py show CASE-0033        # print the message the drafter is given
  python3 src/session_drafts.py import replies/        # replies/CASE-0033.json etc. -> drafts/
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import prompt  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
PACKETS = ROOT / "data" / "case_packets.json"
DRAFTS = ROOT / "drafts"
GENERATED_WITH = "claude-code-session"


def validate_narrative(narrative) -> list[str]:
    """Problems that make a reply break prompt.OUTPUT_SCHEMA. Empty when it fits."""
    if not isinstance(narrative, dict):
        return ["reply is not a JSON object"]
    problems = []
    expected = set(prompt.SECTIONS) | {"open_questions"}
    for key in sorted(set(narrative) - expected):
        problems.append(f"unexpected field {key!r}")
    for key in sorted(expected - set(narrative)):
        problems.append(f"missing field {key!r}")
    for section in prompt.SECTIONS:
        sentences = narrative.get(section)
        if section not in narrative:
            continue
        if not isinstance(sentences, list):
            problems.append(f"{section} is not a list")
            continue
        for i, s in enumerate(sentences):
            where = f"{section}[{i}]"
            if not isinstance(s, dict) or set(s) != {"text", "citations"}:
                problems.append(f"{where} must have exactly text and citations")
                continue
            if not isinstance(s["text"], str):
                problems.append(f"{where}.text is not a string")
            if not isinstance(s["citations"], list) or not all(isinstance(c, str) for c in s["citations"]):
                problems.append(f"{where}.citations is not a list of strings")
    questions = narrative.get("open_questions")
    if "open_questions" in narrative and (not isinstance(questions, list)
                                          or not all(isinstance(q, str) for q in questions)):
        problems.append("open_questions is not a list of strings")
    return problems


def make_record(case_id: str, narrative: dict, generated_at: str) -> dict:
    """Same fields as generate.record_from_response. No usage or cost: nothing was billed."""
    return {
        "case_id": case_id,
        "prompt_version": prompt.PROMPT_VERSION,
        "model_requested": prompt.MODEL,
        "model_served": prompt.MODEL,
        "fallback_used": False,
        "effort": None,
        "generated_with": GENERATED_WITH,
        "generated_at": generated_at,
        "stop_reason": None,
        "usage": None,
        "estimated_cost_usd": None,
        "narrative": narrative,
        "error": None,
    }


def import_replies(folder: Path, packets: dict, drafts: Path = DRAFTS, force: bool = False,
                   generated_at: str | None = None) -> tuple[list[str], dict]:
    """Validate every <case>.json reply in folder and save it as a draft. Returns (saved, problems by file)."""
    generated_at = generated_at or datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")
    saved, problems = [], {}
    for path in sorted(folder.glob("*.json")):
        case_id = path.stem
        if case_id not in packets:
            problems[path.name] = ["no evidence packet with this case ID"]
            continue
        try:
            narrative = json.loads(path.read_text())
        except json.JSONDecodeError as exc:
            problems[path.name] = [f"not valid JSON: {exc}"]
            continue
        issues = validate_narrative(narrative)
        if issues:
            problems[path.name] = issues
            continue
        target = drafts / f"{case_id}.json"
        if target.exists() and not force:
            problems[path.name] = ["a draft already exists; use --force to replace it"]
            continue
        drafts.mkdir(exist_ok=True)
        target.write_text(json.dumps(make_record(case_id, narrative, generated_at), indent=1, ensure_ascii=False) + "\n")
        saved.append(case_id)
    return saved, problems


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Save drafts written in a Claude Code session.")
    sub = parser.add_subparsers(dest="command", required=True)
    show = sub.add_parser("show", help="print the system prompt and the message for one case")
    show.add_argument("case_id")
    imp = sub.add_parser("import", help="validate replies and save them in drafts/")
    imp.add_argument("folder", type=Path)
    imp.add_argument("--force", action="store_true")
    args = parser.parse_args(argv)

    packets = {p["case_id"]: p for p in json.loads(PACKETS.read_text())["packets"]}
    if args.command == "show":
        if args.case_id not in packets:
            parser.error(f"no packet for {args.case_id}")
        print(prompt.user_message(packets[args.case_id]))
        return 0

    saved, problems = import_replies(args.folder, packets, force=args.force)
    for name, issues in problems.items():
        print(f"{name}: " + "; ".join(issues), file=sys.stderr)
    print(f"Saved {len(saved)} draft(s). {len(problems)} file(s) skipped.")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
