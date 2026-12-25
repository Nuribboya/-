"""앱 자료를 최근 2주 경기로 갱신한다. 이상이 있으면 data/ 를 건드리지 않고 이유를 보여 준 뒤 종료 코드 1로 끝난다.
순서: 경기 받기 -> 자기장 값 재기 -> 추천과 숨을 자리 채점(마지막 25%, 처음 25%) -> 전체 자료로 계산 -> 화면 점검 -> data/ 교체
20분쯤 걸린다. 끊기면 같은 명령으로 이어서 한다. 작업 폴더는 갱신할 때마다 새로 쓴다.
사용: python3 tools/refresh.py <작업 폴더>   (필요: numpy scipy orjson, node + playwright, PUBG API 키)"""
import sys,os,json,glob,shutil,subprocess,base64
from collections import Counter
from datetime import datetime,timedelta,timezone
from multiprocessing import Pool
import numpy as np
import fetch,crowd,zones,hides
from crowd import MAP,HERE
W=os.path.abspath(sys.argv[1]);RAW=W+'/raw';DATA=HERE+'/data'
FOLD={'A':(0,.75,.75,1),'B':(.25,1,0,.25)} # 추천을 만드는 구간, 채점하는 구간
KM8=[m for m in MAP if MAP[m][1]==8160]
load=lambda f:json.load(open(f))
def dump(v,f):json.dump(v,open(f+'.tmp','w'));os.replace(f+'.tmp',f)
def site(name,meta):
    """앱을 복사해 둔 시험용 폴더"""
    d=f'{W}/{name}'
    if not os.path.exists(d+'/ready'):
        shutil.rmtree(d,ignore_errors=True);os.makedirs(d)
        for f in('maps','data'):shutil.copytree(f'{HERE}/{f}',f'{d}/{f}')
        dump(meta,d+'/data/meta.json');open(d+'/ready','w').close()
    shutil.copy(HERE+'/index.html',d);return d
def train(t):
    m,a,b,d,zone=t
    if not os.path.exists(f'{d}/ok_{m}'):
        crowd.main(RAW,m,a,b,d+'/data');dump(load(f'{d}/data/{m}.json')|zone,f'{d}/data/{m}.json');hides.main(RAW,m,a,b,d+'/data');open(f'{d}/ok_{m}','w').close()
