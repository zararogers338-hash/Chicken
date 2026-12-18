/* Packet queues use indices rather than nullable pointers. */
static void push(int *first,int *link,int id){
    link[id]=0;
    while(*first)first=&link[*first];
    *first=id;
}
static int richards(int n){
    (void)n;
    int q[6]={0},pending[6]={0},work[6]={0},dev[6]={0};
    int waiting[6]={0,1,1,1,1,1},hold[6]={0},link[9]={0},to[9]={0};
    int pos[9]={0},data[9][4]={{0}};
    int dest=2,letter=0,queued=0,holds=0,idle=10000,control=1;
    for(int i=1;i<=8;i++){
        int task=i<=2?1:2+(i-3)/3;
        to[i]=i<=2?1:task+2;
        link[i]=q[task];q[task]=i;
    }
    int t=5;
    while(t>=0){
        if(hold[t] || (waiting[t] && !q[t])){--t;continue;}
        int p=0,send=0;
        if(waiting[t]){
            p=q[t];q[t]=link[p];waiting[t]=0;
        }
        if(!t){
            if(!--idle){hold[t]=1;holds++;--t;}
            else{
                t=4+(control&1);
                control=(control/2)^((t==5)?53256:0);
                hold[t]=0;
            }
        } else if(t==1){
            if(!p)waiting[t]=1;
            else{
                dest=5-dest;to[p]=dest;pos[p]=0;
                for(int i=0;i<4;i++){letter=letter%26+1;data[p][i]=64+letter;}
                send=p;
            }
        } else if(t<4){
            if(p)push(p<=2?&work[t]:&dev[t],link,p);
            int w=work[t],d=dev[t];
            if(!w)waiting[t]=1;
            else if(pos[w]>=4){work[t]=link[w];send=w;}
            else if(!d)waiting[t]=1;
            else{dev[t]=link[d];pos[d]=data[w][pos[w]++];send=d;}
        } else {
            if(p){pending[t]=p;hold[t]=1;holds++;--t;}
            else if(!pending[t])waiting[t]=1;
            else{send=pending[t];pending[t]=0;}
        }
        if(send){
            queued++;
            int dst=to[send];
            to[send]=t;
            bool empty=!q[dst];
            push(&q[dst],link,send);
            if(empty&&dst>t)t=dst;
        }
    }
    expose(data);expose(pos);
    return queued==23246&&holds==9297;
}
static int inside(double x,double y,double dx,double dy,double vx,double vy){
    double l=0,h=1;
    if(dx==0){
        if(x<vx-.5||x>vx+2.5)return 0;
    } else {l=fmax(l,(vx-.5-x)/dx);h=fmin(h,(vx+2.5-x)/dx);}
    if(dy==0){
        if(y<vy-.5||y>vy+2.5)return 0;
    } else if(dy>0) {l=fmax(l,(vy-.5-y)/dy);h=fmin(h,(vy+2.5-y)/dy);}
    else {h=fmin(h,(vy-.5-y)/dy);l=fmax(l,(vy+2.5-y)/dy);}
    return l<=h;
}
static int collides(double a,double b,double da,double db){
    double diff=a-b,r=da-db,aa=r*r;
    if(!aa)return fabs(diff)<=1;
    double bb=2*diff*r,cc=diff*diff-1,disc=bb*bb-4*aa*cc;
    if(disc<0)return 0;
    double l=fmax(0,(-bb-sqrt(disc))/(2*aa)),h=(-bb+sqrt(disc))/(2*aa);
    if(l>1||h<l)return 0;
    double centre=((a+da*l)+(b+db*l))*.5;
    return centre>=0&&centre<=1000;
}
static int cd(int n){
    if(n<2||n%2||n>1000)abort();
    int cells[16*501]={0},used[9000],next[9001],plane[9001],hits=0;
    double x=0,y[1000]={0},old[1000],dy[1000];
    for(int f=0;f<200;f++){
        double t=f/10.,dx=t-x;
        int entries=0,k=0;
        for(int i=0;i<n;i+=2){
            old[i]=y[i];old[i+1]=y[i+1];
            y[i]=cos(t)*2+i*3;y[i+1]=sin(t)*2+i*3;
            if(!f){old[i]=y[i];old[i+1]=y[i+1];}
        }
        for(int i=0;i<n;i++){
            dy[i]=y[i]-old[i];
            int ix=(int)(x/2),iy=(int)(old[i]/2);
            if(old[i]<0||iy>500)continue;
            for(int u=ix-1;u<=ix+1;u++)for(int v=iy-1;v<=iy+1;v++){
                if(u<0||v<0||v>500||!inside(x,old[i],dx,dy[i],2*u,2*v))continue;
                int key=u*501+v;
                if(!cells[key])used[k++]=key;
                next[++entries]=cells[key];plane[entries]=i;cells[key]=entries;
            }
        }
        for(int j=0;j<k;j++){
            for(int p=cells[used[j]];p;p=next[p])for(int q=next[p];q;q=next[q]){
                int a=plane[p],b=plane[q];
                hits+=collides(old[a],old[b],dy[a],dy[b]);
            }
            cells[used[j]]=0;
        }
        x=t;
    }
    return hits;
}
