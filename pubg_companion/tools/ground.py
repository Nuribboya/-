"""공식 지도 그림(maps/hi)에서 구조물과 길을 색으로 골라 ground.npz 에 4m 칸으로 저장한다. 지도 그림이 바뀔 때만 다시 만든다
칸 값: 0 트인 곳, 1 8m 안에 지붕이나 담 같은 구조물, 2 6m 안에 길이나 다리. hides.py 가 숨을 자리의 종류를 나눌 때 쓴다
사용: python3 ground.py   (필요: numpy scipy pillow)"""
import os,json,base64
import numpy as np
from PIL import Image
from scipy import ndimage as N
from multiprocessing import Pool
HERE=os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ROOF={'erangel':(140,28),'taego':(195,40),'miramar':(195,45),'rondo':(160,60),'deston':(200,20),'sanhok':(180,65),'karakin':(200,50)} # 지붕의 최소 밝기, 최소 빨강-파랑 차이. 문이 찍힌 자리의 색에서 정했다. 작은 오두막은 압축 때문에 색이 옅어져 아주 밝으면 20만 넘어도 받는다. 길은 회색이다
KM={'sanhok':4080,'karakin':2040}
def one(m):
    a=np.asarray(Image.open(f'{HERE}/maps/hi/{m}.webp').convert('RGB')).astype(np.int16);L=a.sum(2)//3;c=a[...,0]-a[...,2];px=KM.get(m,8160)/4096
    def big(q,n):lab,k=N.label(q,np.ones((3,3)));return (np.bincount(lab.ravel())>=n)[lab]&q
    g=np.frombuffer(base64.b64decode(json.load(open(f'{HERE}/data/{m}.json'))['g']),np.uint8).reshape(273,273);i=np.arange(4096)*273//4096;road=N.binary_dilation(g&64>0,np.ones((3,3)))[i][:,i]
    l,w=ROOF[m];s=big((L>=l)&(c>=w)|(L>=205)&(c>=20),max(2,round(8/px**2)));r=big((L>=140)&(c<w-6)&road,round(400/px**2));near=lambda q,d:N.distance_transform_edt(~q)*px<=d
    v=np.where(near(s,8),1,np.where(near(r,6),2,0)).astype(np.uint8);k=round(4/px);return m,v[k//2::k,k//2::k]
if __name__=='__main__':
    with Pool(4) as p:np.savez_compressed(HERE+'/tools/ground.npz',**dict(p.imap_unordered(one,ROOF)))
