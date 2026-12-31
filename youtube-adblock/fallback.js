// 2단계: 그래도 광고가 재생되면 음소거하고 16배속으로 넘기며 건너뛰기를 누른다.
// 끝으로 이동시키지 않는 이유: 광고가 본 영상과 이어져 있으면 영상까지 끝나버린다.
(() => {
  const SKIP = ".ytp-skip-ad-button, .ytp-ad-skip-button-modern, .ytp-ad-skip-button";
  const AD_RATE = 16;
  let saved = null; // 광고 전 { video, muted, rate }

  function restore() {
    if (!saved) return;
    saved.video.muted = saved.muted;
    saved.video.playbackRate = saved.rate;
    saved = null;
  }

  setInterval(() => {
    const player = document.querySelector(".html5-video-player.ad-showing");
    const video = player?.querySelector("video");
    if (!video) return restore();

    if (saved?.video !== video) {
      restore();
      saved = { video, muted: video.muted, rate: video.playbackRate };
    }
    video.muted = true;
    if (video.playbackRate !== AD_RATE) video.playbackRate = AD_RATE;
    player.querySelector(SKIP)?.click();
  }, 200);
})();
