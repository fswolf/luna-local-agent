"""Put an edited bra mesh (bra-extension.json, exported from Blender) into a VRM,
replacing only the bra's vertex and index data: every other mesh, the spring
bones, expressions and materials are copied byte for byte. The original 325
vertices and their triangles must be unchanged; the new ones are added after them.

    python3 portrait/source/fixes/splice_bra.py [in.vrm] [out.vrm]
"""
import json, struct, numpy as np, sys
import os
HERE=os.path.dirname(os.path.abspath(__file__)); ROOT=os.path.join(HERE,'..','..')
SRC=sys.argv[1] if len(sys.argv)>1 else os.path.join(ROOT,'models','luna','human.vrm'); OUT=sys.argv[2] if len(sys.argv)>2 else SRC+'.fixed'
d=json.load(open(os.path.join(HERE,'bra-extension.json'), encoding='utf-8'))
f=open(SRC,'rb').read()
L=struct.unpack('<I',f[12:16])[0]; j=json.loads(f[20:20+L]); BL=struct.unpack('<I',f[20+L:24+L])[0]; B=f[28+L:28+L+BL]
def acc(i):
    a=j['accessors'][i]; v=j['bufferViews'][a['bufferView']]
    n={'SCALAR':1,'VEC2':2,'VEC3':3,'VEC4':4}[a['type']]; dt={5126:np.float32,5123:np.uint16,5125:np.uint32,5121:np.uint8}[a['componentType']]
    return np.frombuffer(B,dt,count=a['count']*n,offset=v.get('byteOffset',0)+a.get('byteOffset',0)).reshape(a['count'],n)
names=[n.get('name') for n in j['nodes']]
bra_node=[n for n in j['nodes'] if n.get('mesh')==3][0]; skin=j['skins'][bra_node['skin']]
p=j['meshes'][3]['primitives'][0]
n0=d['n_orig']
assert j['accessors'][p['attributes']['POSITION']]['count']==n0, 'this model already has the edited bra (or a different one)'; V=d['verts']; N=len(V)
pos0=acc(p['attributes']['POSITION']); nrm0=acc(p['attributes']['NORMAL']); uv0=acc(p['attributes']['TEXCOORD_0'])
jn0=acc(p['attributes']['JOINTS_0']); w0=acc(p['attributes']['WEIGHTS_0']); idx0=acc(p['indices']).reshape(-1,3)
bl=np.array([v['co'] for v in V],np.float64)
pos=np.stack([bl[:,0],bl[:,2],-bl[:,1]],1).astype(np.float32); pos[:n0]=pos0
uv=np.array([[v['uv'][0],1-v['uv'][1]] for v in V],np.float32); uv[:n0]=uv0
nrm=np.zeros((N,3),np.float32); nrm[:n0]=nrm0
for i in range(n0,N):
    bn=V[i]['n']; nrm[i]=(bn[0],bn[2],-bn[1])
jn=np.zeros((N,4),np.uint8); wt=np.zeros((N,4),np.float32); jn[:n0]=jn0; wt[:n0]=w0
joints=list(skin['joints']); added=[]
for i in range(n0,N):
    ws=sorted(V[i]['w'].items(), key=lambda kv:-kv[1])[:4]; tot=sum(w for _,w in ws)
    for k,(name,w) in enumerate(ws):
        node=names.index(name)
        if node not in joints: joints.append(node); added.append(name)
        jn[i,k]=joints.index(node); wt[i,k]=w/tot
assert not added, f"new joints needed: {added}"
# triangles: the original index buffer as it is, then the new faces
new=[t for t in d['tris'] if max(t)>=n0]
assert set(tuple(sorted(t)) for t in d['tris'] if max(t)<n0)==set(tuple(sorted(t)) for t in idx0.tolist()), 'original faces changed'
fixed=[]
for t in new:
    a,b,c=pos[t[0]],pos[t[1]],pos[t[2]]; fn=np.cross(b-a,c-a)
    assert np.dot(fn, nrm[t].sum(0))>0, ("a new triangle faces the wrong way", t)
    fixed.append(t)
idx=np.vstack([idx0,np.array(fixed)]).astype(np.uint16)
print('verts',n0,'->',N,'tris',len(idx0),'->',len(idx),'flipped',sum(1 for a,b in zip(new,fixed) if a!=b))
repl={p['attributes']['POSITION']:pos, p['attributes']['NORMAL']:nrm, p['attributes']['TEXCOORD_0']:uv,
      p['attributes']['JOINTS_0']:jn, p['attributes']['WEIGHTS_0']:wt, p['indices']:idx.reshape(-1)}
# every bufferView those accessors use must be theirs alone
use={}
for ai,a in enumerate(j['accessors']):
    if 'bufferView' in a: use.setdefault(a['bufferView'],[]).append(ai)
for ai in repl:
    bv=j['accessors'][ai]['bufferView']; assert use[bv]==[ai], (ai,use[bv])
    assert j['accessors'][ai].get('byteOffset',0)==0 and 'byteStride' not in j['bufferViews'][bv]
# rebuild the binary chunk view by view, in order
views=j['bufferViews']; order=sorted(range(len(views)), key=lambda i:views[i].get('byteOffset',0))
newdata={j['accessors'][ai]['bufferView']:arr.tobytes() for ai,arr in repl.items()}
out=bytearray()
for vi in order:
    v=views[vi]
    while len(out)%4: out+=b'\0'
    data=newdata.get(vi, B[v.get('byteOffset',0):v.get('byteOffset',0)+v['byteLength']])
    v['byteOffset']=len(out); v['byteLength']=len(data); out+=data
while len(out)%4: out+=b'\0'
for ai,arr in repl.items():
    a=j['accessors'][ai]; a['count']=len(arr) if arr.ndim==2 or ai!=p['indices'] else len(arr)
    if ai==p['indices']: a['count']=int(arr.size)
    else: a['count']=int(arr.shape[0])
    if 'min' in a or 'max' in a:
        if arr.ndim==1: a['min']=[int(arr.min())]; a['max']=[int(arr.max())]
        else: a['min']=[float(x) for x in arr.min(0)]; a['max']=[float(x) for x in arr.max(0)]
j['buffers'][0]['byteLength']=len(out)
js=json.dumps(j,separators=(',',':')).encode()
while len(js)%4: js+=b' '
glb=struct.pack('<III',0x46546C67,2,12+8+len(js)+8+len(out))+struct.pack('<II',len(js),0x4E4F534A)+js+struct.pack('<II',len(out),0x004E4942)+bytes(out)
open(OUT,'wb').write(glb); print('wrote',len(glb),'bytes (was',len(f),')')
