#define PCRE2_CODE_UNIT_WIDTH 8
#include <pcre2.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
static pcre2_code *compile(char *pat){
    int error;
    size_t pos;
    pcre2_code *re=pcre2_compile((PCRE2_SPTR)pat,PCRE2_ZERO_TERMINATED,0,&error,&pos,NULL);
    if(!re)exit(65);
    pcre2_jit_compile(re,PCRE2_JIT_COMPLETE);
    return re;
}
static int count(char *pat,unsigned char *s,size_t n){
    pcre2_code *re=compile(pat);
    pcre2_match_data *md=pcre2_match_data_create_from_pattern(re,NULL);
    size_t offset=0;int hits=0,rc;
    while((rc=pcre2_match(re,s,n,offset,0,md,NULL))>=0){
        offset=pcre2_get_ovector_pointer(md)[1];
        hits++;
    }
    if(rc!=PCRE2_ERROR_NOMATCH)exit(66);
    pcre2_match_data_free(md);
    pcre2_code_free(re);
    return hits;
}
static void replace(char *pat,char *subst,unsigned char **s,unsigned char **out,size_t *n,size_t cap){
    pcre2_code *re=compile(pat);
    int rc=pcre2_substitute(re,*s,*n,0,PCRE2_SUBSTITUTE_GLOBAL,NULL,NULL,
                          (PCRE2_SPTR)subst,PCRE2_ZERO_TERMINATED,*out,&cap);
    if(rc<0)exit(67);
    *n=cap;
    unsigned char *temp=*s;*s=*out;*out=temp;
    pcre2_code_free(re);
}
int main(int argc,char **argv){
    char *pat[]={"agggtaaa|tttaccct",
                "[cgt]gggtaaa|tttaccc[acg]",
                "a[act]ggtaaa|tttacc[agt]t",
                "ag[act]gtaaa|tttac[agt]ct",
                "agg[act]taaa|ttta[agt]cct",
                "aggg[acg]aaa|ttt[cgt]ccct",
                "agggt[cgt]aa|tt[acg]accct",
                "agggta[cgt]a|t[acg]taccct",
                "agggtaa[cgt]|[acg]ttaccct"};
    if(argc!=2)return 64;
    FILE *f=fopen(argv[1],"rb");
    if(!f)return 64;
    fseek(f,0,SEEK_END);
    size_t n=ftell(f),raw=n,cap=n*2+2;
    rewind(f);
    unsigned char *data=malloc(cap),*out=malloc(cap);
    if(!data || !out || fread(data,1,n,f)!=n)return 68;
    fclose(f);
    replace(">.*\n|\n","",&data,&out,&n,cap);
    size_t clean=n;
    for(int i=0;i<9;i++)printf("%s %d\n",pat[i],count(pat[i],data,n));
    replace("tHa[Nt]","<4>",&data,&out,&n,cap);
    replace("aND|caN|Ha[DS]|WaS","<3>",&data,&out,&n,cap);
    replace("a[NSt]|BY","<2>",&data,&out,&n,cap);
    replace("<[^>]*>","|",&data,&out,&n,cap);
    replace("\\|[^|][^|]*\\|","-",&data,&out,&n,cap);
    printf("\n%zu\n%zu\n%zu\n",raw,clean,n);
    free(data);free(out);
}
