/* 화면 점검: 맵 7개를 열어 오류, 빈 숫자, 화면 넘침을 보고 추천 자리를 뽑는다. 이어서 준비 화면과 게임 중 화면에서 8번째 원까지 눌러 보고 맵 캡처를 붙여 넣어 본다.
   사용: node check.js <앱 폴더> [picks]  → JSON {errors, picks, names}. picks 를 붙이면 맵 7개만 보고 눌러 보기는 건너뛴다. 오류가 있으면 종료 코드 1
   폴더에 app.html 이 있으면 exe가 풀어 놓은 것이므로 서버 없이 파일로 연다. BROWSER=msedge 처럼 주면 그 브라우저로 본다 */
const http = require('http'), fs = require('fs'), path = require('path'), { pathToFileURL } = require('url'), { chromium } = require('playwright');
const root = path.resolve(process.argv[2]), type = { '.html': 'text/html; charset=utf-8', '.json': 'application/json', '.jpg': 'image/jpeg', '.webp': 'image/webp' };
const server = http.createServer((q, r) => {
  const f = path.join(root, decodeURIComponent(q.url.split('?')[0]).replace(/\/$/, '/index.html'));
  if (!f.startsWith(root + path.sep) || !fs.existsSync(f)) { r.writeHead(404); return r.end(); }
  r.writeHead(200, { 'Content-Type': type[path.extname(f)] || 'application/octet-stream' }); fs.createReadStream(f).pipe(r);
});
const errors = [], picks = {}, names = {}, bad = (m, t) => errors.push(`${m}: ${t}`);
async function open(browser, url, m, width = 1366, height = 900) {
  const p = await browser.newPage({ viewport: { width, height } });
  p.on('pageerror', e => bad(m, e.message));
  p.on('requestfailed', r => { if (r.url().startsWith('file:')) bad(m, '파일을 못 읽음: ' + r.url().split('/').pop()); });
  p.on('response', r => { if (r.url().startsWith(url) && r.status() >= 400 && !r.url().endsWith('favicon.ico')) bad(m, `${r.status()} ${r.url().slice(url.length)}`); });
  await p.addInitScript(m => localStorage.setItem('bg-zone', JSON.stringify({ map: m })), m);
  await p.goto(url); await p.waitForSelector(url.endsWith('#game') ? '.how' : '.pin', { timeout: 20000 }); await p.waitForSelector('body[data-meta]', { state: 'attached', timeout: 10000 }); await p.waitForTimeout(200);
  return p;
}
async function map(browser, url, m) {
  const p = await open(browser, url + '#find', m);
  picks[m] = await p.$$eval('.pin', a => a.map(e => [parseFloat(e.style.left), parseFloat(e.style.top)]));
  names[m] = (await p.$$eval('#list li span', a => a.map(e => e.innerText.split('\n')[0])));
  if (picks[m].length < 5) bad(m, `추천이 ${picks[m].length}곳뿐`);
  const dirs = await p.$$('#plan [data-d]'); if (!dirs.length) bad(m, '옮겨 숨을 자리가 없음');
  else { await dirs[0].click(); await p.waitForTimeout(150); if (!await p.$('.pin.to') || !await p.$('#pzoom') || !await p.$('#svg circle[fill="#fff"]')) bad(m, '옮겨 숨을 자리를 눌러도 안 나옴'); }
  const t = await p.innerText('main'), odd = t.match(/undefined|NaN|Infinity|null|\[object/);
  if (odd) bad(m, `이상한 글자 ${odd[0]}`);
  if (!await p.$eval('#img', e => e.complete && e.naturalWidth > 0)) bad(m, '지도 그림이 안 뜸');
  for (const w of [360, 390, 768]) { await p.setViewportSize({ width: w, height: 800 }); await p.waitForTimeout(60); const s = await p.evaluate(() => document.documentElement.scrollWidth); if (s > w) bad(m, `${w}px 화면에서 ${s}px로 넘침`); }
  await p.close();
}
async function play(browser, url) {
  const m = '눌러 보기', p = await open(browser, url + '#find', 'erangel');
  const drag = async (tool, a, b) => { await p.click(`[data-t=${tool}]`); await p.evaluate(() => scrollTo(0, 0)); const q = await p.locator('#map').boundingBox(), at = v => [q.x + q.width * v[0] / 100, q.y + q.height * v[1] / 100]; await p.mouse.move(...at(a)); if (b) { await p.mouse.down(); await p.mouse.move(...at(b), { steps: 4 }); await p.mouse.up(); } else await p.mouse.click(...at(a)); await p.waitForTimeout(150); };
  await drag('line', [5, 30], [80, 60]); if (!await p.$('.pin')) bad(m, '비행기 경로를 그은 뒤 추천이 없음');
  await p.click('#s1'); let r = 23.5; await drag('ring', [45, 45], [45 + r, 45]);
  const q = await p.locator('#map').boundingBox(); await p.mouse.click(q.x + q.width * .35, q.y + q.height * .5); await p.waitForTimeout(200);
  if (!await p.$('#svg polyline')) bad(m, '걸어갈 길이 안 그려짐');
  if (!/다음 원 \d+%/.test(await p.innerText('#fcast'))) bad(m, '다음 원 확률이 안 나옴');
  if (!/쪽 \d.*안 들킴/s.test(await p.innerText('#list li')) || !await p.$('#svg circle[fill="#fff"]')) bad(m, '근처 숨을 자리가 안 나옴');
  await p.click('#types [data-k=r]'); if ((await p.$$eval('#list small:first-of-type', a => a.map(e => e.textContent))).some(t => /건물|수풀/.test(t))) bad(m, '바위만 고르기가 안 됨'); await p.click('#types [data-k=all]');
  await p.click('#sort [data-o="1"]'); const far = (await p.$$eval('#list li span', a => a.map(e => e.textContent.match(/쪽 ([\d.]+)(km|m)/)))).map(v => v && v[1] * (v[2] === 'km' ? 1000 : 1)); if (far.length < 5 || far.some((v, i) => v == null || i && v < far[i - 1] * .6)) bad(m, `가까운 순이 이상함 ${far}`); await p.click('#sort [data-o="0"]');
  for (let i = 0; i < 7; i++) { r *= .6; await drag('ring', [45, 45], [45 + Math.max(r, 1.6), 45]); }
  await p.click('#views [data-v=last]'); await p.waitForTimeout(100);
  if (!await p.$('.pin')) bad(m, '작은 원에서 추천이 없음');
  await p.click('[data-t=noring]'); await p.waitForTimeout(150); if (!/첫 원/.test(await p.innerText('#views'))) bad(m, '새 판 시작이 안 됨');
  await p.close();
}
/* 게임 중 화면: 맵마다 다른 모니터 크기로 8번째 원까지 놓아 보고, 한 화면에 다 들어오는지 본다 */
async function game(browser, url, m, w, h) {
  const n = `${m} 게임 중 화면 ${w}x${h}`, p = await open(browser, url + '#game', m, w, h), text = s => p.innerText(s);
  const tap = async (x, y, x2, y2) => { const q = await p.locator('#map').boundingBox(), at = (a, b) => [q.x + q.width * a, q.y + q.height * b]; await p.mouse.move(...at(x, y)); await p.mouse.down(); if (x2) await p.mouse.move(...at(x2, y2), { steps: 4 }); await p.mouse.up(); await p.waitForTimeout(260); };
  const fit = async t => {
    const r = await p.evaluate(t => {
      const o = [], g = document.getElementById('game'), d = document.documentElement;
      if (d.scrollHeight > innerHeight || d.scrollWidth > innerWidth) o.push('페이지가 넘침');
      if (g.scrollHeight > g.clientHeight + 1) o.push(`오른쪽 칸이 ${g.scrollHeight - g.clientHeight}px 넘침`);
      for (const e of g.querySelectorAll('button,a,h2')) { const r = e.getBoundingClientRect(); if (r.width && (r.right > innerWidth + 1 || r.bottom > innerHeight + 1 || e.scrollWidth > e.clientWidth + 1)) o.push('잘림: ' + e.textContent.slice(0, 15)); }
      if (/undefined|NaN|Infinity|null|\[object/.test(g.innerText)) o.push('이상한 글자');
      if (t !== '처음' && !g.querySelector('#glist li')) o.push('추천이 없음'); return o;
    }, t); if (r.length) bad(n, `${t}: ${r.join(', ')}`);
  };
  await p.waitForFunction(() => { const i = document.getElementById('hi'); return !i.hidden && i.complete && i.naturalWidth > 0; }, null, { timeout: 20000 });
  await fit('처음');
  for (let i = 1; i <= 8; i++) {
    await p.click('#next'); await tap(.5 + .05 * Math.cos(i * 2), .5 + .05 * Math.sin(i * 2)); await fit(`${i}번째 원`);
    if (await text('#track [aria-pressed=true]') !== String(i)) bad(n, `${i}번째 원이 안 놓임`);
    if (i === 1) { await tap(.12, .5); await fit('내 위치'); if (!/쪽|그대로/.test(await text('#goal h2'))) bad(n, '갈 방향이 안 나옴'); if (!/안 들킴 \d+%/.test(await text('#glist'))) bad(n, '숨을 자리가 안 나옴'); await p.click('#gsort [data-o="1"]'); await fit('가까운 순'); await p.click('#gsort [data-o="0"]'); }
  }
  await p.click('#undo'); if (await text('#track [aria-pressed=true]') !== '7') bad(n, '되돌리기가 안 됨');
  await p.click('#fresh'); if (!/캡처 넣기/.test(await text('#track [aria-pressed=true]'))) bad(n, '새 판이 안 됨');
  /* 캡처 붙여 넣기: 이 맵에 첫 원과 내 표시를 그린 그림을 다른 맵이 켜진 상태에서 붙여 넣는다 */
  await p.click(`#gmaps [data-k=${m === 'erangel' ? 'taego' : 'erangel'}]`); await p.waitForTimeout(400);
  await p.evaluate(async m => {
    const i = new Image; i.src = (await (await fetch('data/pics.json')).json())[m]; await i.decode(); const r1 = (await (await fetch(`data/${m}.json`)).json()).z[0];
    const c = Object.assign(document.createElement('canvas'), { width: 1920, height: 1080 }), x = c.getContext('2d'), Q = 1080; x.drawImage(i, 420, 0, Q, Q);
    x.strokeStyle = '#fff'; x.lineWidth = 2; x.beginPath(); x.arc(420 + Q * .45, Q * .55, Q * r1, 0, 7); x.stroke();
    x.fillStyle = '#b9b414'; x.beginPath(); x.arc(420 + Q * .6, Q * .4, 9.5, 0, 7); x.fill(); x.fillStyle = '#fff'; x.fillRect(420 + Q * .6 - 1.5, Q * .4 - 6, 3, 12);
    const t = new DataTransfer; t.items.add(new File([await new Promise(r => c.toBlob(r))], 'a.png', { type: 'image/png' })); dispatchEvent(new ClipboardEvent('paste', { clipboardData: t, cancelable: true }));
  }, m);
  await p.waitForSelector('#glist li', { timeout: 20000 }); await p.waitForTimeout(400); await fit('캡처');
  const z = await p.evaluate(() => JSON.parse(localStorage.getItem('bg-zone'))), off = (a, x, y) => !a || Math.hypot(a[0] - x, a[1] - y) > .6;
  if (z.map !== m || z.ph !== 1 || off(z.ring, 45, 55) || off(z.me, 60, 40)) bad(n, `캡처를 잘못 읽음 ${z.map} ${z.ph} ${z.ring} ${z.me}`);
  await p.close();
}
server.listen(0, async () => {
  const app = path.join(root, 'app.html'), url = fs.existsSync(app) ? pathToFileURL(app).href : `http://127.0.0.1:${server.address().port}/`, browser = await chromium.launch({ channel: process.env.BROWSER }), safe = (m, f) => f.catch(e => bad(m, e.message.split('\n')[0]));
  await Promise.all(['erangel', 'miramar', 'taego', 'rondo', 'sanhok', 'deston', 'karakin'].map(m => safe(m, map(browser, url, m))));
  if (process.argv[3] !== 'picks') await Promise.all([safe('눌러 보기', play(browser, url)), ...[['erangel', 1920, 950], ['miramar', 1366, 650], ['taego', 1920, 1080], ['rondo', 2560, 1440], ['sanhok', 1080, 1920], ['deston', 1600, 780], ['karakin', 1280, 930]].map(a => safe(a[0] + ' 게임 중 화면', game(browser, url, ...a)))]);
  await browser.close(); server.close(); console.log(JSON.stringify({ errors, picks, names })); process.exitCode = errors.length ? 1 : 0;
});
