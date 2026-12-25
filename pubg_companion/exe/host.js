/* exe가 연 화면에서만 쓴다. 파일에서는 fetch가 막히므로 자료를 스크립트로 읽고, 바깥 링크는 새 창으로 연다 */
window.bgData={};
{const F=window.fetch;window.fetch=(u,o)=>/^data\/[a-z]+\.json$/.test(u)?new Promise((ok,no)=>{const s=document.createElement('script');s.src=u+'.js';s.onload=()=>{s.remove();ok({ok:true,json:async()=>bgData[u]})};s.onerror=()=>no(Error(u));document.head.append(s)}):F(u,o)}
document.addEventListener('DOMContentLoaded',()=>{const l=document.createElement('link');l.rel='icon';l.href='icon.png';document.head.append(l);for(const a of document.querySelectorAll('footer a')){a.target='_blank';a.rel='noopener'}});
