"""Phase 1: drive the real model with ZC-2608 prompts A01-A13 in order.

Outputs land in docs/acceptance/jinfengming/realrun/raw/<KEY>.md so a rerun can
resume. Usage (tokens, latency, cache fields) goes to phase1-usage.json.
"""
from __future__ import annotations

import argparse
import json
import time

from common import ORDER, RAW_DIR, full_upstream, load_credential, prompt_text, run_prompt, save_usage

MAX_TOKENS = {key: 8000 for key in ORDER}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", nargs="*", default=None)
    ap.add_argument("--force", action="store_true")
    args = ap.parse_args()

    RAW_DIR.mkdir(parents=True, exist_ok=True)
    usage_path = RAW_DIR.parent / "phase1-usage.json"
    usages = json.loads(usage_path.read_text(encoding="utf-8")) if usage_path.exists() else []
    outputs: dict[str, str] = {}
    for key in ORDER:
        p = RAW_DIR / f"{key}.md"
        if p.exists():
            outputs[key] = p.read_text(encoding="utf-8")

    keys = args.only or ORDER
    for key in keys:
        if key in outputs and not args.force:
            print(f"skip {key} (cached {len(outputs[key])} chars)", flush=True)
            continue
        full = key in {"privacy", "requirements", "evm", "diagrams", "database", "frontend", "backend"}
        print(f"running {key} (full_upstream={full}, max_tokens={MAX_TOKENS[key]}) ...", flush=True)
        t0 = time.time()
        try:
            r = run_prompt(key, outputs, full_upstream=full, max_tokens=MAX_TOKENS[key])
        except Exception as exc:  # noqa: BLE001 - report and continue debugging
            print(f"FAILED {key}: {type(exc).__name__}: {exc}", flush=True)
            raise
        content = r["content"]
        p = RAW_DIR / f"{key}.md"
        p.write_text(content, encoding="utf-8")
        outputs[key] = content
        rec = {
            "key": key,
            "model": r.get("model"),
            "provider": r.get("provider"),
            "source": r.get("source"),
            "elapsed_ms": r.get("elapsed_ms"),
            "wall_ms": int((time.time() - t0) * 1000),
            "usage": r.get("usage"),
            "rounds": r.get("rounds"),
            "chars": len(content),
            "lines": content.count("\n") + 1,
            "tail": content[-160:],
        }
        usages = [u for u in usages if u.get("key") != key] + [rec]
        save_usage(usages, usage_path)
        u = r.get("usage") or {}
        print(
            f"  done {key}: {len(content)} chars / {rec['lines']} lines, "
            f"in={u.get('prompt_tokens')} out={u.get('completion_tokens')} "
            f"cached={u.get('cached_tokens')} {r.get('elapsed_ms')}ms",
            flush=True,
        )
        print(f"  tail: {content[-90:]!r}", flush=True)


if __name__ == "__main__":
    main()
