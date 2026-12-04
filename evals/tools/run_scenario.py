import argparse
import json
import random
import sys
import time
import uuid

import httpx

NAMES = ["가람", "누리", "다온", "라온", "마루", "바다"]
NEUTRAL = ("_any", "_other", "_info")
CHOICES = ("c0", "c1", "duel", "talk")
MOVES = ("rock", "paper", "scissors")


class Client:
    def __init__(self, base_url):
        self.http = httpx.Client(base_url=base_url.rstrip("/"), timeout=30)

    def call(self, method, path, body=None, headers=None, ok=(200, 201, 202)):
        resp = self.http.request(method, path, json=body, headers=headers or {})
        if resp.status_code not in ok:
            raise SystemExit(f"{method} {path} -> {resp.status_code} {resp.text[:300]}")
        return resp.json() if resp.content else None


def wait(fn, done, label, timeout, interval=2.0):
    started = time.monotonic()
    while True:
        value = fn()
        if done(value):
            return value
        if time.monotonic() - started > timeout:
            raise SystemExit(f"{label}: {timeout}초 안에 끝나지 않았어요 ({value})")
        time.sleep(interval)


def answer(scenario, rng, neutral_rate):
    sides = [o["option_id"] for o in scenario["options"] if not o["option_id"].endswith(NEUTRAL)]
    neutral = [o["option_id"] for o in scenario["options"] if o["option_id"].endswith(NEUTRAL)]
    option_id = rng.choice(neutral) if rng.random() < neutral_rate else rng.choice(sides)
    return {"scenario_id": scenario["scenario_id"], "option_id": option_id}


def play_showdowns(client, code, sessions, rng):
    view = client.call("GET", f"/api/rooms/{code}/showdown")
    if not view.get("available"):
        return []
    log = []
    for item in view["items"]:
        if item["outcome"] != "showdown":
            continue
        sid = item["scenario_id"]
        for session_id in sessions:
            choice = rng.choice(CHOICES)
            client.call("POST", f"/api/rooms/{code}/showdown/{sid}/pick", {"choice": choice, "session_id": session_id})
        for _ in range(20):
            row = next(r for r in client.call("GET", f"/api/rooms/{code}/showdown")["items"] if r["scenario_id"] == sid)
            if row["showdown"]["phase"] != "duel":
                break
            for session_id in sessions:
                mine = client.call("GET", f"/api/rooms/{code}/showdown", headers={"X-Session-Id": session_id})
                me = next(r for r in mine["items"] if r["scenario_id"] == sid)["showdown"]
                duel = me.get("duel") or {}
                if me["phase"] == "duel" and duel.get("is_player") and not duel.get("my_move"):
                    client.call("POST", f"/api/rooms/{code}/showdown/{sid}/move",
                                {"move": rng.choice(MOVES), "session_id": session_id})
        final = next(r for r in client.call("GET", f"/api/rooms/{code}/showdown")["items"] if r["scenario_id"] == sid)
        log.append({"scenario_id": sid, "result": (final["showdown"].get("result") or {}).get("how"), "rule": final.get("rule")})
    return log


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--base-url", default="http://localhost:8000")
    ap.add_argument("--destination", default="제주")
    ap.add_argument("--days", type=int, default=3)
    ap.add_argument("--relationship", default="친구")
    ap.add_argument("--people", type=int, default=3)
    ap.add_argument("--neutral", type=float, default=0.15)
    ap.add_argument("--memo", action="append", default=[])
    ap.add_argument("--seed", type=int)
    ap.add_argument("--timeout", type=int, default=300)
    args = ap.parse_args()

    seed = args.seed if args.seed is not None else random.randrange(100000)
    rng = random.Random(seed)
    client = Client(args.base_url)
    profiles = [{"profile_id": f"p{i + 1}", "display_name": NAMES[i % len(NAMES)]} for i in range(args.people)]
    trip = {"destination": args.destination, "duration_days": args.days, "party_size": args.people,
            "relationship": args.relationship}
    created = client.call("POST", "/api/rooms", {"trip": trip, "participant_profiles": profiles})
    code, host = created["room_code"], {"X-Host-Token": created["host_token"]}
    print(f"seed {seed}  방 {code}")
    room = wait(lambda: client.call("GET", f"/api/rooms/{code}"), lambda r: r["scenario_status"] != "preparing",
                "문항 생성", args.timeout)
    if room["scenario_status"] != "ready":
        print(f"문항 생성 결과: {room['scenario_status']} (logs/trace.jsonl의 scenarios 줄을 보세요)")
        return 1
    sessions = []
    for i, profile in enumerate(profiles):
        session = client.call("POST", f"/api/rooms/{code}/sessions", {"profile_id": profile["profile_id"]})
        answers = [answer(s, rng, args.neutral) for s in session["scenarios"]]
        if i < len(args.memo) and args.memo[i]:
            answers[0]["memo"] = args.memo[i]
        client.call("POST", f"/api/rooms/{code}/submissions", {"session_id": session["session_id"], "answers": answers},
                    headers={"Idempotency-Key": str(uuid.uuid4())})
        sessions.append(session["session_id"])
    print(f"문항 {len(session['scenarios'])}개, {len(profiles)}명 제출")
    room = client.call("GET", f"/api/rooms/{code}")
    if room["room_status"] == "closed":
        for row in play_showdowns(client, code, sessions, rng):
            print(f"승부처 {row['scenario_id']}: {row['result']} -> {row['rule']}")
    room = wait(lambda: client.call("GET", f"/api/rooms/{code}"), lambda r: r["room_status"] in ("ready", "failed"),
                "협약서 생성", args.timeout)
    if room["room_status"] != "ready":
        print(f"협약서 생성 실패: {room.get('failure_reason')} (logs/trace.jsonl의 pact 줄을 보세요)")
        return 1
    result = client.call("GET", f"/api/rooms/{code}/result", headers=host)
    for c in result.get("clauses") or []:
        print(f"제{c['article']}조 {c['text']}")
    for d in result.get("discussion_items") or []:
        print(f"협의 사항: {d['text']}")
    print(json.dumps({"room_code": code, "seed": seed}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
