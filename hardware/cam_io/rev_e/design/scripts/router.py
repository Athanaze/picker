"""Complete low-current nets around the hand-placed high-current and USB tracks."""
import subprocess,math,tempfile,collections,os
from sexp import find,findall
def route(B,X,Y,W,H,fanouts):
    obstacles=[];pads=collections.defaultdict(list)
    def rect(x,y,u,v,side=2,net='-',r=0):
        obstacles.append((net or '-',side,x,y,u,v,r,1))
    for ref,fp in B.fps.items():
        for pp,p in zip(fp['pads'],findall(fp['node'],'pad')):
            x=pp['x']-X;y=pp['y']-Y
            d,e=pp['size']
            if len(find(p,'at'))>3 and find(p,'at')[3]%180:d,e=e,d
            net=pp['net'];s=0 if p[2]=='smd' else 2
            if ref.startswith('H'):d=e=6.4 if int(ref[1:])<=4 else 2
            if p[3]=='circle':rect(x,y,x,y,s,net,d/2)
            else:rect(x-d/2,y-e/2,x+d/2,y+e/2,s,net)
            if ref=="U1" and pp["num"] in fanouts:x,y=fanouts[pp["num"]]
            if net:pads[net].append((ref,pp['num'],x,y))
    for item in B.items:
        if item[0]=='segment':
            a,b=[find(item,z)[1:] for z in ('start','end')]
            obstacles.append((find(item,'net')[1],int(find(item,'layer')[1]=='B.Cu'),a[0]-X,a[1]-Y,b[0]-X,b[1]-Y,find(item,'width')[1]/2,0))
        if item[0]=='via':
            a,b=find(item,'at')[1:]
            rect(a-X,b-Y,a-X,b-Y,2,find(item,'net')[1],.3)
    # Reserve both switch loops, rear USB return and input pours.
    rect(30.1,71.9,34.6,84.3,1)
    rect(51.9,19.2,57.1,32.4,0)
    for y in (24,58):
        rect(59.0,y-8.2,91.1,y+8.35,2)
    jobs=[]
    def job(n,one,two,width,order):
        cost=math.dist(one,two)
        jobs.append((order,cost,n,one,two,width))
    # Converter accessories tap output copper at the capacitor, not the FB return.
    for i,rail in enumerate(('/PAN7','/TILT7')):
        pos=(87.,24+34*i+9.6)
        pads[rail]=[('L'+str(i+1),'2',*pos)]+[r for r in pads[rail] if r[0].startswith('R') and int(r[0][1:]) not in (30,38)]
    # VIN, MODE, SS, feedback and decouplers are routed by hand.
    for net,rows in pads.items():
        if net.startswith(('/MODE','/SS','/USB','/CC','/GND','/JACK','/VIN','/FUSED','/GATE','/BST','/FB','/SW','/COIL','/VSW','/AUX','/OUT','unconnected')):continue
        if net.startswith('/PWR'):
            rows=[('tap','4',67,24+34*(int(net[-1])-1)+9.0) if p[0] in ('U3','U4') else p for p in rows]
        if net=='/VBUS':rows=[p for p in rows if p[0]!='J1']  # J1 to C2 is hand-routed
        nodes=[(x,y) for _,_,x,y in rows]
        if not nodes:continue
        visited=[0];remaining=set(range(1,len(rows)))
        while remaining:
            d,i,j=min((math.dist(nodes[i],nodes[j]),i,j) for i in visited for j in sorted(remaining))
            remaining.remove(j);visited.append(j)
            if net=='/+3V3' and {rows[i][0],rows[j][0]} & {'U1'} and {rows[i][0],rows[j][0]} & {'C4','C5'}:continue
            width=.27 if net in ('/+3V3','/VBUS') else .18
            priority=0 if net in ('/VBUS','/BOOT') else 1 if d<4 else 2 if net in ('/LED','/SENSE_N','/PAN','/REL1','/TILT','/REL2') else 3 if net.startswith('/LIM') else 4 if net=='/+3V3' else 5
            if net in ('/EXT5','/EXT8','/EXT7','/EXT6'):priority=2
            job(net,nodes[i],nodes[j],width,priority)
    jobs.sort()
    with tempfile.TemporaryDirectory() as td:
        exe=os.getenv('GRID',td+'/grid')
        if not os.path.isfile(exe):subprocess.run(['g++','-O3','-std=c++17','scripts/grid.cpp','-o',exe],check=True)
        lines=[str(len(obstacles))]+[' '.join(map(str,o)) for o in obstacles]+[' '.join(map(str,(n,*a,*b,w))) for _,_,n,a,b,w in jobs]
        paths=subprocess.check_output([exe],input='\n'.join(lines)+'\n',text=True).splitlines()
    for path,(_,_,n,a,b,w) in zip(paths,jobs,strict=True):
        if path=='-':raise RuntimeError(f'No path for {n} from {a} to {b}')
        fields=list(map(float,path.split()))
        pts=[(X+x,Y+y,int(l)) for x,y,l in zip(fields[1::3],fields[2::3],fields[3::3])]
        for (x,y,l),(u,v,k) in zip(pts,pts[1:]):
            if l!=k:B.via(n,u,v,.6,.3)
            else:B.track(n,[(x,y),(u,v)],fields[0],['F.Cu','B.Cu'][l])
    stitch(B,X,Y,W,H)

