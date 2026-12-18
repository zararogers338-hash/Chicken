#include <stdio.h>
#include <stdlib.h>
typedef struct Node{struct Node *l,*r;} Node;
Node *make(int d){Node *p=malloc(sizeof(*p));p->l=d?make(d-1):0;p->r=d?make(d-1):0;return p;}
long score(Node *p){long n=1;if(p->l)n+=score(p->l)+score(p->r);free(p);return n;}
long folded(int d){if(d<=11)return score(make(d));long l=folded(d-1),r=folded(d-1);return 1+l+r;}
int main(){int n=@N@;printf("%ld\n",folded(n+1));Node *keep=make(11);for(int d=4;d<=n;d+=2){long count=1L<<(n-d+4),v=0;for(long i=0;i<count;i++)v+=folded(d);printf("%ld\n%d\n%ld\n",count,d,v);}long total=score(keep);for(int i=1;i<(1<<(n-11));i++)total+=1+folded(11);printf("%ld\n",total);}
