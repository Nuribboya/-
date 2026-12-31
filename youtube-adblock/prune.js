// 1단계: 플레이어에 들어가는 영상 정보에서 광고 목록을 지워 광고가 시작되지 않게 한다.
// JSON.parse, fetch 같은 공용 함수는 바꾸지 않는다. 광고와 무관한 데이터까지 건드리게 되고,
// 유튜브도 이 함수들이 변조됐는지 검사한다.
(() => {
  const AD_KEYS = ["adPlacements", "adSlots", "playerAds", "adBreakHeartbeatParams"];
  const LOAD_METHODS = ["loadVideoByPlayerVars", "cueVideoByPlayerVars", "preloadVideoByPlayerVars"];

  function prune(response) {
    if (response && typeof response === "object") {
      for (const key of AD_KEYS) if (key in response) delete response[key];
    }
    return response;
  }

  // 페이지를 처음 열 때: 영상 정보가 HTML 안의 이 변수에 들어 있다.
  let initial;
  Object.defineProperty(window, "ytInitialPlayerResponse", {
    configurable: true,
    enumerable: true,
    get: () => initial,
    set: (value) => { initial = prune(value); },
  });

  // 다른 영상으로 이동할 때: 플레이어의 불러오기 함수에 영상 정보가 전달된다.
  const wrapped = new WeakSet();
  function wrapPlayers() {
    for (const player of document.querySelectorAll(".html5-video-player")) {
      if (wrapped.has(player) || typeof player.loadVideoByPlayerVars !== "function") continue;
      wrapped.add(player);
      for (const name of LOAD_METHODS) {
        const original = player[name];
        if (typeof original !== "function") continue;
        player[name] = function (vars, ...rest) {
          prune(vars?.raw_player_response);
          return original.call(this, vars, ...rest);
        };
      }
    }
  }
  setInterval(wrapPlayers, 200);
  document.addEventListener("yt-navigate-start", wrapPlayers, true);
})();
