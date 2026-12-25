"""fetch.py 결과에서 맵별 자기장 값을 다시 잰다. 출력값을 index.html 의 M 에 있는 z, sh 와 비교한다.
z = [첫 원 반지름, 중심이 맵 끝에서 떨어진 최소 거리, 최소 땅 비율] (맵 폭 = 1), sh = 원이 줄어드는 비율
사용: python3 zones.py <fetch 폴더>"""
import sys,json,glob,base64
import numpy as np
from crowd import MAP,HERE
n=273;i=np.arange(40);A=i*2.39996;Q=np.sqrt((i+.5)/40);T=np.arange(.3,.85,.05);k=40
M=[x for f in sorted(glob.glob(sys.argv[1]+'/b_*.npz')) for x in json.loads(str(np.load(f)['meta']))]
for m,(name,w) in MAP.items():
    C=[]
    for x in M:
        if x['map']!=name:continue
        q=[]
        for _,a,b,r,_ in x['z']:
            r/=w*100
            if not q or r<q[-1][2]*.95:q.append((a/w/100,b/w/100,r))
        if q:C.append(q)
    if len(C)<30:print(m,len(C),'판, 자료 부족');continue
    R=float(np.median([q[0][2] for q in C]));sh=[round(float(np.median([q[j+1][2]/q[j][2] for q in C if len(q)>j+1])),3) for j in range(7) if sum(len(q)>j+1 for q in C)>5]
    land=(np.frombuffer(base64.b64decode(json.load(open(f'{HERE}/data/{m}.json'))['g']),np.uint8).reshape(n,n)&128)==0
    g=(np.arange(k)+.5)/k;X,Y=np.meshgrid(g,g);s=land[(Y*n).astype(int),(X*n).astype(int)];X,Y=X[s],Y[s];c=np.array([q[0][:2] for q in C]);real=np.hypot(X[:,None]-c[:,0],Y[:,None]-c[:,1])<R;y=real.mean(1);best=[]
    for mg in np.arange(.13,.26,.02):
        u=np.linspace(mg,1-mg,40);a,b=[v.ravel() for v in np.meshgrid(u,u)];px=((a[:,None]+R*Q*np.cos(A))*n).astype(int);py=((b[:,None]+R*Q*np.sin(A))*n).astype(int);ok=(px>=0)&(py>=0)&(px<n)&(py<n);f=(land[py.clip(0,n-1),px.clip(0,n-1)]&ok).mean(1);D=np.hypot(X[:,None]-a,Y[:,None]-b)<R
        for t in T:
            v=f>=t
            if v.sum()<20:continue
            p=D[:,v].mean(1).clip(.005,.995);best.append((-(y*np.log(p)+(1-y)*np.log(1-p)).mean(),round(float(mg),2),round(float(t),2)))
    l,mg,t=min(best);print(f'{m} {len(C)}판 z:[{R:.3f},{mg},{t}] sh:{sh} (제일 높은 곳 {y.max():.0%})',flush=True)
