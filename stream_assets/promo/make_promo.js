// 방송 홍보 그림: 썸네일(1280x720), 채널 배너(2560x1440), 프로필(800x800). 캐릭터는 모두 직접 그린 도트.
// node make_promo.js   (playwright 와 인터넷 글꼴 필요)
const { chromium } = require('playwright');
const path = require('path');
const BODY = [
  '..OOOOOOOOOOO...', '.OBLLLLLLLLLBO..', '.OBFFFFFFFFFBO..', '.OBFFEEFFEEFBO..', '.OBFFEEFFEEFBO..',
  '.OBFFFFFFFFFBO..', '.ODBBBBBBBBBDO..', '..OOOOOOOOOOO...', '...OBBBBBBBBO...', '..OBBOOOOOOOOO..',
  '..OBBOGGGGGGGO..', '..OBBOGSSSSGYO..', '..ODBOGSSSSGYO..', '..ODDOGGGGGGGO..', '...OOOOOOOOOOO..'];
const LEGS = [['...OBBO..OBBO...', '..ODDO...ODDO...', '..OOOO...OOOO...'], ['..OBBO....OBBO..', '.ODDO......ODDO.', '.OOO........OOO.']];
const TOP = { // 로봇마다 다른 머리 장식
  sprout: ['...LL....LL.....', '...LBL..LBL.....', '....OBLLBO......', '......OO........'],
  flame: ['.......Y........', '......YLY.......', '.....YLLLY......', '......OLO.......'],
  dish: ['..O.......O.....', '..OLO...OLO.....', '...OLLLLLO......', '......OO........'],
  bolt: ['.......OO.......', '.....OYYO.......', '.......OYYO.....', '......OYO.......']};
const BOTS = [
  { top: 'sprout', B: '#3fbf5f', L: '#a5f08a', D: '#23814a', E: '#d9ff8a', bg: '#1d6b45', bg2: '#2a8f58' },
  { top: 'flame', B: '#ff7a2f', L: '#ffc46b', D: '#c24a16', E: '#ffe27a', bg: '#a83a18', bg2: '#d6541f' },
  { top: 'dish', B: '#3d9bff', L: '#a8dcff', D: '#2160b8', E: '#9ff3ff', bg: '#1b4c9c', bg2: '#2a6bd0' },
  { top: 'bolt', B: '#b45cff', L: '#e2b8ff', D: '#7430b8', E: '#ffd6ff', bg: '#5a2496', bg2: '#7d38c9' }];
const CUP = ['.OOOOOOOOOOOO...', '.OYYLLYYYYYDO...', 'OOYLLYYYYYYDOO..', 'O.OLYYYYYYDO.O..', 'O.OLYYYYYYDO.O..', 'OOOYYYYYYYDOOO..',
  '...OYYYYYDO.....', '....OYYYDO......', '.....OYDO.......', '.....OYDO.......', '....OYYYDO......', '...OOOOOOOO.....', '...OLYYYYDO.....', '...OOOOOOOO.....'];
