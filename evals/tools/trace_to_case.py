import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TRACE = ROOT / "logs" / "trace.jsonl"
CASES = ROOT / "evals" / "cases" / "from_trace.json"
EVALSET = ROOT / "evals" / "evalset.jsonl"


def find(request_id, path):
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        if line.strip():
            row = json.loads(line)
            if row.get("request_id") == request_id:
                return row
    raise SystemExit(f"{path}에 요청 id {request_id}가 없어요")


def pact_query(row):
    query = dict(row["input"])
    showdown = next((s for s in row["steps"] if s.get("step") == "showdown"), None)
    if showdown and showdown.get("judgments"):
        query["judgments"] = showdown["judgments"]
    else:
        query.pop("judgments", None)
    return query


def scenario_query(row):
    data = row["input"]
    profiles = [{"profile_id": p.get("profile_id") or f"t{i + 1}", "display_name": p["display_name"]}
                for i, p in enumerate(data["participant_profiles"])]
    query = {"trip": data["trip"], "participant_profiles": profiles, "requested_count": data["requested_count"]}
    if data.get("request"):
        query["request"] = data["request"]
    return query


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("request_id")
    ap.add_argument("--id", required=True)
    ap.add_argument("--category", required=True)
    ap.add_argument("--reason", required=True)
    ap.add_argument("--trace", default=str(TRACE))
    ap.add_argument("--write", action="store_true")
    args = ap.parse_args()

    row = find(args.request_id, args.trace)
    stage = row["stage"]
    prefix = "pb_" if stage == "pact" else "sc_"
    case_id = args.id if args.id.startswith(prefix) else prefix + args.id
    note = f"출처 {args.request_id}. {args.reason}"
    if stage == "pact":
        data = json.loads(CASES.read_text(encoding="utf-8")) if CASES.exists() else {
            "note": "logs/trace.jsonl에서 옮긴 추천 입력. evals/tools/trace_to_case.py가 쓴다.", "base_inputs": {}, "cases": {}}
        data["base_inputs"][case_id] = pact_query(row)
        data["cases"][case_id] = {"base": case_id}
        query = f"evals/cases/from_trace.json#{case_id}"
    else:
        query = scenario_query(row)
        note += " 선택 프로필 값은 추적 기록에 없어 빠졌다."
    case = {"id": case_id, "stage": stage, "category": args.category, "query": query,
            "expect": {"allowed_status": ["ready"]}, "graders": ["code"],
            "expect_source": "draft: 추적 기록에서 옮김. 기대 결과는 스펙과 AC를 대조해 사람이 정한다", "note": note}
    print(json.dumps(case, ensure_ascii=False, indent=1))
    if args.write:
        if stage == "pact":
            CASES.write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        with EVALSET.open("a", encoding="utf-8") as f:
            f.write(json.dumps(case, ensure_ascii=False) + "\n")
        print(f"{EVALSET.relative_to(ROOT)}에 {case_id}를 더했어요. expect를 사람이 고쳐 확정해 주세요.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
