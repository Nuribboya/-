"""extract.py 결과로 사람이 다닌 정도를 data/<map>.json 에 넣는다 (analyze.py 다음에 실행).
c: 붐비는 순위 0-255, v: 한 판 평균 200m 안을 지난 사람 수 x10, k: 판 수. 137x137 칸.
사용: python3 crowd.py t.json"""
import os,json,numpy as np,base64,re,sys
from scipy import ndimage as N
r=json.load(open(sys.argv[1]));D=os.path.dirname(os.path.dirname(os.path.abspath(__file__)))+'/';html=open(D+'index.html').read()
NM={'Baltic_Main':'erangel','Tiger_Main':'taego','Desert_Main':'miramar','Neon_Main':'rondo','Kiki_Main':'deston'};n=273
def box(f,k):return N.uniform_filter(N.uniform_filter(f.astype(float),2*k+1,mode='constant'),2*k+1,mode='constant')
def prior(m):
    g=np.frombuffer(base64.b64decode(json.load(open(D+f'data/{m}.json'))['g']),np.uint8).reshape(n,n)
    t=re.search(m+r":\{n:'[^']*',km:(\d+),p:P\('([^']*)'",html);km=int(t[1]);sc=(km/8)**.5;fall=.62*sc
    yy,xx=np.mgrid[:n,:n];X=(xx+.5)*100/n;Y=(yy+.5)*100/n;C=np.zeros((n,n))
    for p in t[2].split('|'):
        a=p.split(',');w=float(a[3]) if len(a)>3 else 1.2;q=np.hypot(X-float(a[1]),Y-float(a[2]))*km/100/fall;T=.25+.75*min(1,w/10)
        C+=np.where(q<5,T*1.6*np.exp(-q*.9),0)+np.where((w>=8)&(q*fall<1.1*sc),.6*T,0)
    return g,C+box(g>>4&3,8)*.9+box((g&64)>0,3)*1.2
def pct(C,land):
    v=np.sort(C[land]);return np.searchsorted(v,C)/len(v)
def dens(ms,t0=90,t1=1200,sig=5):
    H=np.zeros((n,n))
    for x in ms:
        s=set()
        for a,px,py,el in x['pos']:
            if t0<=el<=t1:s.add((a,min(n-1,int(py/8160*n)),min(n-1,int(px/8160*n))))
        for a,j,i in s:
            if 0<=j<n and 0<=i<n:H[j,i]+=1
    return N.gaussian_filter(H,sig)/max(1,len(ms)),H/max(1,len(ms))
for m in ['erangel','taego','miramar','rondo','deston','sanhok','karakin']:
    g,C=prior(m);land=(g&128)==0;P=pct(C,land);ms=[x for x in r if NM.get(x['map'])==m and 'airoyale' not in x['mid']];k=len(ms);w=.85 if k>15 else .35 if k else 0
    q=w*pct(dens(ms,sig=3)[0],land)+(1-w)*P if k else P
    q=pct(q,land);h=137;f=lambda a:np.pad(a,((0,1),(0,1)),'edge').reshape(h,2,h,2).mean((1,3))
    j=json.load(open(D+f'data/{m}.json'));j['c']=base64.b64encode((f(q)*255).round().astype(np.uint8).tobytes()).decode();j['k']=k;V=np.zeros((h,h))
    rr=.2/8.16*h;off=[(a,b) for a in range(-4,5) for b in range(-4,5) if a*a+b*b<=rr*rr]
    for x in ms:
        s=set()
        for a,px,py,el in x['pos']:
            if 90<=el<=1200:
                cx=int(px/8160*h);cy=int(py/8160*h)
                for u,v in off:s.add((a,cy+u,cx+v))
        for a,u,v in s:
            if 0<=u<h and 0<=v<h:V[u,v]+=1
    if k:j['v']=base64.b64encode(np.minimum(255,V/k*10).round().astype(np.uint8).tobytes()).decode();print(m,k,'200m 인원 분위',np.round(np.percentile((V/k)[f(land.astype(float))>.5],[5,25,50,75,95]),1))
    json.dump(j,open(D+f'data/{m}.json','w'))
