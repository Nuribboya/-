"""에메랄드에서 기술을 더 얻는 곳: 놓친 레벨업 기술을 되찾는 기술 가르치기 (폭풍마을, 하트비늘 1개) 와 길가의 집에서 주는 기술머신.

자리와 플래그는 pret data/maps/{Route109,FallarborTown,Route114,SootopolisCity}*/ 의 map.json 과 scripts.inc. 모델에게 고르라고 하지 않고,
기술 가치 (advisor.move_value) 가 뚜렷하게 오를 때만 들른다.
"""

from __future__ import annotations

from . import entry_plan

TUTOR = "FallarborTown_MoveRelearnersHouse"
TUTOR_AT = (4, 4)
# 109번도로 해변에 묻힌 하트비늘: 자리 -> 플래그 (FLAG_HIDDEN_ITEMS_START 0x1F4 + 0x34 / 0x5A). 셋째 것은 파도타기로만 간다
SCALES = {(33, 5): 0x228, (13, 16): 0x24E}
STORY_FLAGS = {"tm_dig": 0x105, "tm_brick": 0x79, "tm_quake": 0x442, "tm_bolt": 0xD1, "plant_key": 0xD0, "coin": 0x85}
# 가는 길에 있는 집: 그 집 앞 맵 -> (집, 주는 사람 자리, 받은 플래그, 주는 것)
GIFTS = {"Route114": ("Route114_FossilManiacsHouse", (3, 2), "tm_dig", "TM28 DIG"),
         "SootopolisCity": ("SootopolisCity_House1", (2, 4), "tm_brick", "TM31 BRICK BREAK")}
# 장면이 시작되기 전에 주워야 하는 공: 맵 -> (자리, 주운 플래그, 이름). 이 방의 가이오가 앞까지 걸으면 밖으로 실려 나가 다시 오려면 300걸음이다
BALLS = {"SeafloorCavern_Room9": ((14, 5), "tm_quake", "TM26 EARTHQUAKE")}
WORTH = 40                       # 기술 가치가 이만큼 올라야 들른다 (두번치기 85, 머드숏 48)
# 종길을 이기고 보라시티로 돌아왔을 때 폭풍마을까지 (왕복 14개 맵) 일부러 다녀올 만한 이득. 피드백 12/29 (game2): 민지에게 지다가 Lv38 에
# 진화한 번치코가 Lv36 의 브레이즈킥 (55) 을 놓쳐 Lv42 까지 불꽃세례뿐이다. 머드숏 (45) 과 손바닥치기 (47) 는 지나가는 길에만
DETOUR = 50
DETOUR_FROM = {"MauvilleCity", "Route111", "Route112", "FieryPath", "Route113"}
GAVE_UP: set = set()             # 세 번 해도 안 된 것: 자리나 집 이름 (agent_tutor 가 채운다)


def lessons(st) -> list[tuple]:
    """기술 가르치기에게 되찾을 것 [(이득, 파티 칸, 기술 번호, 지울 칸)], 이득이 큰 것부터. 한 마리에 하나"""
    from .advisor import _forget_choice, move_value, types_of
    from .gamedata import LEARNSET, MOVES
    out = []
    for slot, mon in enumerate(getattr(st, "party", None) or []):
        if entry_plan.line_of(mon.species_id) not in entry_plan.WANT or len(mon.moves) < 4:
            continue
        types, best = types_of(mon), None
        for lv, mid in LEARNSET.get(mon.species_id, []):
            if lv > mon.level or mid not in MOVES or any(mv.id == mid for mv in mon.moves):
                continue
            if not (pick := _forget_choice(mon, mid, None)):
                continue
            old = mon.moves[pick[1]]
            gain = move_value(mid, types) - move_value(old.id, types)
            if gain >= WORTH and (best is None or gain > best[0]):
                best = (gain, slot, mid, pick[1])
        if best:
            out.append(best)
    return sorted(out, reverse=True)


def scales(st) -> int:
    return sum(q for items in (getattr(st, "bag", None) or {}).values() for n, q in items if n == "HEART SCALE")


def line(st, way) -> str:
    """지금 맵에서 들를 곳이 있으면 안내 한 줄. way = story_emerald.way"""
    here = st.map_name
    if here in ("FallarborTown", TUTOR) and TUTOR not in GAVE_UP and scales(st) and lessons(st):
        if here == TUTOR:
            return f"go_to person at x={TUTOR_AT[0]}, y={TUTOR_AT[1]} and press A: he teaches a forgotten move for a HEART SCALE."
        if road := way(st, {TUTOR}):
            return f"the move tutor lives here: {road}"
    if here in DETOUR_FROM and "Balance" in (getattr(st, "badges", None) or []) and TUTOR not in GAVE_UP and scales(st) \
            and (todo := lessons(st)) and todo[0][0] >= DETOUR and (road := way(st, {TUTOR})) and " needs " not in road:
        from .gamedata import MOVES
        return f"{st.party[todo[0][1]].species} can remember {MOVES[todo[0][2]][0]} at the move tutor in Fallarbor Town: {road}"
    from . import errand_emerald
    if favor := errand_emerald.line(st, way):
        return favor
    for outside, (house, (x, y), flag, what) in GIFTS.items():
        if here not in (outside, house) or house in GAVE_UP or st.story.get(flag):
            continue
        if outside == "SootopolisCity" and not st.story.get("hm_waterfall"):      # 그란돈과 가이오가가 싸우는 동안은 들르지 않는다
            continue
        if here == house:
            return f"go_to person at x={x}, y={y} and press A to get {what}."
        if (road := way(st, {house})) and " needs " not in road:
            return f"{what} is given in a house here: {road}"
    return ""
