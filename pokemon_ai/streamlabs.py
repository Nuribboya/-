"""Streamlabs 후원 자동 반영: Streamlabs Socket API 에 접속해서 후원(팁)이 오면 donations.csv 에 기록한다.
기록되면 AI 가 다음 행동 때(몇 초 안에) 방송 화면 계기판에 반영한다.

준비 (한 번만)
  1. Streamlabs 대시보드 -> Settings -> API Settings -> API Tokens -> "Your Socket API Token" 복사
  2. python -m pokemon_ai streamlabs --set-token <토큰>      (pokemon_ai_run/streamlabs_token.txt 에 저장)
실행
  python -m pokemon_ai streamlabs                          (끊기면 자동으로 다시 접속)

연결 방식: https://sockets.streamlabs.com?token=<socket token> 에 Socket.IO 로 접속, 'event' 메시지 중
type 이 'donation'(Streamlabs 팁) 또는 'superchat'(유튜브 슈퍼챗)인 것만 기록. message 는 항상 목록.
토큰은 비밀번호와 같으니 방송 화면에 보이지 않게 하세요.
"""

from __future__ import annotations

import json
import re
import time
from pathlib import Path

from .costs import add_donation
from .rom import home

URL = "https://sockets.streamlabs.com"
TRANSPORTS = ["websocket"]  # 테스트에서는 polling 으로 바꿔 씀


def token_path(root: Path) -> Path:
    return home(root) / "streamlabs_token.txt"


def load_token(root: Path) -> str:
    import os
    env = os.environ.get("STREAMLABS_SOCKET_TOKEN", "").strip()
    if env:
        return env
    try:
        return token_path(root).read_text(encoding="utf-8").strip()
    except OSError:
        return ""


def _money(value) -> float | None:
    """'5', 5, '$5.00', '5,000' -> float"""
    if value is None:
        return None
    if isinstance(value, (int, float)):
        return float(value)
    m = re.search(r"\d[\d,]*(?:\.\d+)?", str(value))
    return float(m.group(0).replace(",", "")) if m else None


def parse_event(data: dict) -> list[dict]:
    """Streamlabs 'event' 하나에서 후원 목록 추출: [{id, name, amount, currency, message, test}]"""
    if not isinstance(data, dict):
        return []
    etype = data.get("type")
    msgs = data.get("message")
    if etype not in ("donation", "superchat") or not isinstance(msgs, list):
        return []
    out = []
    for m in msgs:
        if not isinstance(m, dict):
            continue
        if etype == "donation":
            amount = _money(m.get("amount"))
            if amount is None:
                amount = _money(m.get("formatted_amount"))
            currency = (m.get("currency") or "USD").upper()
            text = m.get("message") or ""
        else:  # 유튜브 슈퍼챗: displayString("$5.00")을 우선, 없으면 amount(마이크로 단위일 수 있음)
            amount = _money(m.get("displayString"))
            if amount is None:
                raw = _money(m.get("amount"))
                amount = raw / 1_000_000 if raw and raw >= 10_000 else raw
            currency = (m.get("currency") or "USD").upper()
            text = m.get("comment") or ""
        if not amount or amount <= 0:
            continue
        out.append({
            "id": str(m.get("_id") or m.get("id") or m.get("event_id") or f"{m.get('name')}-{amount}-{time.time()}"),
            "name": str(m.get("name") or m.get("from") or "anonymous")[:40],
            "amount": round(amount, 2),
            "currency": currency,
            "message": str(text)[:200],
            "test": bool(m.get("isTest") or m.get("is_test")),
            "kind": etype,
        })
    return out


class DonationRecorder:
    """중복 없이 donations.csv 에 기록. USD 만 합계에 들어간다 (다른 통화는 기록만)."""

    def __init__(self, root: Path):
        self.root = Path(root)
        self.seen_path = home(root) / "streamlabs_seen.json"
        try:
            self.seen = set(json.loads(self.seen_path.read_text(encoding="utf-8")))
        except (OSError, json.JSONDecodeError):
            self.seen = set()

    def handle(self, data: dict) -> list[dict]:
        recorded = []
        for d in parse_event(data):
            if d["id"] in self.seen:
                continue
            if d["test"]:
                print(f"[Streamlabs] 테스트 후원 (기록 안 함): {d['name']} {d['amount']} {d['currency']}")
                continue
            self.seen.add(d["id"])
            add_donation(self.root, d["amount"], d["name"], d["currency"])
            label = "슈퍼챗" if d["kind"] == "superchat" else "후원"
            note = "" if d["currency"] == "USD" else " (USD 가 아니라 계기판 합계에는 안 들어감)"
            print(f"[Streamlabs] {label}: {d['name']} {d['amount']:.2f} {d['currency']}{note}"
                  + (f" - \"{d['message']}\"" if d["message"] else ""))
            recorded.append(d)
        if recorded:
            self.root.mkdir(parents=True, exist_ok=True)
            self.seen_path.write_text(json.dumps(sorted(self.seen)[-5000:]), encoding="utf-8")
        return recorded


def run_listener(root: Path, stop_after: float | None = None) -> int:
    token = load_token(root)
    if not token:
        print("Streamlabs Socket API 토큰이 없습니다.\n"
              "Streamlabs 대시보드 -> Settings -> API Settings -> API Tokens -> 'Your Socket API Token' 을 복사해서\n"
              "  python -m pokemon_ai streamlabs --set-token <토큰>\n을 한 번 실행하세요.")
        return 1
    try:
        import socketio  # python-socketio[client]
    except ImportError:
        print("python-socketio 가 없습니다:  py -m pip install -r pokemon_ai/requirements.txt")
        return 1

    rec = DonationRecorder(root)
    sio = socketio.Client(reconnection=True, reconnection_delay=2, reconnection_delay_max=30)

    @sio.event
    def connect():
        print("[Streamlabs] 연결됨. 후원이 오면 여기와 방송 계기판에 표시됩니다. (이 창을 닫으면 자동 반영이 멈춤)")

    @sio.event
    def disconnect():
        print("[Streamlabs] 연결 끊김. 자동으로 다시 접속합니다...")

    @sio.on("event")
    def on_event(data):
        try:
            rec.handle(data)
        except Exception as e:  # 이상한 데이터 하나로 멈추지 않게
            print(f"[Streamlabs] 처리 실패: {e}")

    while True:
        try:
            sio.connect(f"{URL}?token={token}", transports=TRANSPORTS)
            if stop_after is not None:  # 테스트용: 정해진 시간만 듣고 끝
                sio.sleep(stop_after)
                sio.disconnect()
                return 0
            sio.wait()
        except socketio.exceptions.ConnectionError as e:
            print(f"[Streamlabs] 접속 실패 ({e}). 토큰이 맞는지 확인하세요. 30초 후 다시 시도합니다.")
            time.sleep(30)
        except KeyboardInterrupt:
            try:
                sio.disconnect()
            except Exception:
                pass
            return 0
