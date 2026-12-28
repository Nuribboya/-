"""방송용 비용 계기판: AI 가 쓴 API 비용(달러)과 받은 후원을 날짜별로 기록하고 합산한다.

파일 (pokemon_ai_run/ 아래, 모든 AI 가 같이 씀)
  costs/2026-12-07/game1.json   그 날 game1 의 AI 가 쓴 비용 (AI 마다 자기 파일만 씀)
  donations.csv                 후원 기록: 날짜,금액,이름,통화   (python -m pokemon_ai donate 5 "Alice", Streamlabs 자동)
  meter_message.txt             (선택) 계기판 안내 문구. 없으면 기본 문구

단가: Claude API 공식 가격표 (100만 토큰당 USD, 2026-12 확인). 표에 없는 모델은 Opus 5.5 단가로 넉넉하게 잡는다.
로컬 모델(Ollama)은 0원.
"""

from __future__ import annotations

import csv
import json
import time
from pathlib import Path

from .rom import home

# 모델: (입력, 5분 캐시 쓰기, 캐시 읽기, 출력)  USD / 100만 토큰
PRICES = {
    "claude-opus-5-5": (4.00, 5.00, 0.20, 20.00),
    "claude-sonnet-5-5": (2.00, 2.50, 0.10, 10.00),
    "claude-haiku-5-5": (0.10, 0.125, 0.01, 0.50),  # 프롬프트 10만 토큰 이하 기준 (이 프로그램은 항상 그 이하)
}
DEFAULT_MESSAGE = "Enjoying the race? Tips are welcome!"   # 무료 모드에서도 사실인 말만 (예전: 'paid API calls')


def price_for(model: str) -> tuple[float, float, float, float]:
    for name, p in PRICES.items():
        if model and model.startswith(name):
            return p
    return PRICES["claude-opus-5-5"]


def call_cost(model: str, usage) -> float:
    """API 응답 usage 하나의 비용(USD)."""
    p_in, p_write, p_read, p_out = price_for(model)
    g = (lambda k: getattr(usage, k, None) or 0) if not isinstance(usage, dict) else (lambda k: usage.get(k) or 0)
    return (g("input_tokens") * p_in + g("cache_creation_input_tokens") * p_write
            + g("cache_read_input_tokens") * p_read + g("output_tokens") * p_out) / 1_000_000


class Ledger:
    def __init__(self, root: Path, key: str):
        self.root = Path(root)
        self.key = key  # 보통 game1, game2 ...

    def _day_file(self, day: str) -> Path:
        return self.root / "costs" / day / f"{self.key}.json"

    def add(self, usd: float, model: str = "") -> None:
        if usd <= 0:
            return
        day = time.strftime("%Y-%m-%d")
        f = self._day_file(day)
        f.parent.mkdir(parents=True, exist_ok=True)
        try:
            data = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            data = {"usd": 0.0, "calls": 0}
        data["usd"] = data.get("usd", 0.0) + usd
        data["calls"] = data.get("calls", 0) + 1
        data["model"] = model
        tmp = f.with_suffix(".tmp")
        tmp.write_text(json.dumps(data), encoding="utf-8")
        tmp.replace(f)

    # --- 합계 ---
    def cost_totals(self) -> tuple[float, float]:
        today, month = time.strftime("%Y-%m-%d"), time.strftime("%Y-%m")
        t = m = 0.0
        base = self.root / "costs"
        if base.exists():
            for d in base.iterdir():
                if not d.is_dir() or not d.name.startswith(month):
                    continue
                for f in d.glob("*.json"):
                    try:
                        usd = float(json.loads(f.read_text(encoding="utf-8")).get("usd", 0))
                    except (OSError, ValueError, json.JSONDecodeError):
                        continue
                    m += usd
                    if d.name == today:
                        t += usd
        return t, m

    def donation_totals(self) -> tuple[float, float, str]:
        today, month = time.strftime("%Y-%m-%d"), time.strftime("%Y-%m")
        t = m = 0.0
        last = ""
        path = home(self.root) / "donations.csv"
        if path.exists():
            with path.open(encoding="utf-8", newline="") as fp:
                for row in csv.reader(fp):
                    if len(row) < 2:
                        continue
                    try:
                        amount = float(row[1])
                    except ValueError:
                        continue
                    currency = row[3].strip().upper() if len(row) > 3 and row[3].strip() else "USD"
                    if currency != "USD":  # 계기판은 달러 기준: 다른 통화는 기록만 하고 합계에서 제외
                        continue
                    if row[0].startswith(month):
                        m += amount
                        if row[0].startswith(today):
                            t += amount
                    name = row[2].strip() if len(row) > 2 and row[2].strip() else "anonymous"
                    last = f"{name} ${amount:.2f}"
        return t, m, last

    def message(self) -> str:
        f = home(self.root) / "meter_message.txt"
        try:
            text = f.read_text(encoding="utf-8").strip()
        except OSError:
            text = ""
        return text or DEFAULT_MESSAGE

    def meter_line(self) -> str:
        """에뮬레이터에 보낼 METER 명령 내용: 오늘비용 이달비용 오늘후원 이달후원 | 마지막후원 | 문구"""
        ct, cm = self.cost_totals()
        dt, dm, last = self.donation_totals()
        return f"{ct:.2f} {cm:.2f} {dt:.2f} {dm:.2f} |{last}|{self.message()}"


def add_donation(root: Path, amount: float, name: str = "", currency: str = "USD") -> None:
    path = home(root) / "donations.csv"
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8", newline="") as fp:
        csv.writer(fp).writerow([time.strftime("%Y-%m-%d %H:%M:%S"), f"{amount:.2f}", name, currency.upper()])