def grade(t):
    """추천 자리 주변 인원과 생존 비율을, 추천을 만들 때 쓰지 않은 경기로 잰다"""
    m,a,b,d,picks=t;n=crowd.n;w=MAP[m][1];j=load(f'{d}/data/{m}.json');by=lambda k:np.frombuffer(base64.b64decode(j[k]),np.uint8)
    L=sorted(crowd.data(RAW,m),key=lambda x:x[0]['at']);L=L[int(len(L)*a):int(len(L)*b)];D=crowd.disc(200,w);U=np.zeros((n,n));l=[]
    for x,p in L:U+=crowd.near(p,w,75,600,D);l+=crowd.landed(x,p)
    U/=len(L);l=np.array(l,float);ok=(l[:,2]<0)|(l[:,2]>j['t']*60);X=(l[:,0]*n//w).astype(int).clip(0,n-1);Y=(l[:,1]*n//w).astype(int).clip(0,n-1)
    P=np.array(picks)/100;by_pick=(np.hypot(l[:,0][:,None]-P[:,0]*w,l[:,1][:,None]-P[:,1]*w)<300).any(1);c=int(by_pick.sum())
    land=np.pad((by('g').reshape(273,273)&128)==0,((0,1),(0,1)),'edge').reshape(n,2,n,2).mean((1,3))>.5;rank=lambda v:np.argsort(np.argsort(v[land]))
    return m,{'games':len(L),'near':float(U[(P[:,1]*n).astype(int),(P[:,0]*n).astype(int)].mean()),'land':float(U[Y,X].mean()),'corr':float(np.corrcoef(rank(by('e').reshape(n,n).astype(float)),rank(U))[0,1]),
        'val':[round(100*float(ok[by_pick].mean())) if c>=20 else None,round(100*float(ok.mean())),c],'hide':hides.test(m,j,*hides.data(RAW,m,a,b))}
def look(d,*quick):
    r=subprocess.run(['node',HERE+'/tools/check.js',d,*quick],capture_output=True,text=True,timeout=300)
    try:return json.loads(r.stdout.strip().split('\n')[-1])
    except Exception:return {'errors':['점검을 실행하지 못함: '+(r.stderr or r.stdout)[-300:]],'picks':{},'names':{}}
def rotation(rot):
    """AS 서버 일반전에 실제로 나온 맵과 앱의 이번 주 맵 일정 비교"""
    G=[(x['at'],x['map']) for f in glob.glob(RAW+'/b_*.npz') for x in json.loads(str(np.load(f)['meta'])) if x.get('reg')=='as' and x['type']=='official'];key={v[0]:k for k,v in MAP.items()};out=[]
    for a,b,maps in rot:
        c=Counter(key.get(m,m) for t,m in G if a[:16]<=t[:16]<b[:16]);n=sum(c.values())
        if n>=100:
            seen={m for m,k in c.items() if k>=.01*n and m in MAP};want=set(maps.split(','));out.append(f"{a[:10]}~{b[:10]} 실제 {dict(c.most_common())} -> "+('일정과 같음' if seen==want else f'일정과 다름: 일정에만 {sorted(want-seen)}, 실제에만 {sorted(seen-want)}'))
    return out
def main():
    now=datetime.now(timezone.utc);bad=[];note=[];old={m:load(f'{DATA}/{m}.json') for m in MAP};meta=load(DATA+'/meta.json');rot=[r for r in meta.get('rot',[]) if r[1][:10]>=(now-timedelta(days=14)).strftime('%Y-%m-%d')]
    fetch.main(RAW);k={m:len(zones.games(RAW,m)) for m in MAP};use=[]
    for m in MAP:
        age=(now.date()-datetime.fromisoformat(old[m]['d'][1]).date()).days
        if k[m]>=200 and(k[m]>=.6*old[m]['k'] or age>42):use.append(m)
        else:note.append(f"{m}: 새 경기가 {k[m]}판뿐이라 예전 자료({old[m]['d'][0]}~{old[m]['d'][1]}, {old[m]['k']}판)를 그대로 둠")
    if sum(k.values())<2000 or 'erangel' not in use:bad.append(f'받은 경기가 너무 적음: {k}')
    if bad:return finish(bad,note,{})
    Z={};end=[]
    with Pool(4) as p:ms=p.starmap(zones.measure,[(RAW,m) for m in use],1)
    for m,z in zip(use,ms):
        a,b=old[m]['z'],old[m]['sh'];sh=z['sh']+b[len(z['sh']):];same=abs(z['z'][0]-a[0])<=.004 and all(abs(x-y)<=.015 for x,y in zip(sh,b));og=old[m].get('gap',[]);gap=z['gap']+og[len(z['gap']):];Z[m]=({'z':a,'sh':b} if same else {'z':z['z'],'sh':sh})|{'gap':gap};end.append(z['end'])
        if og and any(abs(x-y)>10 for x,y in zip(gap,og)):note.append(f'{m}: 자기장이 닫히는 시간이 바뀜. {og} -> {gap}초')
        if not same:note.append(f"{m}: 자기장이 바뀜. 첫 원 {a[0]} -> {z['z'][0]}, 줄어드는 비율 {b} -> {sh}")
        if not .1<z['z'][0]<.6 or len(z['sh'])<4 or len(gap)!=8 or not all(20<v<900 for v in gap):bad.append(f'{m}: 자기장 값이 이상함 {z}')
    n=sum(e[0] for e in end);inside=sum(e[0]*e[2] for e in end)/max(1,n)
    if n>=100 and inside<.97:bad.append(f'마지막 원이 한가운데로 닫히지 않음({inside:.0%}). index.html 의 8번째 원 계산을 고쳐야 함')
    cal=zones.calibrate(RAW,use)
    if any(abs(p-a)>6 for p,a in cal['p']):bad.append(f'자기장 확률이 실제와 다름: {cal}')
    stub={'rot':rot,'n':1,'near':[0,0],'land':[0,0],'end':[1,1],'cal':{'n':1,'p':[[30,30]]},'val':{'erangel':[[1,1,1]]},'hide':[[1,1,1]]*2};dirs={f:site(f,stub) for f in('A','B','new')}
    with Pool(4) as p:p.map(train,[(m,*FOLD.get(f,(0,1))[:2],dirs[f],Z[m]) for m in use for f in dirs],1)
    before=look(DATA+'/..','picks');G={}
    for f in FOLD:
        s=look(dirs[f],'picks');bad+=[f'시험 {f} 화면: {e}' for e in s['errors']]
        if s['errors']:continue
        with Pool(4) as p:G[f]=dict(p.map(grade,[(m,*FOLD[f][2:],dirs[f],s['picks'][m]) for m in use],1))
    if len(G)<2:return finish(bad,note,{})
    val=meta.get('val',{})|{m:[G[f][m]['val'] for f in FOLD] for m in use};lift=[v[0]/v[1] for m in use if m!='karakin' for v in val[m] if v[0] is not None and v[2]>=50]
    for m in use:
        for f in FOLD:
            if G[f][m]['corr']<.8:bad.append(f"{m}: 한적함이 안 맞음(순위 상관 {G[f][m]['corr']:.2f})")
    hide=[[int(n),round(100*h/n),round(100*l/n)] for n,h,l in np.sum([G[f][m]['hide'] for f in FOLD for m in use],0).tolist()]
    if hide[0][1]>=hide[1][1] or hide[0][2]<hide[1][2]+3:bad.append(f'숨을 자리가 다른 곳보다 낫지 않음([인원, 맞은 %, 4분 생존 %] {hide})')
    if np.mean(lift)<1.03:bad.append(f'추천 자리 생존이 평균과 다르지 않음({np.mean(lift):.2f}배)')
    two=lambda q:[round(min(q),1),round(max(q),1)];g=[G[f][m] for f in FOLD for m in use if m in KM8]
    d=dirs['new'];J={m:load(f'{d}/data/{m}.json') for m in MAP};dump({'made':now.strftime('%Y-%m-%d'),'n':sum(j['k'] for j in J.values()),'near':two([x['near'] for x in g]),'land':two([x['land'] for x in g]),'end':[n,round(inside,4)],'cal':cal,'val':val,'hide':hide,'rot':rot},d+'/data/meta.json')
    after=look(d);bad+=[f'새 화면: {e}' for e in after['errors']]
    return finish(bad,note,{'use':use,'J':J,'old':old,'val':val,'G':G,'cal':cal,'end':[n,inside],'lift':float(np.mean(lift)),'hide':hide,'before':before['names'],'after':after['names'],'rot':rotation(rot),'until':rot[-1][1] if rot else '없음','dir':d})
def finish(bad,note,r):
    print('\n===== 결과 =====')
    if r:
        for m in MAP:
            j,o=r['J'][m],r['old'][m];print(f"{m}: {j['d'][0]}~{j['d'][1]} {j['k']}판(전 {o['k']}판), 추천 생존 {[v[0] for v in r['val'][m]]}% / 평균 {[v[1] for v in r['val'][m]]}%, {[v[2] for v in r['val'][m]]}명. 1순위 {(r['before'].get(m) or ['?'])[0]} -> {(r['after'].get(m) or ['?'])[0]}")
        print(f"추천 생존은 평균의 {r['lift']:.2f}배. 자기장 확률 {r['cal']}. 마지막 원 {r['end'][0]}판 중 {r['end'][1]:.1%}가 한가운데");print('숨을 자리:',{m:len(r['J'][m]['h'])*3//28 for m in MAP},'[인원, 맞은 %, 4분 생존 %] 아는 자리, 그 밖:',r['hide']);print('맵 일정:',*(r['rot'] or ['비교할 경기 없음']),sep='\n  ');print('  앱에 있는 일정의 끝:',r['until'])
    for x in note:print('참고:',x)
    if bad:
        for x in bad:print('문제:',x)
        print('=> 앱 자료를 바꾸지 않았습니다.');return 1
    for f in glob.glob(r['dir']+'/data/*.json'):shutil.copy(f,DATA)
    print('=> data/ 를 새 자료로 바꿨습니다.');return 0
if __name__=='__main__':sys.exit(main())
