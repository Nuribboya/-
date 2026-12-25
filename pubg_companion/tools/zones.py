"""실제 경기에서 자기장 값을 잰다.
measure: z = [첫 원 반지름, 중심이 맵 끝에서 떨어진 최소 거리, 최소 땅 비율] (맵 폭 = 1), sh = 다음 원으로 갈 때 줄어드는 비율,
         패치로 자기장이 바뀐 주에는 2주 자료에 옛 값과 새 값이 섞이므로, 크기와 비율은 최근 1/4 경기로만 잰다
         gap = 흰 원이 뜬 뒤 자기장이 그 원까지 다 닫히는 시간(초). 그 순간 다음 흰 원이 뜬다. 일반전과 경쟁전이 다르면 짧은 쪽
         end = [끝까지 간 판 수, 마지막에 한가운데서 벗어난 최대 거리 m, 15m 이내 비율]
calibrate: 앱과 같은 방식으로 낸 다음 원 확률이 실제와 맞는지 비교
사용: python3 zones.py <fetch 폴더>"""
import sys,json,glob,base64
import numpy as np
from crowd import MAP,HERE
n=273;I=np.arange(40);A=I*2.39996;Q=np.sqrt((I+.5)/40)
def games(folder,m):return [x for f in sorted(glob.glob(f'{folder}/b_{MAP[m][0]}_*.npz')) for x in json.loads(str(np.load(f)['meta']))]
def rings(x,w):
    q=[]
    for _,a,b,r,_ in x['z']:
        r/=w*100
        if not q or r<q[-1][2]*.95:q.append((a/w/100,b/w/100,r))
    return q
def gaps(new,L):
    G={}
    for q,x in [(0,x) for x in new]+[(1,x) for x in L]:
        T=[]
        for t,_,_,r,_ in x['z']:
            if not T or r<T[-1][1]*.95:T.append((t,r))
        for i,(a,b) in enumerate(zip(T,T[1:])):G.setdefault((i,x['type'],q),[]).append(b[0]-a[0])
    o=[]
    for i in range(8):
        v=[np.median(next((g for q in(0,1) if len(g:=G.get((i,t,q),[]))>=20),[np.inf])) for t in('official','competitive')]
        if min(v)==np.inf:break
        o.append(int(round(min(v),-1)))
    return o
def ground(m):return (np.frombuffer(base64.b64decode(json.load(open(f'{HERE}/data/{m}.json'))['g']),np.uint8).reshape(n,n)&128)==0
def share(land,x,y,R):
    """원 안의 땅 비율"""
    X=((x[:,None]+R*Q*np.cos(A))*n).astype(int);Y=((y[:,None]+R*Q*np.sin(A))*n).astype(int);ok=(X>=0)&(Y>=0)&(X<n)&(Y<n);return (land[Y.clip(0,n-1),X.clip(0,n-1)]&ok).mean(1)
def measure(folder,m):
    w=MAP[m][1];g=sorted(games(folder,m),key=lambda x:x['at']);gap=gaps(g[-max(60,len(g)//4):],g);C=[q for q in (rings(x,w) for x in g) if q];new=C[-max(60,len(C)//4):];land=ground(m);R=float(np.median([q[0][2] for q in new]));sh=[]
    for j in range(7):
        v=[q[j+1][2]/q[j][2] for q in new if len(q)>j+1]
        if len(v)<=5:break
        sh.append(round(float(np.median(v)),3))
    e=np.array([np.hypot(q[8][0]-q[7][0],q[8][1]-q[7][1])*w for q in C if len(q)>8])
    g=(np.arange(40)+.5)/40;X,Y=np.meshgrid(g,g);s=land[(Y*n).astype(int),(X*n).astype(int)];X,Y=X[s],Y[s];c=np.array([q[0][:2] for q in C if abs(q[0][2]/R-1)<.03]);y=(np.hypot(X[:,None]-c[:,0],Y[:,None]-c[:,1])<R).mean(1);best=[]
    for mg in np.arange(.13,.26,.02):
        u=np.linspace(mg,1-mg,40);a,b=[v.ravel() for v in np.meshgrid(u,u)];f=share(land,a,b,R);D=np.hypot(X[:,None]-a,Y[:,None]-b)<R
        for t in np.arange(.3,.85,.05):
            v=f>=t
            if v.sum()<20:continue
            p=D[:,v].mean(1).clip(.005,.995);best.append((-(y*np.log(p)+(1-y)*np.log(1-p)).mean(),round(float(mg),2),round(float(t),2)))
    _,mg,t=min(best);return {'k':len(C),'z':[round(R,3),mg,t],'sh':sh,'gap':gap,'end':[len(e),round(float(e.max()),1),round(float((e<=15).mean()),4)] if len(e) else [0,0,1]}
def calibrate(folder,maps,cap=2000):
    rng=np.random.default_rng(3);G=[(m,x) for m in maps for x in games(folder,m)];rng.shuffle(G);L={m:ground(m) for m in maps};P=[];Y=[]
    for m,x in G[:cap]:
        q=rings(x,MAP[m][1])
        for a,b in list(zip(q,q[1:]))[:5]:
            if b[2]/a[2]<.1:continue
            u=a[2]*np.sqrt(rng.random(8));h=rng.random(8)*6.283;px=a[0]+u*np.cos(h);py=a[1]+u*np.sin(h);v=(a[2]-b[2])*np.sqrt(rng.random(300));h=rng.random(300)*6.283;cx=a[0]+v*np.cos(h);cy=a[1]+v*np.sin(h);s=share(L[m],cx,cy,b[2])>=.5
            if s.sum()<10:s[:]=True
            P+=list((np.hypot(px[:,None]-cx[s],py[:,None]-cy[s])<b[2]).mean(1));Y+=list(np.hypot(px-b[0],py-b[1])<b[2])
    P=np.array(P);Y=np.array(Y);return {'n':min(cap,len(G)),'p':[[c,int(round(100*Y[abs(P-c/100)<=.05].mean()))] for c in (30,70,90)]}
if __name__=='__main__':
    for m in MAP:
        if len(games(sys.argv[1],m))>=30:print(m,measure(sys.argv[1],m),flush=True)
    print(calibrate(sys.argv[1],[m for m in MAP if games(sys.argv[1],m)]))
