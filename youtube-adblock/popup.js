const toggle = document.getElementById("toggle");

chrome.storage.local.get("enabled").then(({ enabled = true }) => { toggle.checked = enabled; });

toggle.addEventListener("change", async () => {
  await chrome.storage.local.set({ enabled: toggle.checked });
  const result = await chrome.runtime.sendMessage("apply");
  if (!result?.ok) {
    document.getElementById("status").textContent = "적용 실패: " + result?.error;
    return;
  }
  const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
  // url은 권한이 있는 사이트(유튜브)에서만 보인다.
  if (tab?.url) chrome.tabs.reload(tab.id);
});
