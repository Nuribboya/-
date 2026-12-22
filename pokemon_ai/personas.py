"""AI 마다 다른 플레이 성격.

같은 모델에 같은 화면을 보여 주면 4판이 똑같이 움직인다. 성격(우선순위)과 무작위성(temperature)을
판마다 다르게 줘서 서로 다른 길을 시도하게 한다. 한 AI 가 길을 찾으면 공유 교훈/지도로 나머지가 배운다.
방송 자막에도 성격 이름이 나와서 시청자가 응원할 캐릭터가 생긴다.
"""

from __future__ import annotations

import re
from dataclasses import dataclass


@dataclass(frozen=True)
class Persona:
    key: str
    title: str
    temperature: float
    style: str
    name: str = ""       # 방송 화면의 캐릭터 이름 (로봇). 시청자가 응원하고 채팅에서 부르는 이름
    voice: str = ""      # 생각 한 문장의 말투 (시청자용). 고르는 행동은 바뀌지 않아야 한다


PERSONAS = [
    Persona("explorer", "Explorer", 0.7,
            "EXPLORER. Prefer places you have not been yet (blank areas on the mini-map, unvisited doors). "
            "Talk to people and read signs when they are close. Keep the plan's goal, but take side paths near you. "
            "Catching: catch every NEW SPECIES you meet (weaken it, then the catch tool) while you have Poke Balls.",
            name="SCOUT", voice="cheerful and curious, excited about new places and new Pokemon"),
    Persona("speedrunner", "Speedrunner", 0.2,
            "SPEEDRUNNER. Do the plan's next step by the most direct route. Skip optional talking and items. "
            "Run from wild battles unless your Pokemon are too weak for what is ahead. "
            "Catching: only when the Advice says CATCH THIS (useful for the next gym); ignore NEW SPECIES.",
            name="TURBO", voice="impatient show-off who hates wasting time and is sure of winning"),
    Persona("careful", "Careful", 0.4,
            "CAREFUL TRAINER. Keep your Pokemon healthy: heal at a Pokemon Center when HP is below half. "
            "Fight wild Pokemon to level up before gyms and rival battles (aim 2 levels above the leader). "
            "Catching: catch what the Advice says CATCH THIS; weaken it safely first. Keep 5+ Poke Balls (buy tool).",
            name="SAGE", voice="calm old coach who worries about HP and always has a plan"),
    Persona("wildcard", "Wildcard", 0.9,
            "WILDCARD. When the obvious move does not work, try something different from what was already tried: "
            "other directions, other buttons, talking to people, the menu. Never repeat a move that was blocked. "
            "Catching: try to catch any wild Pokemon you like the look of, if you have Poke Balls.",
            name="GLITCH", voice="chaotic joker with strange logic who laughs at its own mistakes"),
]
BY_KEY = {p.key: p for p in PERSONAS}
CHOICES = ["auto", "none"] + list(BY_KEY)


def pick(choice: str, workdir_name: str) -> Persona | None:
    """auto: game1=Explorer, game2=Speedrunner, game3=Careful, game4=Wildcard, game5=Explorer ...
    혼자 돌리는 판(gameN 폴더가 아님)은 성격 없이 기본."""
    if choice == "none":
        return None
    if choice != "auto":
        return BY_KEY[choice]
    m = re.fullmatch(r"game(\d+)", workdir_name)
    if not m:
        return None
    return PERSONAS[(int(m.group(1)) - 1) % len(PERSONAS)]


def character(number: int) -> Persona:
    """게임 번호(1부터)의 캐릭터"""
    return PERSONAS[(number - 1) % len(PERSONAS)]


# 사용자(2회차): 롬 2개는 '센 3마리', 롬 2개는 '6마리 균등'. 성격과 맞춰 Speedrunner(game2)/Careful(game3) = 3마리,
# Explorer(game1)/Wildcard(game4) = 6마리 (원래 많이 잡는 성격). game5 부터는 같은 순서로 되풀이
TEAMS = ("even", "core", "core", "even")
TEAM_TEXT = {
    "core": "Team plan: 3 STRONG Pokemon. Keep your 3 best Pokemon and train only them; do not catch more once you have 3.",
    "even": "Team plan: 6 EVEN Pokemon. Catch different types until you have 6 and keep their levels close to your starter.",
}


def team_plan(choice: str, workdir_name: str) -> str:
    if choice in TEAM_TEXT:
        return choice
    m = re.fullmatch(r"game(\d+)", workdir_name)
    return TEAMS[(int(m.group(1)) - 1) % len(TEAMS)] if m else "even"


# 사용자(2회차): 스타팅도 다양하게. pret PalletTown_ProfessorOaksLab map.json: 볼은 (8,4) 이상해씨, (9,4) 꼬부기,
# (10,4) 파이리. 파이리는 3마리(game2)/6마리(game4) 둘 다 해 봐서 팀 방식끼리 바로 비교된다
STARTERS = ("BULBASAUR", "CHARMANDER", "SQUIRTLE", "CHARMANDER")
STARTER_BALL_X = {"BULBASAUR": 8, "SQUIRTLE": 9, "CHARMANDER": 10}


def starter_for(workdir_name: str) -> str:
    m = re.fullmatch(r"game(\d+)", workdir_name)
    return STARTERS[(int(m.group(1)) - 1) % len(STARTERS)] if m else ""
