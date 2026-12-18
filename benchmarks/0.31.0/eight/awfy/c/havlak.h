/* Control-flow graph with insertion-order adjacency lists. 0 is the end
 * marker for edges and preorder numbers. Block indices start at zero. */
typedef struct {
    int n, edges;
    int first[5300], last[5300], dst[9000], next[9000];
} Graph;
typedef struct {
    int *first, *src, *next;
    int length, capacity;
} Preds;
static void arc(Graph *g,int src,int dst) {
    int e=++g->edges;
    if (e>=9000 || src>=5300 || dst>=5300) abort();
    if (g->last[src]) g->next[g->last[src]]=e;
    else g->first[src]=e;
    g->last[src]=e;
    g->dst[e]=dst;
    if (g->n<=dst) g->n=dst+1;
}
static void diamond(Graph *g,int v) {
    arc(g,v,v+1);
    arc(g,v,v+2);
    arc(g,v+1,v+3);
    arc(g,v+2,v+3);
}
static void base_loop(Graph *g,int a) {
    arc(g,a,a+1);
    diamond(g,a+1);
    arc(g,a+4,a+5);
    diamond(g,a+5);
    arc(g,a+8,a+9);
    arc(g,a+8,a+5);
    arc(g,a+4,a+1);
    arc(g,a+9,a);
    arc(g,a+9,a+10);
}
static void grow_graph(Graph *g) {
    int n=2;
    for (int i=0;i<10;i++) {
        arc(g,2,n+1);
        n++;
        for (int j=0;j<10;j++) {
            int top=n;
            arc(g,n,n+1);
            n++;
            for (int k=0;k<5;k++) {
                base_loop(g,n);
                n+=10;
            }
            arc(g,n,n+1);
            arc(g,n,top);
            n++;
        }
        arc(g,n,1);
    }
}
static void dfs(Graph *g,int *order,int *last) {
    int depth=1,seen=1;
    int *edge=allocate(g->n+1,sizeof(int));
    int *root=allocate(g->n+1,sizeof(int));
    order[0]=root[1]=1;
    edge[1]=g->first[0];
    while (depth) {
        int e=edge[depth];
        if (!e) {
            last[root[depth]]=seen;
            depth--;
        } else {
            edge[depth]=g->next[e];
            int v=g->dst[e];
            if (!order[v]) {
                order[v]=++seen;
                root[++depth]=seen;
                edge[depth]=g->first[v];
            }
        }
    }
    free(edge);
    free(root);
}
static Preds pred_new(int n,int cap) {
    return (Preds){allocate(n,sizeof(int)),allocate(cap,sizeof(int)),
                   allocate(cap,sizeof(int)),0,cap};
}
static void pred_free(Preds *p) {
    free(p->first);
    free(p->src);
    free(p->next);
}
static void add_pred(Preds *p,int w,int v) {
    for (int i=p->first[w];i;i=p->next[i]) if (p->src[i]==v) return;
    int e=++p->length;
    if (e>=p->capacity) abort();
    p->src[e]=v;
    p->next[e]=p->first[w];
    p->first[w]=e;
}
static int find_root(int *parent,int i) {
    while (parent[i]!=i) {
        parent[i]=parent[parent[i]];
        i=parent[i];
    }
    return i;
}
static int recognize(Graph *g,int *forest,int total) {
    int n=g->n+1;
    int *order=allocate(n,sizeof(int)), *last=allocate(n,sizeof(int));
    int *parent=allocate(n,sizeof(int)), *seen=allocate(n,sizeof(int));
    int *queue=allocate(n,sizeof(int)), *loop=allocate(n,sizeof(int));
    bool *irreducible=allocate(n,sizeof(bool));
    dfs(g,order,last);
    Preds back=pred_new(n,g->edges+1), other=pred_new(n,g->edges+n);
    for (int u=0;u<g->n;u++) {
        int v=order[u];
        if (!v) continue;
        parent[v]=v;
        for (int e=g->first[u];e;e=g->next[e]) {
            int to=order[g->dst[e]];
            add_pred(to<=v && v<=last[to] ? &back : &other,to,v);
        }
    }
    for (int w=n-1;w>0;w--) {
        int tail=0;
        bool self=false;
        for (int e=back.first[w];e;e=back.next[e]) {
            int src=back.src[e];
            if (src==w) self=true;
            else {
                int h=find_root(parent,src);
                if (seen[h]!=w) {
                    queue[tail++]=h;
                    seen[h]=w;
                }
            }
        }
        for (int i=0;i<tail;i++) {
            for (int e=other.first[queue[i]];e;e=other.next[e]) {
                int y=find_root(parent,other.src[e]);
                if (y<w || y>last[w]) {
                    irreducible[w]=true;
                    add_pred(&other,w,y);
                } else if (y!=w && seen[y]!=w) {
                    queue[tail++]=y;
                    seen[y]=w;
                }
            }
        }
        if (tail || self) {
            loop[w]=++total;
            for (int i=0;i<tail;i++) {
                int v=queue[i];
                parent[v]=w;
                if (loop[v]) forest[loop[v]]=total;
            }
        }
    }
    expose(irreducible);
    expose(forest);
    pred_free(&back);
    pred_free(&other);
    free(irreducible);
    free(order);
    free(last);
    free(parent);
    free(seen);
    free(queue);
    free(loop);
    return total;
}
static int havlak(int size) {
    Graph *cfg=allocate(1,sizeof(Graph));
    int count=1;
    int *forest=allocate(5300+4*size,sizeof(int));
    base_loop(cfg,0);
    arc(cfg,0,2);
    for (int i=0;i<size;i++) count=recognize(cfg,forest,count);
    grow_graph(cfg);
    count=recognize(cfg,forest,count);
    for (int k=0;k<50;k++) {
        int *extra=allocate(5300,sizeof(int));
        if (recognize(cfg,extra,1)<2) abort();
        free(extra);
    }
    int *nest=allocate(5300+4*size,sizeof(int));
    for (int i=2;i<=count;i++) {
        int p=forest[i]?forest[i]:1;
        if (nest[p]<=nest[i]) nest[p]=nest[i]+1;
    }
    if (!nest[1]) abort();
    expose(nest);
    free(nest);
    free(forest);
    int n=cfg->n;
    free(cfg);
    return count*10000+n;
}
