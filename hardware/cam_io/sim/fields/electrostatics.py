"""Quasi-TEM capacitance matrix on a nonuniform 2-D triangular mesh. Units mm."""
import numpy as np
from scipy.sparse import coo_matrix
from scipy.sparse.linalg import spsolve

C0, EPS = 299792458, 8.8541878128e-12


def axis(edges, h):
    # Aligned to every material boundary. Geometric expansion away from edges.
    grid = np.unique(edges)
    result = [grid[0]]
    for a, b in zip(grid[:-1], grid[1:]):
        n = max(1, int(np.ceil(np.log1p((b-a)*0.18/h/2) / np.log1p(0.18))))
        step = 1.18**np.minimum(np.arange(n*2), np.arange(n*2)[::-1])
        if b-a < 1.5*h:
            step = np.ones(1)
        result.extend(a + (b-a)*np.cumsum(step)/step.sum())
        result[-1] = b
    return np.array(result)


def solve(x, y, dielectric, label):
    """Conductor nodes labelled 0 (reference), 1 (+), 2 (-), free nodes -1."""
    dx = np.diff(x)[None,:]
    dy = np.diff(y)[:,None]
    assert min(dx.min(),dy.min()) > 0
    # Two linear right triangles per cell. The diagonal edge has zero weight.
    horizontal = dielectric*dy/(2*dx)
    vertical = dielectric*dx/(2*dy)
    v = np.arange(label.size).reshape(label.shape)
    i = np.r_[v[:-1,:-1].ravel(),v[1:,:-1].ravel(),v[:-1,:-1].ravel(),v[:-1,1:].ravel()]
    j = np.r_[v[:-1,1:].ravel(),v[1:,1:].ravel(),v[1:,:-1].ravel(),v[1:,1:].ravel()]
    w = np.r_[horizontal.ravel(),horizontal.ravel(),vertical.ravel(),vertical.ravel()]
    K = coo_matrix((np.r_[w,w,-w,-w],(np.r_[i,j,i,j],np.r_[i,j,j,i]))).tocsr()
    free = label.ravel()<0
    u = (label.ravel()[:,None] == np.array([1,2])).astype(float)
    u[free] = spsolve(K[free][:,free], -(K @ u)[free])
    matrix = EPS * u.T @ (K @ u)
    return matrix, ((u[:,0]-u[:,1])/2).reshape(label.shape)


def strip(top, bottom, h=.01, core=1.51, copper=.035, mask=.010, gap_mask=.030,
          er=4.5, boundary=6., field=False):
    """Each layer contains transverse intervals (left, right, label)."""
    x = axis([round(p,5) for a,b,i in top+bottom for p in (a,b)
              if -boundary < p < boundary] + [-boundary,boundary], h)
    y = axis([-(boundary+core), -core-copper-mask, -core-copper, -core,
              0., gap_mask, copper, copper+mask, boundary], h)
    X,Y = np.meshgrid(x,y)
    label = np.full(X.shape,-1)
    label[:,[0,-1]] = label[[0,-1],:] = 0
    xmid,ymid = (x[:-1]+x[1:])[None,:]/2, (y[:-1]+y[1:])[:,None]/2
    medium = np.ones((len(y)-1,len(x)-1))
    medium[(ymid[:,0]>-core)&(ymid[:,0]<0),:] = er
    medium[(ymid[:,0]>=0)&(ymid[:,0]<gap_mask),:] = 3.8
    medium[(ymid[:,0]<-core)&(ymid[:,0]>-core-copper-mask),:] = 3.8
    for layer,base in ((top,0.),(bottom,-core-copper)):
        for a,b,k in layer:
            a,b = round(a,5),round(b,5)
            where = (X>=a)&(X<=b)&(Y>=base-1e-9)&(Y<=base+copper+1e-9)
            label[where] = k
            if layer is top:
                medium[(xmid>a)&(xmid<b)&(ymid>0)&(ymid<copper+mask)] = 3.8
    C,u = solve(x,y,medium,label)
    Cv,_ = solve(x,y,np.ones_like(medium),label)
    excitation = np.array([.5,-.5])
    cd,cv = [excitation @ mat @ excitation for mat in (C,Cv)]
    assert C[0,1]<0 and np.all(np.linalg.eigvalsh(C)>0)
    assert np.allclose(C,C.T,atol=1e-18)
    result = dict(nodes=label.size, Z=1/(C0*np.sqrt(cd*cv)), er_eff=cd/cv,
                  ps_mm=1e9*np.sqrt(cd/cv)/C0, cd=cd*1e12, cm=-C[0,1]*1e12,
                  coupling=-C[0,1]/np.sqrt(C[0,0]*C[1,1]),
                  imbalance=2*abs(C[0,0]-C[1,1])/(C[0,0]+C[1,1]))
    if field:
        return result,(X,Y,u,label,medium)
    return result


def uniform(width=.28, gap=.17, clearance=.17,**kwargs):
    l,r = gap/2,gap/2+width
    return strip([(-20,-r-clearance,0),(-r,-l,1),(l,r,2),(r+clearance,20,0)],
                 [(-20,20,0)], **kwargs)
