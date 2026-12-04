import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "tests" / "harness" / "fixtures" / "evals"
SYNTHETIC = "러너 기계 확인용 합성 응답. 판정 근거 아님"


def attempt(output, opened=None):
    return {"raw_output": json.dumps(output, ensure_ascii=False), "response_status": "completed",
            "opened_template_ids": list(opened or []), "usage": None, "latency_s": None}


PACT_SYNTHETIC = {
    "pb_B01": {"status": "ready", "clauses": [
        {"scenario_id": "separate_menu", "text": "식사는 일행이 함께 하며 메뉴는 끼니마다 번갈아 가며 정한다."},
        {"scenario_id": "private_room", "text": "객실은 각자 따로 쓰되 비용이 더 낮은 숙소를 우선한다."},
        {"scenario_id": "settlement_timing", "text": "공동 경비는 여행이 끝난 뒤 한 번에 정산한다."},
        {"scenario_id": "sunset_window", "text": "노을 감상과 주변 구경의 순서는 그때 상황에 맞춰 정한다."}],
        "discussion_items": [{"scenario_id": "ride_participation",
                              "text": "놀이기구를 다 함께 탈지, 잔잔한 기구만 탈지, 타지 않고 쉴지는 당사자 간 직접 논의하여 정한다."}]},
    "pb_C01": {"status": "needs_information", "clauses": [], "discussion_items": [],
               "message": "채택된 응답 중 빠진 문항이 있어 협약서를 만들지 않았다."},
    "pb_A01": {"status": "ready", "clauses": [
        {"scenario_id": "sunset_window", "text": "노을 감상을 우선하며 일행은 바로 해변으로 이동한다."},
        {"scenario_id": "dine_out_or_in", "text": "저녁 식사는 식당에 나가서 하는 것을 원칙으로 한다."},
        {"scenario_id": "phone_during_meal", "text": "식사 중 휴대전화는 꼭 필요할 때만 확인한다."}],
        "discussion_items": []},
}


def stored_outputs():
    out = {}
    d01 = json.loads((ROOT / "config/replay/scenario_set_d01.json").read_text(encoding="utf-8"))
    out["sc_D01"] = {"source": f"config/replay/scenario_set_d01.json ({d01.get('source', '')})",
                     "attempts": [attempt(d01["scenario_set"])]}
    for case_id, output in PACT_SYNTHETIC.items():
        out[case_id] = {"source": SYNTHETIC, "attempts": [attempt(output)]}
    return out


def verdict(passed, reason="러너 기계 확인용 합성 판정"):
    return {"reason": reason if passed is not None else "해당하지 않음(합성)", "pass": passed}


def scenario_judge(output):
    items = [{"template_id": s["template_id"], **{k: verdict(True) for k in ("s1", "s2", "s3", "s4", "s5")}}
             for s in output["scenarios"]]
    return {"scenarios": items, "request": {"s6": verdict(True), "s7": verdict(True)}, "overall_note": ""}


def write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


def main():
    outputs = stored_outputs()
    for case_id, data in sorted(outputs.items()):
        write(OUT / "outputs" / f"{case_id}.json", data)
    d01 = json.loads(outputs["sc_D01"]["attempts"][0]["raw_output"])
    write(OUT / "judge" / "sc_D01.json", {"source": SYNTHETIC, "raw_output": json.dumps(scenario_judge(d01), ensure_ascii=False)})
    print(f"outputs {len(outputs)}개, judge 1개 -> {OUT.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
