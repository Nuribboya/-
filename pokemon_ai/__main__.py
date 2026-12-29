"""사용법:
  python -m pokemon_ai check                 # mGBA 연결/롬 확인 + 현재 게임 상태 출력 (API 키 불필요)
  python -m pokemon_ai press A A START       # 버튼 수동 테스트
  python -m pokemon_ai play --max-actions 300
  python -m pokemon_ai stats                 # 판별 성적 비교 (배지를 몇 번째 행동에 땄는지)
  python -m pokemon_ai lessons               # 지금까지 쌓인 교훈 보기
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

# START_ALL.bat 은 에메랄드를 켠다 (3회차까지는 파이어레드). 파이어레드는 FIRERED_ALL.bat 이 POKEMON_GAME=firered 로 켠다.
# rom.py 가 불러와지는 순간 게임이 정해지므로 그 전에 적는다. 이어서 띄우는 AI 창들이 이 값을 물려받는다
if __name__ == "__main__" and "autostart" in sys.argv[1:3]:
    os.environ.setdefault("POKEMON_GAME", "emerald")

from .bridge import MGBABridge
from .firered import FireRedMemory
from .rom import R


def check_rom(bridge: MGBABridge) -> bool:
    code = bridge.game_code()
    version = bridge.u8(0x080000BC)  # GBA 롬 헤더의 software version
    print(f"게임 코드: {code}, 롬 버전: 1.{version}")
    if R.code not in code:
        print(f"경고: {R.name} 영문판({R.code})이 아닙니다. 메모리 주소가 맞지 않습니다.")
        return False
    if version != 0:
        print("경고: v1.0 롬이 아닙니다. 이 프로그램의 RAM/ROM 주소는 v1.0 기준이라 값이 틀릴 수 있습니다.")
        return False
    return True


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="pokemon_ai", description="Claude로 포켓몬 파이어레드를 플레이")
    p.add_argument("--host", default="127.0.0.1")
    p.add_argument("--port", type=int, default=8888)
    sub = p.add_subparsers(dest="cmd", required=True)

    sub.add_parser("check", help="연결 확인 및 상태 출력")
    st = sub.add_parser("stats", help="판별 성적 비교")
    st.add_argument("--workdir", default="pokemon_ai_run")
    dn = sub.add_parser("donate", help="후원 기록 (방송 계기판에 반영)")
    dn.add_argument("amount", type=float, help="금액 (USD)")
    dn.add_argument("name", nargs="?", default="", help="후원자 이름 (영문 권장, 화면에 표시)")
    dn.add_argument("--root", default="pokemon_ai_run")
    sl = sub.add_parser("streamlabs", help="Streamlabs 후원을 자동으로 계기판에 반영 (켜 두기)")
    sl.add_argument("--set-token", default=None, help="Streamlabs Socket API 토큰 저장 (한 번만)")
    sl.add_argument("--root", default="pokemon_ai_run")
    ch = sub.add_parser("chat", help="유튜브 채팅의 시청자 부탁 받기 (켜 두기)")
    ch.add_argument("--root", default="pokemon_ai_run")
    ch.add_argument("--set-key", default=None, help="YouTube Data API 키 저장 (한 번만)")
    ch.add_argument("--source", default=None, help="채널 @이름 또는 방송 링크")
    ch.add_argument("--game", type=int, default=None, help="번호 없는 부탁을 받을 게임 (기본 4)")
    ch.add_argument("--say", default=None, help="시험: 채팅에 이 말이 올라온 것처럼 (예: --say \"game 1 leave out Charmander\")")
    sh = sub.add_parser("show", help="방송 화면 꾸미기: 큰 화면 + 순위판 + AI 생각 (켜 두기, 새 gbaemu 필요)")
    sh.add_argument("--root", default="pokemon_ai_run")
    sh.add_argument("--screen-port", type=int, default=8887, help="에뮬레이터 화면 포트 (AI 포트 시작 번호 - 1)")
    vo = sub.add_parser("voice", help="AI 목소리 설치 (한 번만, 무료)")
    vo.add_argument("--root", default="pokemon_ai_run")
    hl = sub.add_parser("highlights", help="저장된 하이라이트 장면을 세로 영상(mp4)으로 만들기 (켜 두기)")
    hl.add_argument("--root", default="pokemon_ai_run")
    hl.add_argument("--once", action="store_true", help="지금 있는 것만 만들고 끝내기")
    ec = sub.add_parser("emerald-check", help="에메랄드 롬 확인 (EMERALD_CHECK.bat)")
    ec.add_argument("rom", nargs="?", default="")
    ec.add_argument("--emu", default="")
    ec.add_argument("--root", default="pokemon_ai_run")

    mt = sub.add_parser("meter", help="오늘/이번 달 AI 비용과 후원 합계 보기")
    mt.add_argument("--root", default="pokemon_ai_run")
    jn = sub.add_parser("journal", help="누적 플레이 일지(JOURNAL.md) 보기")
    jn.add_argument("--workdir", default="pokemon_ai_run")
    ls = sub.add_parser("lessons", help="쌓인 교훈 보기")
    ls.add_argument("--workdir", default="pokemon_ai_run")
    pp = sub.add_parser("press", help="버튼 수동 입력")
    pp.add_argument("buttons", nargs="+")

    au = sub.add_parser("autostart", help="한 번에 시작: Ollama -> 에뮬레이터 -> 게임마다 AI 창")
    au.add_argument("--mode", choices=["free", "hybrid", "claude"], default="free",
                    help="free: 로컬 모델만(무료), hybrid: 로컬 + Claude 코치, claude: Claude 만")
    au.add_argument("--count", type=int, default=0, help="AI 를 붙일 게임 수 (0 = 떠 있는 게임 전부)")
    au.add_argument("--emu", default=None, help="gbaemu.exe 경로 (처음 한 번만, 이후 기억)")
    au.add_argument("--emu-args", default="--stream --ai")
    au.add_argument("--local-model", default="qwen3-vl:4b-instruct")
    au.add_argument("--local-ctx", type=int, default=4096)
    au.add_argument("--coach-model", default="claude-haiku-5-5")
    au.add_argument("--max-actions", type=int, default=1000)
    au.add_argument("--workdir", default="pokemon_ai_run")
    au.add_argument("--many-windows", action="store_true", help="예전처럼 AI 마다 창을 따로 연다 (기본: 창 하나)")
    au.add_argument("play_args", nargs=argparse.REMAINDER, help="-- 뒤에 각 AI 의 play 옵션 추가")
    sub.add_parser("update", help="GitHub 에서 새 버전을 받아 pokemon_ai 폴더에 적용")
    nr = sub.add_parser("new-run", help="지금 판들을 보관하고 처음부터 (NEW_RUN_EMERALD.bat)")
    nr.add_argument("--root", default="pokemon_ai_run")
    fb = sub.add_parser("feedback", help="막힘/오류를 모아서 GitHub 피드백 스레드에 올림 (켜 두기)")
    fb.add_argument("--root", default="pokemon_ai_run")
    fb.add_argument("--setup", action="store_true", help="GitHub 토큰 저장")
    mu = sub.add_parser("multi", help="직접 만든 에뮬레이터에 여러 판을 띄우고 판마다 AI 하나씩 (방송용)")
    mu.add_argument("--rom", required=True, help="파이어레드 ROM 경로")
    mu.add_argument("--count", type=int, default=4, help="동시에 돌릴 판 수 (최대 16)")
    mu.add_argument("--emu", default=None, help="gbaemu-sdl 실행 파일 경로 (기본: gba_emu/gbaemu-sdl)")
    mu.add_argument("--workdir", default="pokemon_ai_run", help="판별 기록 폴더의 상위 폴더")
    mu.add_argument("--emu-args", default="--stream", help="에뮬레이터에 넘길 옵션 (기본: --stream)")
    mu.add_argument("play_args", nargs=argparse.REMAINDER, help="-- 뒤에 각 AI 의 play 옵션")

    pl = sub.add_parser("play", help="AI 플레이 시작")
    pl.add_argument("--model", default="claude-opus-5-5")
    pl.add_argument("--effort", default="medium", choices=["low", "medium", "high", "xhigh", "max"])
    pl.add_argument("--max-actions", type=int, default=500, help="이 횟수만큼 행동하면 종료 (비용 상한용)")
    pl.add_argument("--episode-turns", type=int, default=30, help="대화를 리셋하기 전 턴 수")
    pl.add_argument("--save-every", type=int, default=50, help="N 행동마다 세이브스테이트")
    pl.add_argument("--save-slot", type=int, default=1)
    pl.add_argument("--load-slot", type=int, default=None, help="시작 전에 이 슬롯의 세이브스테이트 불러오기")
    pl.add_argument("--workdir", default="pokemon_ai_run", help="노트/로그 저장 폴더")
    pl.add_argument("--force", action="store_true", help="롬 확인 경고를 무시하고 실행")
    pl.add_argument("--stuck-threshold", type=int, default=40, help="진척 없이 이만큼 행동하면 막힘 경고")
    pl.add_argument("--checkpoint-slot", type=int, default=2, help="새 맵 첫 방문/배지 획득 때 저장할 슬롯")
    pl.add_argument("--rewind-on-whiteout", action="store_true", help="전멸하면 마지막 체크포인트로 되돌림")
    pl.add_argument("--team", default="auto", choices=["auto", "core", "even"],
                    help="core = 센 3마리만 키움, even = 6마리 균등 (auto: game1/4 even, game2/3 core)")
    pl.add_argument("--persona", default="auto", choices=["auto", "none", "explorer", "speedrunner", "careful", "wildcard"],
                    help="플레이 성격. auto: game1=explorer, game2=speedrunner, game3=careful, game4=wildcard")
    pl.add_argument("--local-temp", type=float, default=None,
                    help="로컬 모델 무작위성 (기본: 성격별 0.2~0.9, 성격 없으면 0.3)")
    pl.add_argument("--auto-update", action="store_true",
                    help="10분마다 새 버전을 확인해서, 있으면 받아 적용하고 스스로 다시 시작")
    pl.add_argument("--keep-going", action="store_true",
                    help="--max-actions 에 닿으면 일지를 쓰고 같은 게임을 다음 판으로 이어서 계속 (방송용)")
    pl.add_argument("--no-share", action="store_true",
                    help="여러 판을 같이 돌릴 때 교훈/지도를 나눠 쓰지 않고 각자 따로 배움")
    pl.add_argument("--local-model", default=None,
                    help="로컬 모델(Ollama) 이름. 주면 혼합 모드: 평소엔 로컬, 중요할 때만 Claude 코치 (예: qwen3-vl:8b)")
    pl.add_argument("--ollama-url", default="http://127.0.0.1:11434")
    pl.add_argument("--local-only", action="store_true", help="Claude 를 전혀 부르지 않음 (API 요금 0원)")
    pl.add_argument("--claude-every", type=int, default=100, help="혼합 모드: 로컬 행동 N번마다 Claude 점검")
    pl.add_argument("--coach-turns", type=int, default=8, help="혼합 모드: 막혔을 때 Claude 가 직접 플레이할 최대 턴")
    pl.add_argument("--local-ctx", type=int, default=4096,
                    help="로컬 모델 문맥 크기. 그래픽 메모리가 모자라면(ollama ps 에 CPU 가 섞이면) 줄이세요")
    pl.add_argument("--local-think", choices=["auto", "on", "off"], default="auto",
                    help="로컬 모델의 생각 모드 (thinking 모델에서 off 로 두면 빨라짐)")
    return p


# ---- 명령마다 함수 하나: (args, argv) -> 끝낼 때의 번호 (0 = 정상) ----
def cmd_feedback(args, argv) -> int:
    from . import feedback
    if args.setup:
        feedback.setup(Path(args.root))
        return 0
    from .updater import Watcher
    return feedback.run_poster(Path(args.root), watcher=Watcher())


def cmd_show(args, argv) -> int:
    from . import show
    from .updater import Watcher
    return show.run(Path(args.root), args.screen_port, watcher=Watcher())


def cmd_voice(args, argv) -> int:
    from . import voice_setup
    return voice_setup.setup(Path(args.root))


def cmd_update(args, argv) -> int:
    from .updater import update
    update()
    return 0


def cmd_new_run(args, argv) -> int:
    from .new_run import run
    return run(Path(args.root))


def cmd_stats(args, argv) -> int:
    from .learning import RunLog
    print(RunLog.report(Path(args.workdir) / "runs.json"))
    return 0


def cmd_chat(args, argv) -> int:
    from . import chatplay
    root = Path(args.root)
    if args.say is not None:
        return _chat_say(root, args.say)
    if args.set_key or args.source or args.game:
        root.mkdir(parents=True, exist_ok=True)
        if args.set_key:
            chatplay.key_path(root).write_text(args.set_key.strip(), encoding="utf-8")
        cfg = chatplay.save_config(root, source=args.source, game=args.game)
        print(f"저장했습니다. 번호 없는 부탁은 게임{cfg['game']} 이 받습니다")
        return 0
    return chatplay.listen(root)


def _chat_say(root: Path, text: str) -> int:
    """시험: 채팅에 text 가 올라온 것처럼"""
    from . import chatplay
    ask = chatplay.parse_request(text)
    if ask:
        game = ask[0] or chatplay.load_config(root)["game"]
        chatplay.push_request(root, game, ask[1], ask[2])
        print(f"Sent to game{game}: {ask[1]} #{ask[2]}. Watch the text under that game.")
        return 0
    cmd = chatplay.parse_command(text) if chatplay.load_config(root).get("direct") is True else None
    if cmd is not None:
        chatplay.push(root, *cmd, who="test")
        print(f"보냄: {cmd[0]} x{cmd[1]} -> 게임{chatplay.load_config(root)['game']}")
        return 0
    import time
    if chatplay.Ballot(root).hear("test", text, time.time()):
        print("Vote counted. Watch the big screen (camera) or the bottom right panel (yes / no).")
        return 0
    print("Not a request. Try: 2 / turbo / game 1 leave out Charmander / game 1 bring back Charmander / "
          "game 1 Pidgey first / game 1 catch Pikachu  (yes / no works only during a boss battle)")
    return 1


def cmd_highlights(args, argv) -> int:
    from .highlights import watch
    return watch(Path(args.root), once=args.once)


def cmd_streamlabs(args, argv) -> int:
    from .streamlabs import run_listener, token_path
    root = Path(args.root)
    if args.set_token:
        root.mkdir(parents=True, exist_ok=True)
        token_path(root).write_text(args.set_token.strip(), encoding="utf-8")
        print(f"토큰을 저장했습니다: {token_path(root)}  (이 파일은 남에게 보여주지 마세요)")
        return 0
    return run_listener(root)


def cmd_donate(args, argv) -> int:
    from .costs import add_donation
    add_donation(Path(args.root), args.amount, args.name)
    print(f"후원 기록: ${args.amount:.2f} {args.name} (AI 가 다음 행동 때 화면에 반영합니다)")
    return cmd_meter(args, argv)


def cmd_emerald_check(args, argv) -> int:
    from .emerald_check import run
    return run(args.rom, args.emu, Path(args.root))


def cmd_meter(args, argv) -> int:
    from .costs import Ledger
    lg = Ledger(Path(args.root), "-")
    ct, cm = lg.cost_totals()
    dt, dm, last = lg.donation_totals()
    print(f"오늘  AI 비용 ${ct:.2f} / 후원 ${dt:.2f}\n이번 달 AI 비용 ${cm:.2f} / 후원 ${dm:.2f}\n마지막 후원: {last or '-'}")
    return 0


def cmd_journal(args, argv) -> int:
    jp = Path(args.workdir) / "JOURNAL.md"
    print(jp.read_text(encoding="utf-8") if jp.exists() else "아직 일지가 없습니다 (판이 한 번 끝나면 생깁니다).")
    return 0


def cmd_lessons(args, argv) -> int:
    from .learning import ai_label
    path = Path(args.workdir) / "lessons.json"
    if not path.exists() and (Path(args.workdir) / "shared" / "lessons.json").exists():
        path = Path(args.workdir) / "shared" / "lessons.json"  # 여러 판이 같이 쓰는 교훈
    items = json.loads(path.read_text(encoding="utf-8")) if path.exists() else []
    for x in items:
        by = f" ({ai_label(x['by'])}{', 자동' if x.get('auto') else ''})" if x.get("by") else ""
        print(f"#{x['id']} [{x['map'] or 'general'}/{x['context']}]{by} {x['situation']}\n    -> {x['lesson']}")
    print(f"총 {len(items)}개 ({path})")
    return 0


def _extra(args) -> list[str]:
    """-- 뒤에 적은 play 옵션"""
    return args.play_args[1:] if args.play_args[:1] == ["--"] else args.play_args


def cmd_autostart(args, argv) -> int:
    from .autostart import run_autostart
    return run_autostart(mode=args.mode, count=args.count, base_port=args.port, emu=args.emu,
                         emu_args=args.emu_args, local_model=args.local_model, local_ctx=args.local_ctx,
                         coach_model=args.coach_model, max_actions=args.max_actions,
                         workdir_root=args.workdir, extra=_extra(args), one_window=not args.many_windows)


def cmd_multi(args, argv) -> int:
    from .multi import DEFAULT_EMU, run_multi
    count = max(1, min(args.count, 16))
    return run_multi(args.emu or str(DEFAULT_EMU), args.rom, count, args.port, args.workdir, args.emu_args, _extra(args))


def cmd_check(args, argv) -> int:
    bridge = _connect(args)
    if bridge is None:
        return 1
    check_rom(bridge)
    print(FireRedMemory(bridge).state().summary())
    return 0


def cmd_press(args, argv) -> int:
    bridge = _connect(args)
    if bridge is None:
        return 1
    for b in args.buttons:
        bridge.press(b.upper())
    return 0


def _connect(args) -> MGBABridge | None:
    bridge = MGBABridge(args.host, args.port)
    if bridge.ping():
        return bridge
    print("브리지 응답이 없습니다.")
    return None


# ---- play: AI 플레이 ----
def cmd_play(args, argv) -> int:
    bridge = _connect(args)
    if bridge is None:
        return 1
    if not check_rom(bridge) and not args.force:
        print("--force 로 강제 실행할 수 있지만 상태 정보가 틀릴 수 있습니다.")
        return 1
    if args.load_slot is not None:
        bridge.load_state(args.load_slot)
    make_agent = _agent_maker(args, bridge)
    if make_agent is None:
        return 1
    from .feedback import emulator_back
    emulator_back(Path(args.workdir).resolve().parent)  # 여기까지 왔으면 에뮬레이터에 연결된 상태
    restart = _play_runs(args, bridge, make_agent)
    try:                    # 에뮬레이터는 포트마다 AI 하나만 받는다: 새 AI 가 바로 붙을 수 있게 연결을 놓는다
        bridge.close()
    except Exception:
        pass
    return RESTART if restart else 0


def _agent_maker(args, bridge):
    """판마다 새 AI 를 만드는 함수. 옵션이 맞지 않으면 None"""
    from .agent import Agent  # anthropic 패키지는 play 에서만 필요
    common = dict(model=args.model, effort=args.effort, episode_turns=args.episode_turns,
                  save_every=args.save_every, save_slot=args.save_slot, workdir=args.workdir,
                  stuck_threshold=args.stuck_threshold, checkpoint_slot=args.checkpoint_slot,
                  rewind_on_whiteout=args.rewind_on_whiteout, share=not args.no_share, persona=args.persona,
                  team=args.team)
    if not args.local_model:
        if args.local_only:
            print("--local-only 는 --local-model 과 같이 써야 합니다 (예: --local-model qwen3-vl:8b)")
            return None
        return lambda: Agent(bridge, **common)
    from .hybrid import HybridAgent, OllamaModel
    think = {"auto": False, "on": True, "off": False}[args.local_think]  # auto: 끄기를 시도하고, 지원 안 하면 기본값
    local = OllamaModel(args.local_model, args.ollama_url, think=think, num_ctx=args.local_ctx)
    print(f"혼합 모드: 로컬 {args.local_model}" + (" 단독 (Claude 안 씀)" if args.local_only else f" + Claude 코치 {args.model}"))
    return lambda: HybridAgent(bridge, local, claude_every=args.claude_every, coach_turns=args.coach_turns,
                               local_only=args.local_only, local_temp=args.local_temp, **common)


def _play_runs(args, bridge, make_agent) -> bool:
    """한 판씩 이어서 플레이. 새 버전을 받아 다시 시작해야 하면 True"""
    from .updater import UpdateAvailable, Watcher
    from .feedback import emulator_back
    watcher = Watcher() if args.auto_update else None
    restart = False
    crash_times: list[float] = []

    def rested(agent) -> str:
        """클리어한 판이면 멈추고 쉬었다가 까닭을 돌려준다 (_rest). 아직 하는 판이면 빈 글"""
        return "" if not _cleared(agent, bridge) else _rest(agent, watcher) if args.keep_going else "stop"
    while True:
        crashed = interrupted = False
        agent = make_agent()  # 판마다 새로 만든다: 새 판 번호, 지난 판 일지/조언을 다시 읽음
        agent.update_watcher = watcher
        if why := rested(agent):
            if why == "again":
                continue
            restart = why == "update"
            break
        try:
            agent.run(max_actions=args.max_actions)
        except UpdateAvailable:
            restart = True
        except Exception as e:
            _record_crash(args, e)
            if not args.keep_going or not _wait_after_crash(crash_times):
                raise
            crashed = True
        except KeyboardInterrupt:
            interrupted = True
            print("\n중단됨. 세이브스테이트 저장 중...")
            try:
                bridge.save_state(args.save_slot)
            except Exception:
                pass
        finally:
            try:
                agent.finish_run()  # 판 보고서 + 다음 판 조언
            except KeyboardInterrupt:
                interrupted = True
            except Exception as e:
                print(f"[일지] 작성 실패: {e}")
        if restart or interrupted or not args.keep_going:
            break
        if crashed:
            try:
                if bridge.ping():  # 연결이 끊겼으면 여기서 다시 붙는다 (bridge 가 알아서 재연결)
                    emulator_back(Path(args.workdir).resolve().parent)
            except Exception as e:
                print(f"[자동 복구] 에뮬레이터 연결 확인 실패: {e}")
            if watcher is not None and watcher.newer():     # 피드백 16:50 (game3): 1분에 두 번 꺼졌다. 고친 버전이 있으면 바로 받는다
                restart = True
                break
            continue
        if why := rested(agent):                     # 새 버전 확인보다 먼저: 이긴 판은 전당 화면부터 보여 준다
            if why == "again":
                continue
            restart = why == "update"
            break
        if watcher is not None and watcher.newer():  # 판 사이에도 한 번 확인
            restart = True
            break
        print("\n=== 다음 판으로 이어서 계속합니다 (--keep-going) ===")
    print(f"토큰 사용량: {agent.usage}")
    return restart


def _record_crash(args, e: Exception) -> None:
    """오류는 피드백으로 바로 올린다 (에뮬레이터가 꺼진 건 처음 한 번만)"""
    from . import feedback
    from .bridge import EmulatorGone
    from .updater import local_version
    root = Path(args.workdir).resolve().parent
    if not isinstance(e, EmulatorGone) or feedback.first_emulator_down(root):
        feedback.record(root, "crash", Path(args.workdir).name,
                        error=feedback.crash_text(e), version=local_version())


def _wait_after_crash(crash_times: list[float]) -> bool:
    """방송용(--keep-going): 오류로 AI 가 꺼져 있지 않도록 잠깐 쉰 뒤 새 판으로 다시 시작한다 (except 안에서 부른다).
    30분 안에 6번째면 False"""
    import time
    import traceback
    traceback.print_exc()
    crash_times[:] = [t for t in crash_times if time.time() - t < 1800] + [time.time()]
    if len(crash_times) > 5:
        print("\n30분 안에 오류가 6번 났습니다. 같은 오류가 반복되는 것 같아 멈춥니다 (피드백에 올라감).")
        return False
    print(f"\n[자동 복구] 오류가 나서 30초 뒤 다시 시작합니다 ({len(crash_times)}/5)...")
    time.sleep(CRASH_WAIT)
    return True


COMMANDS = {"feedback": cmd_feedback, "show": cmd_show, "voice": cmd_voice, "update": cmd_update, "stats": cmd_stats,
            "chat": cmd_chat, "highlights": cmd_highlights, "streamlabs": cmd_streamlabs, "donate": cmd_donate,
            "meter": cmd_meter, "emerald-check": cmd_emerald_check, "journal": cmd_journal, "lessons": cmd_lessons, "autostart": cmd_autostart,
            "multi": cmd_multi, "check": cmd_check, "press": cmd_press, "play": cmd_play}


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    return COMMANDS[args.cmd](args, argv)


CRASH_WAIT = 30  # 초
# 전당 화면은 길어도 이 안에 (프레임) 끝난다. 클리어 표시는 이 화면이 시작될 때 켜진다 (pret post_battle_event_funcs.c GameClear). hall_of_fame.c:
# 저장, 포켓몬 여섯 마리를 200씩, 색종이 400, 주인공 190 -> 'LEAGUE CHAMPION! CONGRATULATIONS!' 에서 A 를 누를 때까지 기다린다
HALL_PAGE = {"last": "last page of the Hall of Fame", "": "not in the Hall of Fame"}
HALL_FRAMES = 3600
REST_LOOK = 60   # 초: 쉬는 판을 다시 보는 간격


def _rest(agent, watcher=None) -> str:
    """클리어한 판은 프로그램을 끝내지 않고 쉰다: 끝내면 한 창 실행 (autostart.OneWindow) 이 1분마다 다시 켜서 판 번호만 늘어난다.
    'again' = 처음부터 다시 하거나 다른 세이브로 바꿨다 (이어서 한다), 'update' = 새 버전이 왔다, 'stop' = Ctrl+C"""
    import time
    try:
        while True:
            time.sleep(REST_LOOK)
            if watcher is not None and watcher.due() and watcher.newer():
                return "update"
            try:
                if not agent.mem.state().game_clear:
                    return "again"
            except Exception:            # 에뮬레이터를 껐다: 다시 켜질 때까지 기다린다 (bridge 가 다시 붙는다)
                pass
    except KeyboardInterrupt:
        return "stop"


def _hall(bridge) -> str:
    """전당 화면: '' (전당 화면이 아니다), 'going' (아직 넘어가는 중), 'last' (마지막 쪽에서 A 를 기다린다)"""
    if bridge.u32(R.MAIN + 4) & ~1 not in (R.CB2_HALL_LOAD, R.CB2_HALL):
        return ""
    tasks = bridge.read(R.TASKS, 0x28 * 16)
    end = any(tasks[k + 4] and int.from_bytes(tasks[k:k + 4], "little") & ~1 == R.TASK_HALL_END for k in range(0, len(tasks), 0x28))
    return "last" if end else "going"


def _cleared(agent, bridge) -> bool:
    """사용자: 클리어된 판은 일시정지하고 나머지 위주로 -> 전당 등록이 끝난 판이면 에뮬레이터에서 이 판을 멈추고 AI 는 쉰다
    (다시 켜도 클리어한 판은 바로 멈춤: 다른 판들이 로컬 모델을 나눠 쓰므로 더 빨라진다). 방금 이겼거나, 전당 화면 중간에 멈춰 있으면
    (피드백 22:56: 게임2와 3 은 화면이 시작되자마자 멈췄다) 마지막 쪽까지 보여 주고 멈춘다. 버튼은 누르지 않는다"""
    try:
        if not agent.mem.state().game_clear:
            return False
    except Exception:
        return False
    page = "?"
    try:
        for _ in range(HALL_FRAMES // 60):
            if (page := _hall(bridge)) != "going":
                break
            bridge.wait(60)
    except Exception as e:
        print(f"[전당 화면] {type(e).__name__}: {e}")
    try:
        did = bridge.pause_game()
    except Exception as e:
        did = f"pause failed: {e}"
    print(f"\n*** 게임 클리어: 이 판은 멈추고 AI 는 쉽니다 ({did}) ***")
    try:   # 피드백 표에 'closed or crashed' 대신 '클리어' 로 보이게 (박동 스레드도 멈춤)
        from . import feedback
        from .agent import Agent
        from .updater import local_version
        Agent._beat_owner.pop(agent.workdir.name, None)
        feedback.write_beat(agent.workdir.parent, agent.workdir.name, cleared=True, version=local_version(),
                            doing=f"{did}; {HALL_PAGE.get(page, 'Hall of Fame still going')}")
    except Exception:
        pass
    return True


# ---- 스스로 새 코드로 바꾸는 프로그램들 ----
RESTART = 75                 # 이 번호로 끝나면 '새 버전으로 다시 켜 달라' (show.RESTART, feedback.RESTART 와 같다)
WATCHED = ("play", "show", "feedback")
CHILD = "POKEMON_AI_CHILD"   # 일하는 프로세스라는 표시


def _watch_over(argv: list[str]) -> int:
    """일은 따로 띄운 프로세스가 하고, 이쪽은 (가볍게) 지켜보다가 새 버전이 오면 받아서 다시 띄운다.
    예전에는 일하던 프로세스가 새 프로세스를 띄워 놓고 끝나기를 기다렸다. 2026-12-29 하루에 AI 마다 45번 업데이트: 70MB 짜리가 45겹 쌓였다"""
    import subprocess
    me = [sys.executable, "-m", "pokemon_ai"]
    while True:
        p = subprocess.Popen([*me, *argv], env={**os.environ, CHILD: "1"})
        try:
            rc = p.wait()
        except KeyboardInterrupt:            # 창에서 Ctrl+C: 일하는 쪽도 같이 받았다. 저장하고 일지를 쓸 때까지 기다린다
            try:
                return p.wait(timeout=30)
            except (KeyboardInterrupt, subprocess.TimeoutExpired):
                p.kill()
                return 1
        if rc != RESTART:
            return rc
        subprocess.call([*me, "update"])     # 다른 AI 가 이미 받았으면 그대로
        print("[업데이트] 새 코드로 다시 시작합니다...\n", flush=True)


def _stacked(args) -> bool:
    """예전 버전이 띄운 프로세스면 한 번만 True: 끝내면 겹겹이 기다리던 것이 모두 닫히고, 한 창 실행 (OneWindow) 이 1분 뒤 새로 켠다.
    창을 따로 연 실행이나 새 버전의 한 창 실행 (POKEMON_AI_WINDOW) 이 켠 것이면 그냥 일한다"""
    if os.environ.get("POKEMON_AI_WINDOW") or os.environ.get("PYTHONUNBUFFERED") != "1" or sys.stdout and sys.stdout.isatty():
        return False
    home = Path(args.workdir if args.cmd == "play" else args.root).resolve()
    root, name = (home.parent, home.name) if args.cmd == "play" else (home, args.cmd)
    try:
        (root / "feedback").mkdir(parents=True, exist_ok=True)
        open(root / "feedback" / f"unstacked_{name}", "x").close()
    except OSError:                          # 이미 했다 (또는 적을 수 없다)
        return False
    print("[업데이트] 예전 버전이 남긴 프로그램을 닫습니다. 1분 뒤 저절로 다시 켜집니다.", flush=True)
    return True


def start() -> int:
    args = build_parser().parse_args()
    if args.cmd not in WATCHED or os.environ.get(CHILD):
        return main()
    return 0 if _stacked(args) else _watch_over(sys.argv[1:])


if __name__ == "__main__":
    sys.exit(start())