def stitch(B,X,Y,W,H):
    import shapely as sh
    from shapely.geometry import Point,LineString,Polygon,box
    from shapely.ops import unary_union
    grounds=[];avoid=[];holes=[];top=[]
    for ref,fp in B.fps.items():
        for pp,p in zip(fp['pads'],findall(fp['node'],'pad')):
            x=pp['x'];y=pp['y']
            d,e=pp['size']
            if len(find(p,'at'))>3 and find(p,'at')[3]%180:d,e=e,d
            if ref.startswith('H'):d=e=6.6 if int(ref[1:])<=4 else 2.1
            geo=box(x-d/2,y-e/2,x+d/2,y+e/2)
            avoid.append(geo.buffer(.53))  # 0.15 drill radius + 0.35 mask clearance + 0.03 margin
            if pp['net']=='/GND' and p[2]=='smd':grounds.append((x,y,ref))
            elif pp['net']!='/GND':top.append(geo.buffer(.3))
    for a in B.items:
        if a[0]=='via':holes.append(tuple(find(a,'at')[1:]))
        if a[0]=='segment' and find(a,'net')[1]!='/GND':
            g=LineString([find(a,i)[1:] for i in ['start','end']]).buffer(find(a,'width')[1]/2)
            avoid.append(g.buffer(.485))
            if find(a,'layer')[1]=='F.Cu':top.append(g.buffer(.3))
        if a[0]=='zone' and find(a,'net')[1]!='/GND':
            g=Polygon([i[1:] for i in findall(find(find(a,'polygon'),'pts'),'xy')])
            avoid.append(g.buffer(.485));top.append(g.buffer(.3))
    void=unary_union(avoid);sh.prepare(void)
    barrier=unary_union(top);sh.prepare(barrier)
    def put(x,y,r):
        if x<X+.9 or y<Y+.9 or x>X+W-.9 or y>Y+H-.9:return False
        if any(abs(x-X-72)<4.3 and 1<y-Y-j<8.4 for j in (24,58)):return False
        if sh.contains_xy(void,x,y):return False
        if any((u-x)**2+(v-y)**2<r*r for u,v in holes):return False
        holes.append((x,y));B.via('/GND',x,y,.6,.3);return True
    spiral=sorted([(i*.1,j*.1) for i in range(-26,27) for j in range(-26,27) if i*i+j*j<=26**2],key=lambda pt:(math.hypot(*pt),min(map(abs,pt))))
    for x,y,ref in grounds:
        if any(math.hypot(x-u,y-v)<1.36 for u,v in holes):continue
        for dx,dy in spiral:
            if abs(dx)+abs(dy)<.72:continue
            if sh.contains_xy(void,x+dx,y+dy):continue
            if barrier.intersects(LineString([(x,y),(x+dx,y+dy)])):continue
            if put(x+dx,y+dy,.85):break
    for i in range(2,W,8):
        for j in range(2,H,8):
            if not any(put(X+i+dx,Y+j+dy,4.25) for dx,dy in [(0,0),(1,0),(0,-1),(-1,0),(0,1)]):continue