function sprite(rows, c, px) {
  const pal = { O: '#0b1026', F: '#131b3d', G: '#e8ecf7', S: '#7fe0a0', Y: '#ffd23f', ...c };
  let s = '';
  rows.forEach((r, y) => { if (r.length !== 16) throw Error('row ' + r); [...r].forEach((ch, x) => { if (ch !== '.') s += `<rect x="${x}" y="${y}" width="1.02" height="1.02" fill="${pal[ch]}"/>`; }); });
  return `<svg width="${16 * px}" height="${rows.length * px}" viewBox="0 0 16 ${rows.length}" shape-rendering="crispEdges">${s}</svg>`;
}
const bot = (i, px, head) => sprite([...TOP[BOTS[i].top], ...(head ? BODY.slice(0, 8) : [...BODY, ...LEGS[i % 2]])], BOTS[i], px);
const cup = px => sprite(CUP, { Y: '#ffc928', L: '#fff3b0', D: '#d98a0b' }, px);
const css = `@import url('https://fonts.googleapis.com/css2?family=Bowlby+One&family=Pixelify+Sans:wght@600&display=block');
*{margin:0;box-sizing:border-box} body{background:#0b1026;color:#fff;font-family:'Bowlby One';overflow:hidden;position:relative}
.lane{position:absolute;overflow:hidden} .fig{position:absolute;filter:drop-shadow(0 .5em 0 #0005)} .fig svg{display:block}
.y{color:#ffd23f} .px{font-family:'Pixelify Sans';font-weight:600;font-variant-ligatures:none}`;
// 비스듬한 칸 5개 (로봇 4 + 트로피)
function lanes(x0, w, y, h, skew, last) {
  let s = '';
  for (let i = 0; i < 5; i++) {
    const b = BOTS[i] || { bg: '#c98a08', bg2: '#ffc21f' };
    const L = x0 + i * w, R = L + w, l = i === 0 ? L - 3000 : L, r = i === 4 ? R + 3000 : R + 1;
    s += `<div style="position:absolute;left:0;top:${y}px;width:100%;height:${h}px;background:linear-gradient(${b.bg2},${b.bg});clip-path:polygon(${l + skew}px 0,${r + skew}px 0,${r - skew}px 100%,${l - skew}px 100%)"></div>`;
  }
  return s;
}
const thumb = `<style>${css}body{width:1280px;height:720px}</style>${lanes(0, 256, 318, 402, 34)}
<div style="position:absolute;left:0;top:306px;width:100%;height:14px;background:#fff"></div>
<div style="position:absolute;left:40px;top:-6px;font-size:188px;line-height:1.12;white-space:nowrap"><span class="y">4 AIs</span> RACE</div>
<div style="position:absolute;left:46px;top:196px;font-size:76px;line-height:1.2;white-space:nowrap">TO BEAT POKÉMON FIRERED</div>
${[0, 1, 2, 3].map(i => `<div class="fig" style="left:${i * 256 + 26}px;top:${[372, 340, 384, 352][i]}px">${bot(i, 13)}</div>`).join('')}
<div class="fig" style="left:1046px;top:392px">${cup(14)}</div>`;
// 배너: 휴대폰에서도 보이는 가운데 1546x423 안에 글자와 캐릭터를 모두 넣는다 (507..2053, 508..932)
const banner = `<style>${css}body{width:2560px;height:1440px}</style>${lanes(1270, 156, 0, 1440, 60)}
<div style="position:absolute;inset:0;background:#0b1026;clip-path:polygon(0 0,1330px 0,1210px 100%,0 100%)"></div>
<div style="position:absolute;inset:0;background:#fff;clip-path:polygon(1318px 0,1332px 0,1212px 100%,1198px 100%)"></div>
<div style="position:absolute;left:530px;top:540px;font-size:106px;line-height:1.1;white-space:nowrap"><span class="y">4 AIs</span> RACE</div>
<div style="position:absolute;left:532px;top:668px;font-size:43px;line-height:1.3;white-space:nowrap">TO BEAT POKÉMON FIRERED</div>
<div class="px" style="position:absolute;left:534px;top:752px;font-size:42px;line-height:1.35;color:#b9c6f2;white-space:nowrap">Four games. Four AI players.<br>Who becomes Champion first?</div>
${[0, 1, 2, 3].map(i => `<div class="fig" style="left:${1284 + i * 156}px;top:${[640, 612, 650, 622][i]}px">${bot(i, 8)}</div>`).join('')}
<div class="fig" style="left:1906px;top:668px">${cup(8.5)}</div>`;
const avatar = `<style>${css}body{width:800px;height:800px}</style>
${[0, 1, 2, 3].map(i => `<div style="position:absolute;left:${(i % 2) * 400}px;top:${(i >> 1) * 400}px;width:400px;height:400px;background:${BOTS[i].bg2}"><div class="fig" style="left:${i % 2 ? 34 : 86}px;top:${i > 1 ? 44 : 140}px">${bot(i, 18, true)}</div></div>`).join('')}
<div style="position:absolute;left:392px;top:0;width:16px;height:800px;background:#0b1026"></div><div style="position:absolute;top:392px;left:0;height:16px;width:800px;background:#0b1026"></div>`;
(async () => {
  const b = await chromium.launch();
  for (const [name, html, w, h] of [['thumbnail', thumb, 1280, 720], ['channel_banner', banner, 2560, 1440], ['profile', avatar, 800, 800]]) {
    const p = await b.newPage({ viewport: { width: w, height: h } });
    await p.setContent(html, { waitUntil: 'networkidle' });
    const ok = await p.evaluate(async () => { await document.fonts.ready; return [...document.fonts].filter(f => f.status === 'loaded').map(f => f.family); });
    await p.screenshot({ path: path.join(__dirname, name + '.png') });
    console.log(name, ok);
  }
  await b.close();
})();
