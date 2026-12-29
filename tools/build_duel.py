"""pokemon_ai/duel.json 을 만든다: 상대 트레이너가 기술을 고르는 원본 스크립트와, 기술마다의 효과.

  python3 tools/build_duel.py <pret 소스 폴더> pokemon_ai/duel.json

읽는 것 (pret/pokeemerald): data/battle_ai_scripts.s, src/data/battle_moves.h, include/constants/moves.h, include/constants/abilities.h
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

START = ("AI_CheckBadMove", "AI_TryToFaint", "AI_CheckViability", "AI_SetupFirstTurn", "AI_Risky", "AI_PreferPowerExtremes",
         "AI_PreferBatonPass", "AI_HPAware", "AI_TrySunnyDayStart")
word = lambda s: int(s) if re.fullmatch(r"[-+]?\d+", s) else int(s, 16) if s.startswith("0x") else s


def scripts(text: str):
    """(명령 목록 [[이름, 인자...], ...], {이름표: 명령 번호}, {이름표: 목록})"""
    code, label, lists, cur = [], {}, {}, None
    for raw in text.splitlines():
        line = raw.split("@")[0].rstrip()
        if m := re.match(r"^(\w+):+\s*$", line):
            cur = m[1]
            label[cur] = len(code)
            continue
        t = line.strip()
        if m := re.match(r"\.(?:byte|2byte|hword)\s+(.+)", t):
            lists.setdefault(cur, []).append(word(m[1].strip()))
        elif t and t[0] not in ".#":
            op, *rest = t.split(None, 1)
            code.append([op] + [word(a.strip()) for a in rest[0].split(",")] if rest else [op])
    return code, label, lists


def reachable(code, label) -> set:
    """START 에서 갈 수 있는 명령만"""
    seen, todo = set(), [label[s] for s in START if s in label]
    while todo:
        k = todo.pop()
        while k < len(code) and k not in seen:
            seen.add(k)
            todo += [label[a] for a in code[k][1:] if a in label]
            if code[k][0] in ("end", "goto"):
                break
            k += 1
    return seen


def main(root: Path, out: Path) -> None:
    code, label, lists = scripts((root / "data/battle_ai_scripts.s").read_text())
    keep = sorted(reachable(code, label))
    new = {old: k for k, old in enumerate(keep)}
    used = {a for k in keep for a in code[k][1:] if isinstance(a, str)}
    code = [[f"@{new[label[a]]}" if a in label and label[a] in new and a not in lists else a for a in code[k]] for k in keep]      # 뛸 곳은 명령 번호로
    numbers = dict(re.findall(r"#define MOVE_(\w+)\s+(\d+)", (root / "include/constants/moves.h").read_text()))
    moves = {}
    for name, body in re.findall(r"\[MOVE_(\w+)\]\s*=\s*\{(.*?)\n    \}", (root / "src/data/battle_moves.h").read_text(), re.S):
        get = lambda k: re.search(rf"\.{k} = (-?\w+)", body)[1]
        moves[numbers[name]] = [name, get("effect").removeprefix("EFFECT_"), int(get("priority")), int(get("secondaryEffectChance")), int("MAKES_CONTACT" in body)]
    abilities = {n: a for a, n in re.findall(r"#define ABILITY_(\w+)\s+(\d+)", (root / "include/constants/abilities.h").read_text())}
    table = {"code": code, "start": {k: new[label[k]] for k in START if k in label},
             "lists": {k: v for k, v in lists.items() if k in used}, "moves": moves, "abilities": abilities}
    out.write_text(json.dumps(table, separators=(",", ":")) + "\n", encoding="utf-8")
    print(len(code), "commands", len(moves), "moves", len(abilities), "abilities", out.stat().st_size, "bytes")


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]))
