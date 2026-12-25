/* 화면 점검: 맵 7개를 열어 오류, 빈 숫자, 화면 넘침을 보고 추천 자리를 뽑는다. 이어서 비행기 경로부터 8번째 원까지 눌러 본다.
   사용: node check.js <앱 폴더>  → JSON {errors, picks, names}. 오류가 있으면 종료 코드 1 */
const http = require('http'), fs = require('fs'), path = require('path'), { chromium } = require('playwright');
const root = path.resolve(process.argv[2]), type = { '.html': 'text/html; charset=utf-8', '.json': 'application/json', '.jpg': 'image/jpeg' };
const server = http.createServer((q, r) => {
  const f = path.join(root, decodeURIComponent(q.url.split('?')[0]).replace(/\/$/, '/index.html'));
  if (!f.startsWith(root + path.sep) || !fs.existsSync(f)) { r.writeHead(404); return r.end(); }
  r.writeHead(200, { 'Content-Type': type[path.extname(f)] || 'application/octet-stream' }); fs.createReadStream(f).pipe(r);
});
const errors = [], picks = {}, names = {}, bad = (m, t) => errors.push(`${m}: ${t}`);
async function open(browser, url, m) {
  const p = await browser.newPage({ viewport: { width: 1366, height: 900 } });
  p.on('pageerror', e => bad(m, e.message));
  p.on('response', r => { if (r.url().startsWith(url) && r.status() >= 400 && !r.url().endsWith('favicon.ico')) bad(m, `${r.status()} ${r.url().slice(url.length)}`); });
  await p.addInitScript(m => localStorage.setItem('bg-zone', JSON.stringify({ map: m })), m);
  await p.goto(url); await p.waitForSelector('.pin', { timeout: 20000 }); await p.waitForSelector('#val td', { state: 'attached', timeout: 10000 }); await p.waitForTimeout(200);
  return p;
}
async function map(browser, url, m) {
  const p = await open(browser, url, m);
  picks[m] = await p.$$eval('.pin', a => a.map(e => [parseFloat(e.style.left), parseFloat(e.style.top)]));
  names[m] = (await p.$$eval('#list li span', a => a.map(e => e.innerText.split('\n')[0])));
  if (picks[m].length < 5) bad(m, `추천이 ${picks[m].length}곳뿐`);
  await p.click('summary');
  const t = await p.innerText('main'), odd = t.match(/undefined|NaN|Infinity|null|\[object/);
  if (odd) bad(m, `이상한 글자 ${odd[0]}`);
  if (await p.$$eval('[data-f]', a => a.some(e => !/\d/.test(e.textContent)))) bad(m, '설명에 빈 숫자');
  if (!await p.$eval('#img', e => e.complete && e.naturalWidth > 0)) bad(m, '지도 그림이 안 뜸');
  for (const w of [360, 390, 768]) { await p.setViewportSize({ width: w, height: 800 }); await p.waitForTimeout(60); const s = await p.evaluate(() => document.documentElement.scrollWidth); if (s > w) bad(m, `${w}px 화면에서 ${s}px로 넘침`); }
  await p.close();
}
async function play(browser, url) {
  const m = '눌러 보기', p = await open(browser, url, 'erangel');
  const drag = async (tool, a, b) => { await p.click(`[data-t=${tool}]`); await p.evaluate(() => scrollTo(0, 0)); const q = await p.locator('#map').boundingBox(), at = v => [q.x + q.width * v[0] / 100, q.y + q.height * v[1] / 100]; await p.mouse.move(...at(a)); if (b) { await p.mouse.down(); await p.mouse.move(...at(b), { steps: 4 }); await p.mouse.up(); } else await p.mouse.click(...at(a)); await p.waitForTimeout(150); };
  await drag('line', [5, 30], [80, 60]); if (!await p.$('.pin')) bad(m, '비행기 경로를 그은 뒤 추천이 없음');
  await p.click('#s1'); let r = 23.5; await drag('ring', [45, 45], [45 + r, 45]);
  const q = await p.locator('#map').boundingBox(); await p.mouse.click(q.x + q.width * .35, q.y + q.height * .5); await p.waitForTimeout(200);
  if (!await p.$('#svg polyline')) bad(m, '걸어갈 길이 안 그려짐');
  if (!/다음 원 \d+%/.test(await p.innerText('#fcast'))) bad(m, '다음 원 확률이 안 나옴');
  for (let i = 0; i < 7; i++) { r *= .6; await drag('ring', [45, 45], [45 + Math.max(r, 1.6), 45]); }
  await p.click('#views [data-v=last]'); await p.waitForTimeout(100);
  if (!await p.$('.pin')) bad(m, '작은 원에서 추천이 없음');
  await p.click('[data-t=noring]'); await p.waitForTimeout(150); if (!/첫 원/.test(await p.innerText('#views'))) bad(m, '새 판 시작이 안 됨');
  await p.close();
}
server.listen(0, async () => {
  const url = `http://127.0.0.1:${server.address().port}/`, browser = await chromium.launch(), safe = (m, f) => f.catch(e => bad(m, e.message.split('\n')[0]));
  await Promise.all(['erangel', 'miramar', 'taego', 'rondo', 'sanhok', 'deston', 'karakin'].map(m => safe(m, map(browser, url, m))));
  await safe('눌러 보기', play(browser, url));
  await browser.close(); server.close(); console.log(JSON.stringify({ errors, picks, names })); process.exitCode = errors.length ? 1 : 0;
});
