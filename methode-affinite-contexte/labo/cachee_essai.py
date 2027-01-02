"""Essai de la lampe cachée (E261) sur des sphères fabriquées : deux rugosités par sphère, même couleur, un motif peint. `z` doit séparer les deux moitiés.   python -m labo.cachee_essai <dossier> [poids.pt]"""
# deux sphères de deux matières chacune (rugosité 0,15 et 0,5, même couleur), 30 lampes lointaines : z doit séparer les moitiés, le témoin non
import sys,math,torch,torch.nn.functional as F; from pathlib import Path
D=Path(sys.argv[1]); g=torch.Generator().manual_seed(0); n=160
y,x=torch.meshgrid(torch.linspace(-1.05,1.05,n),torch.linspace(-1.05,1.05,n),indexing='ij'); r2=x*x+y*y; m=r2<1
N=torch.stack([x,y,-torch.sqrt((1-r2).clamp_min(0))])*m; V=torch.zeros(3,n,n); V[2]=-1
for o in range(6):
    (D/f'o{o}').mkdir(parents=True,exist_ok=True)
    for k in range(3):
        a=torch.rand(1,generator=g)*6.28; haut=(torch.cos(a)*x+torch.sin(a)*y)>0
        L=F.normalize(torch.randn(30,3,generator=g)*torch.tensor([.6,.6,0.])+torch.tensor([0,0,-1.]),dim=1); rug=torch.where(haut,0.12,0.45)
        l=L[:,:,None,None].expand(-1,-1,n,n); nl=(N[None]*l).sum(1); H=F.normalize(V[None]+l,dim=1); nh=(N[None]*H).sum(1).clamp(0,1)
        al=rug**2; d=al**2/(math.pi*((nh**2*(al**2-1)+1)**2)); c=0.1+0.5*torch.rand(3,generator=g)
        # même couleur des deux côtés, sauf un motif
        mot=torch.where(torch.sin(9*x+o)>0,1.0,0.6)
        J=(c[None,:,None,None]*mot*nl.clamp_min(0)[:,None]+(0.04*d*math.pi/4).clamp(max=20)[:,None]*(nl>0)[:,None])*m; J=(J*(1+.03*torch.randn(J.shape,generator=g))).clamp_min(0)
        torch.save({"J":J.half(),"ok":(nl>0.05)&m,"N":N.half(),"V":V.half(),"l":l.half().contiguous(),"m":m,"cadre":(0,n,0,n),"pose":k,"n":int(m.sum()),"haut":haut},D/f'o{o}'/f'{k:02d}.pt')
# jugement : aire « même moitié » dans z, sur deux sphères jamais apprises
if len(sys.argv) > 2:
    import numpy as np
    from labo import cachee as C
    from labo.jumeaux.juger import aire
    c=torch.load(sys.argv[2],map_location=C.DEV); net=C.Cachee(forme=c["forme"]).to(C.DEV).eval(); net.load_state_dict(c["net"]); R=[]
    with torch.no_grad():
        for o in ("o4","o5"):
            for k in range(3):
                v=torch.load(D/o/f"{k:02d}.pt"); z=C.decrire_vue(net,v).cpu(); m=v["m"]&(v["N"][2].float()<-.6); h=np.random.default_rng(k)
                A,B=(z[:,m&q].T[h.choice(int((m&q).sum()),400)] for q in (v["haut"],~v["haut"])); d=lambda a,b:-(a-b).pow(2).sum(1).numpy()
                R.append(aire(np.r_[d(A[:200],B[:200]),d(A[:200],A[200:]),d(B[:200],B[200:])],np.r_[np.zeros(200),np.ones(400)]))
    print("aire même matière dans z", np.round(R,3), round(float(np.mean(R)),3))
