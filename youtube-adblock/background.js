// 켜짐/꺼짐 상태에 맞춰 유튜브에 넣을 스크립트를 등록하거나 해제한다.
const MATCHES = ["https://*.youtube.com/*", "https://www.youtube-nocookie.com/*"];
const COMMON = { matches: MATCHES, allFrames: true, runAt: "document_start" };
const SCRIPTS = [
  // MAIN: 유튜브 페이지와 같은 공간에서 실행돼야 광고 데이터를 지울 수 있다.
  { ...COMMON, id: "prune", js: ["prune.js"], world: "MAIN" },
  { ...COMMON, id: "fallback", js: ["fallback.js"], css: ["hide.css"] },
];

async function apply() {
  const { enabled = true } = await chrome.storage.local.get("enabled");
  const registered = await chrome.scripting.getRegisteredContentScripts();
  if (registered.length) {
    await chrome.scripting.unregisterContentScripts({ ids: registered.map((s) => s.id) });
  }
  if (enabled) await chrome.scripting.registerContentScripts(SCRIPTS);
  await chrome.action.setBadgeText({ text: enabled ? "" : "OFF" });
}

// 동시에 실행되면 중복 등록 오류가 나므로 차례대로 처리한다.
let queue = Promise.resolve();
const applyInOrder = () => (queue = queue.catch(() => {}).then(apply));

chrome.runtime.onInstalled.addListener(applyInOrder);
chrome.runtime.onStartup.addListener(applyInOrder);
chrome.runtime.onMessage.addListener((message, _sender, reply) => {
  if (message !== "apply") return;
  applyInOrder().then(() => reply({ ok: true }), (e) => reply({ ok: false, error: String(e) }));
  return true;
});
