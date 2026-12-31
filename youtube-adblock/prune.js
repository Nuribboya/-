// 1단계: 유튜브가 받는 영상 정보에서 광고 목록을 지워 광고가 시작되지 않게 한다.
(() => {
  const AD_KEYS = ["adPlacements", "adSlots", "playerAds", "adBreakHeartbeatParams"];

  function prune(data) {
    if (!data || typeof data !== "object") return data;
    // 응답 자체, { playerResponse }, [{ playerResponse }] 형태를 모두 처리한다.
    for (const item of Array.isArray(data) ? data : [data]) {
      for (const target of [item, item?.playerResponse]) {
        if (!target || typeof target !== "object") continue;
        for (const key of AD_KEYS) if (key in target) delete target[key];
      }
    }
    return data;
  }

  const parse = JSON.parse;
  JSON.parse = function (...args) {
    return prune(parse.apply(this, args));
  };

  const json = Response.prototype.json;
  Response.prototype.json = function (...args) {
    return json.apply(this, args).then(prune);
  };

  // 페이지를 처음 열 때는 영상 정보가 HTML 안의 이 변수에 들어 있다.
  let initial;
  Object.defineProperty(window, "ytInitialPlayerResponse", {
    configurable: true,
    enumerable: true,
    get: () => initial,
    set: (value) => { initial = prune(value); },
  });
})();
