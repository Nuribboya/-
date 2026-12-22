// 하이라이트 세로 영상의 배경 4장 (1080x1920). 가운데 y=620..1340 에 게임 화면이 올라간다.
// make_promo.js 의 로봇 그림을 그대로 쓴다.   node make_shorts_bg.js
const fs = require('fs'), path = require('path');
const src = fs.readFileSync(path.join(__dirname, 'make_promo.js'), 'utf8').split('// 비스듬한 칸')[0];
const { chromium, BOTS, bot, css } = new Function('require', src + ';return {chromium,BOTS,bot,css};')(require);
(async () => {
  const b = await chromium.launch();
  for (let i = 0; i < 4; i++) {
    const c = BOTS[i], p = await b.newPage({ viewport: { width: 1080, height: 1920 } });
    await p.setContent(`<style>${css}body{width:1080px;height:1920px}</style>
<div style="position:absolute;inset:1340px 0 0 0;background:linear-gradient(${c.bg2},${c.bg})"></div>
<div style="position:absolute;top:606px;left:0;width:100%;height:14px;background:${c.B}"></div>
<div style="position:absolute;top:1340px;left:0;width:100%;height:14px;background:#fff"></div>
<div class="fig" style="left:70px;top:1392px">${bot(i, 11)}</div>
<div style="position:absolute;left:290px;top:1420px;font-size:92px;line-height:1.1">AI ${i + 1}</div>
<div style="position:absolute;left:292px;top:1530px;font-size:38px;line-height:1.3;width:620px">4 AIs RACE TO BEAT POKÉMON FIRERED</div>`, { waitUntil: 'networkidle' });
    await p.evaluate(() => document.fonts.ready);
    await p.screenshot({ path: path.join(__dirname, `../../pokemon_ai/highlight_assets/bg${i + 1}.png`) });
  }
  await b.close();
})();
