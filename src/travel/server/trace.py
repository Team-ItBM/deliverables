import json
import subprocess
import threading
from datetime import timedelta, timezone
from pathlib import Path

from .logging import log

KST = timezone(timedelta(hours=9))
RAW_OUTPUT_LIMIT = 4000
PROFILE_KEYS = ("gender", "age_band", "mbti")


def detect_commit(root, env):
    if env.get("GIT_COMMIT"):
        return env["GIT_COMMIT"][:12]
    try:
        out = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=root, capture_output=True, text=True,
                             timeout=5, check=True)
        return out.stdout.strip() or "unknown"
    except (OSError, subprocess.SubprocessError):
        return "unknown"


def kst(moment):
    return moment.astimezone(KST).isoformat(timespec="seconds")


def scenario_input(model_input, pool_version):
    profiles = []
    for p in model_input.get("participant_profiles") or []:
        profiles.append({"profile_id": p.get("profile_id"), "display_name": p.get("display_name"),
                         "optional_fields": [k for k in PROFILE_KEYS if p.get(k) is not None]})
    return {"trip": model_input.get("trip"), "participant_profiles": profiles,
            "requested_count": model_input.get("requested_count"), "request": model_input.get("request"),
            "pool_version": pool_version}


def pact_input(model_input):
    payload = {k: v for k, v in model_input.items() if k != "responses"}
    payload["responses"] = [{k: v for k, v in r.items() if k != "memo"} for r in model_input.get("responses") or []]
    return payload


class TraceWriter:
    def __init__(self, path):
        self.path = Path(path)
        self._lock = threading.Lock()

    def write(self, record):
        line = json.dumps(record, ensure_ascii=False, default=str)
        try:
            with self._lock:
                self.path.parent.mkdir(parents=True, exist_ok=True)
                with self.path.open("a", encoding="utf-8") as f:
                    f.write(line + "\n")
        except OSError as exc:
            log("trace_write_error", error=type(exc).__name__)


class Trace:
    def __init__(self, job, stage, started, trace_input, settings, pool_version=None):
        self.started = started
        self.last_raw = None
        self.record = {
            "request_id": str(job.attempt_id),
            "ts": kst(started),
            "stage": stage,
            "room_code": job.room_code,
            "attempt_no": job.attempt_no,
            "input": trace_input,
            "steps": [],
            "output": None,
            "outcome": None,
            "commit": settings.commit,
            "model": settings.stage_models.get(stage, settings.model_id),
            "prompt_version": settings.prompt_versions.get(stage),
            "schema_version": settings.schema_versions.get(stage),
            "pool_version": pool_version,
            "latency_ms": None,
            "cost_usd": None,
            "error": None,
        }

    def step(self, item):
        self.record["steps"].append(item)

    def model_call(self, row, round_no):
        self.step({
            "step": "model_call", "round": round_no, "repair": row["repair"], "retry_no": row["retry_no"],
            "response_status": row["response_status"], "output_status": row["output_status"],
            "error_kind": row["error_kind"], "validator_errors": row["violation_codes"],
            "tool_calls": row["tool_call_count"], "unopened_selection": row["unopened_selection"],
            "latency_ms": row["latency_ms"], "input_tokens": row["input_tokens"], "output_tokens": row["output_tokens"],
            "cost_usd": row["cost_usd"],
        })

    def finish(self, now, outcome, output=None, error=None, raw_output=None):
        calls = [s for s in self.record["steps"] if s["step"] == "model_call"]
        costs = [s["cost_usd"] for s in calls if s["cost_usd"] is not None]
        self.record.update({
            "outcome": outcome,
            "output": output,
            "error": error,
            "latency_ms": int((now - self.started).total_seconds() * 1000),
            "cost_usd": round(sum(costs), 6) if costs else None,
        })
        if raw_output is not None:
            self.record["last_invalid_output"] = raw_output[:RAW_OUTPUT_LIMIT]
        return self.record
