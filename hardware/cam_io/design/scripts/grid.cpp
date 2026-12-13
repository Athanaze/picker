// Camera board signal escape helper. Integer A* on 0.1 mm centres, swept discs.
#include <bits/stdc++.h>
using namespace std;
constexpr int W=1001,N=W*W,M=N*2;
struct Obstacle { string net; int layer; double x,y,u,v,r; int kind; };
vector<Obstacle> obs;
unsigned char block[M],hole[N],track[M];
int dista[M],prevnode[M];
int pos(double x,double y,int l){return round(10*y)*W+round(10*x)+l*N;}
int X(int i){return i%W;}
int Y(int i){return i%N/W;}
int L(int i){return i/N;}
double sq(double a){return a*a;}
void stamp(Obstacle o,string net,double radius){
    auto [q,l,x,y,u,v,r,kind]=o;
    bool own=q==net;
    // Keep plugged via centres 0.15 + 0.35 + 0.015 mm from exposed pads.
    double limit=.17+r+radius,vlim=(kind?.515:.465)+r;
    int minx=max(0,(int)floor(10*(min(x,u)-vlim))),miny=max(0,(int)floor(10*(min(y,v)-vlim)));
    int maxx=min(W-1,(int)ceil(10*(max(x,u)+vlim))),maxy=min(W-1,(int)ceil(10*(max(y,v)+vlim)));
    for(int j=miny;j<=maxy;j++)for(int i=minx;i<=maxx;i++){
        int k=j*W+i;
        double a=.1*i,b=.1*j,ds;
        if(kind==0){
            double f=clamp(((a-x)*(u-x)+(b-y)*(v-y))/(1e-30+sq(u-x)+sq(v-y)),0.,1.);
            ds=sq(a-x-f*(u-x))+sq(b-y-f*(v-y));
        }else ds=sq(a-clamp(a,x,u))+sq(b-clamp(b,y,v));
        if(ds<=sq(vlim)&&(!own||kind))hole[k]=1;
        for(int e=0;e<2;e++)if(l==2||l==e){
            if(!own&&ds<=sq(limit))block[k+e*N]=1;
            if(own&&kind==0&&ds<1e-6)track[k+e*N]=1;
        }
    }
}
vector<int> astar(string net,int s,int goal,double w){
    memset(block,0,M);memset(hole,0,N);memset(track,0,M);
    for(auto &o:obs)stamp(o,net,w/2);
    fill(dista,dista+M,INT_MAX);dista[s]=0;prevnode[s]=-1;
    using Q=tuple<int,int,int>;
    priority_queue<Q,vector<Q>,greater<Q>> heap;
    heap.emplace(0,0,s);
    const int step[8]={1,-1,W,-W,1+W,1-W,W-1,-1-W};
    while(!heap.empty()){
        auto [f,c,i]=heap.top();heap.pop();
        if(c!=dista[i])continue;
        if(i==goal){
            vector<int> a;
            for(int j=i;j!=-1;j=prevnode[j])a.push_back(j);
            reverse(a.begin(),a.end());vector<int> path;
            for(unsigned j=0;j<a.size();j++)
                if(!j||j==a.size()-1||a[j+1]-a[j]!=a[j]-a[j-1])path.push_back(a[j]);
            return path;
        }
        for(int j=0;j<9;j++){
            int delta=j==8?(L(i)?-N:N):step[j],k=i+delta;
            if(j==8&&hole[i%N])continue;
            if(X(k)<8||X(k)>972||Y(k)<8||Y(k)>892||block[k])continue;
            int g=j==8?650:(j<4?10:14)+L(k)*2;
            if(j!=8&&prevnode[i]>=0&&i-prevnode[i]!=delta)g+=35;
            if(track[k]&&j!=8)g=4;
            int nx=g+c;
            if(nx>=dista[k])continue;
            int dx=abs(X(k)-X(goal)),dy=abs(Y(k)-Y(goal));
            int h=max(dx,dy)*10+min(dx,dy)*4+int(L(k)!=L(goal))*650;
            dista[k]=nx;prevnode[k]=i;heap.emplace(nx+h,nx,k);
        }
    }
    return {};
}
int main(){
    int n; cin>>n;
    while(n--){
        Obstacle o;cin>>o.net>>o.layer>>o.x>>o.y>>o.u>>o.v>>o.r>>o.kind;obs.push_back(o);
    }
    string net;double x,y,u,v,w;
    while(cin>>net>>x>>y>>u>>v>>w){
        vector<int> path;
        for(;w>.145;w-=.03){
            path=astar(net,pos(x,y,0),pos(u,v,0),w);
            if(!path.empty())break;
        }
        if(path.empty()){cerr<<"Unrouted "<<net<<" "<<x<<" "<<y<<" to "<<u<<" "<<v<<"\n";cout<<"-\n";continue;}
        cout<<w;
        int a=-1;
        for(int b:path){
            double xx=.1*X(b),yy=.1*Y(b);
            cout<<" "<<xx<<" "<<yy<<" "<<L(b);
            if(a!=-1){
                if(L(a)!=L(b))obs.push_back({net,2,xx,yy,xx,yy,.3,1});
                else obs.push_back({net,L(b),.1*X(a),.1*Y(a),xx,yy,w/2,0});
            }
            a=b;
        }
        cout<<"\n";
    }
}
