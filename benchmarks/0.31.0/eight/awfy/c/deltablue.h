/* Equality, linear projection, stay and edit constraints use integer ids.
 * A lower weight is stronger; variable zero denotes no input/output. */
enum { INACTIVE=0, EQUAL, SCALE, STAY, EDIT };
enum { REQUIRED=-800, PREFERRED=-400, STRONG_DEFAULT=-200, DEFAULT=0, WEAKEST=10000 };
typedef struct {
    int value, strength, mark, owner, first;
    bool fixed;
} Variable;
typedef struct {
    int x,y,weight,kind,out;
} Constraint;
typedef struct {
    Variable *vars;
    Constraint *cons;
    int *edges,*link,*todo;
    int tail,count,nedges,stamp,capacity;
} Planner;
static Planner new_plan(int n) {
    Planner p={
        .vars=allocate(n,sizeof(Variable)),
        .cons=allocate(n,sizeof(Constraint)),
        .edges=allocate(4*n,sizeof(int)),
        .link=allocate(4*n,sizeof(int)),
        .todo=allocate(2*n,sizeof(int)),
        .stamp=1,
        .capacity=n
    };
    for (int i=1;i<n;i++) {
        p.vars[i].strength=WEAKEST;
        p.vars[i].fixed=true;
    }
    return p;
}
static void clear_plan(Planner *p) {
    free(p->vars);
    free(p->cons);
    free(p->edges);
    free(p->link);
    free(p->todo);
}
static void attach(Planner *p,int id,int v) {
    int e=++p->nedges;
    if (e>=4*p->capacity || v>=p->capacity) abort();
    p->edges[e]=id;
    p->link[e]=p->vars[v].first;
    p->vars[v].first=e;
}
static void execute(Planner *p,int id) {
    Constraint c=p->cons[id];
    Variable *v=p->vars;
    if (c.kind==EQUAL) {
        v[c.out].value=v[c.out==c.y?c.x:c.y].value;
    } else if (c.kind==SCALE) {
        if (c.out==c.y) v[c.y].value=v[c.x].value*v[1].value+v[2].value;
        else v[c.x].value=(v[c.y].value-v[2].value)/v[1].value;
    }
}
static void recalc(Planner *p,int id) {
    Constraint c=p->cons[id];
    Variable *v=p->vars;
    Variable *out=v+c.out;
    out->strength=c.weight;
    if (c.kind>=STAY) {
        out->fixed=c.kind!=EDIT;
    } else {
        Variable *src=v+(c.out==c.x?c.y:c.x);
        if (out->strength<src->strength) out->strength=src->strength;
        out->fixed=src->fixed;
        if (c.kind==SCALE) out->fixed=out->fixed && v[1].fixed && v[2].fixed;
        if (out->fixed) execute(p,id);
    }
}
static void enqueue(Planner *p,int id) {
    if (p->tail>=2*p->capacity) abort();
    p->todo[p->tail++]=id;
}
static void consumers(Planner *p,int v) {
    for (int e=p->vars[v].first;e;e=p->link[e]) {
        int id=p->edges[e];
        if (id!=p->vars[v].owner && p->cons[id].out) enqueue(p,id);
    }
}
static void satisfy(Planner *p,int id) {
    int mark=++p->stamp;
    Variable *v=p->vars;
    while (id) {
        Constraint *c=&p->cons[id];
        int x=c->x,y=c->y,out=x;
        if (y && (v[x].mark==mark ||
                 (v[y].mark!=mark && v[x].strength<=v[y].strength))) out=y;
        if (v[out].mark==mark || c->weight>=v[out].strength) {
            if (c->weight==REQUIRED) abort();
            return;
        }
        c->out=out;
        if (y) {
            v[out==x?y:x].mark=mark;
            if (c->kind==SCALE) v[1].mark=v[2].mark=mark;
        }
        int old=v[out].owner;
        if (old) p->cons[old].out=0;
        v[out].owner=id;
        p->tail=0;
        enqueue(p,id);
        for (int i=0;i<p->tail;i++) {
            int k=p->todo[i],dst=p->cons[k].out;
            if (v[dst].mark==mark) abort();
            recalc(p,k);
            consumers(p,dst);
        }
        v[out].mark=mark;
        id=old;
    }
}
static int add_constraint(Planner *p,int kind,int a,int b,int weight) {
    int id=++p->count;
    if (id>=p->capacity) abort();
    p->cons[id]=(Constraint){a,b,weight,kind,0};
    attach(p,id,a);
    if (b) attach(p,id,b);
    if (kind==SCALE) {
        attach(p,id,1);
        attach(p,id,2);
    }
    satisfy(p,id);
    return id;
}
static void remove_edit(Planner *p,int id) {
    int start=p->cons[id].out;
    p->cons[id].kind=INACTIVE;
    p->cons[id].out=0;
    p->vars[start].owner=0;
    p->vars[start].strength=WEAKEST;
    p->vars[start].fixed=true;
    int *lost=allocate(p->count+1,sizeof(int));
    int n=0;
    p->tail=0;
    enqueue(p,start);
    for (int i=0;i<p->tail;i++) {
        int v=p->todo[i];
        for (int e=p->vars[v].first;e;e=p->link[e]) {
            int c=p->edges[e];
            if (!p->cons[c].kind) continue;
            if (!p->cons[c].out) {
                int j=n;
                while (j && p->cons[lost[j-1]].weight>p->cons[c].weight) {
                    lost[j]=lost[j-1];j--;
                }
                lost[j]=c;
                n++;
            } else if (c!=p->vars[v].owner) {
                recalc(p,c);
                enqueue(p,p->cons[c].out);
            }
        }
    }
    for (int i=0;i<n;i++) satisfy(p,lost[i]);
    free(lost);
}
static void change(Planner *p,int v,int value,int check) {
    Variable *vars=p->vars;
    int edit=add_constraint(p,EDIT,v,0,PREFERRED);
    int *plan=allocate(p->count+1,sizeof(int));
    int n=0,mark=++p->stamp;
    p->tail=0;
    enqueue(p,edit);
    for (int i=0;i<p->tail;i++) {
        int id=p->todo[i];
        Constraint c=p->cons[id];
        int src=c.out==c.x?c.y:c.x;
        if (vars[c.out].mark!=mark && (!src || vars[src].fixed ||
            !vars[src].owner || vars[src].mark==mark)) {
            plan[n++]=id;
            vars[c.out].mark=mark;
            consumers(p,c.out);
        }
    }
    for (int i=0;i<(check?100:10);i++) {
        vars[v].value=check?i:value;
        for (int k=0;k<n;k++) execute(p,plan[k]);
        if (check && vars[check].value!=i) abort();
    }
    remove_edit(p,edit);
    free(plan);
}
static int delta_bench(int n) {
    if (n<1) abort();
    Planner chain=new_plan(n+8);
    for (int i=1;i<=n;i++) add_constraint(&chain,EQUAL,i,i+1,REQUIRED);
    add_constraint(&chain,STAY,n+1,0,STRONG_DEFAULT);
    change(&chain,1,0,n+1);
    expose(chain.vars);
    clear_plan(&chain);

    Planner p=new_plan(2*n+10);
    p.vars[1].value=10;
    p.vars[2].value=1000;
    for (int i=1;i<=n;i++) {
        p.vars[2*i+1].value=i;
        p.vars[2*i+2].value=i;
        add_constraint(&p,STAY,2*i+1,0,DEFAULT);
        add_constraint(&p,SCALE,2*i+1,2*i+2,REQUIRED);
    }
    change(&p,2*n+1,17,0);
    if (p.vars[2*n+2].value!=1170) abort();
    change(&p,2*n+2,1050,0);
    if (p.vars[2*n+1].value!=5) abort();
    change(&p,1,5,0);
    for (int i=1;i<n;i++) if (p.vars[2*i+2].value!=i*5+1000) abort();
    change(&p,2,2000,0);
    for (int i=1;i<n;i++) if (p.vars[2*i+2].value!=i*5+2000) abort();
    expose(p.vars);
    clear_plan(&p);
    return 1;
}
