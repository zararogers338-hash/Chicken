#include <stdio.h>
#include <stdlib.h>
typedef struct json_object Object;
extern Object *json_object_from_file(const char *);
extern const char *json_object_to_json_string_ext(Object *,int);
extern int json_object_put(Object *);
static void once(void){
    Object *doc=json_object_from_file("canada.json");
    if(!doc)exit(1);
    fputs(json_object_to_json_string_ext(doc,0),stdout);
    json_object_put(doc);
}
int main(void){
    once();
    fputs("\n[",stdout);
    for(int j=0;j<15;++j){
        if(j)putchar(',');
        once();
    }
    puts("]");
    return ferror(stdout)!=0;
}
