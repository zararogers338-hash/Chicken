#include <stdio.h>
#include <stdlib.h>
#include <stdint.h>
typedef struct json_object object;
extern object *json_tokener_parse(const char *);
extern const char *json_object_to_json_string_ext(object *,int);
extern int json_object_put(object *);
void once(char *s) {
    object *obj=json_tokener_parse(s);
    if(!obj)exit(65);
    fputs(json_object_to_json_string_ext(obj,0),stdout);
    json_object_put(obj);
}
int main(int argc,char **argv) {
    char buf[65536];
    int n=atoi(argv[1]);
    FILE *f=fopen("sample.json","rb");
    if(!f)return 64;
    size_t sz=fread(buf,1,sizeof(buf)-1,f);
    fclose(f);
    buf[sz]=0;
    once(buf);printf("\n[");
    for(int i=0;i<n;i++){if(i)putchar(',');once(buf);}
    puts("]");
}
