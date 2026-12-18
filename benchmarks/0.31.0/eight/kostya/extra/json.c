// JSON-C is used only for the C baseline. Ubuntu's libjson-c.so.5 ABI.
#include <stdio.h>
#include <stddef.h>
typedef struct json_object Object;
extern Object *json_object_from_file(const char *);
extern int json_object_object_get_ex(const Object *, const char *, Object **);
extern size_t json_object_array_length(const Object *);
extern Object *json_object_array_get_idx(const Object *, size_t);
extern double json_object_get_double(const Object *);
extern int json_object_put(Object *);
int main(void) {
    Object *doc=json_object_from_file("coords.json"), *items=NULL;
    if (!doc || !json_object_object_get_ex(doc,"coordinates",&items)) return 1;
    size_t n=json_object_array_length(items);
    if (!n) return 2;
    double sums[3]={0};
    const char *axes[]={"x","y","z"};
    for (size_t i=0;i<n;++i) {
        Object *row=json_object_array_get_idx(items,i);
        for (int j=0;j<3;++j) {
            Object *value=NULL;
            if (!json_object_object_get_ex(row,axes[j],&value)) return 3;
            sums[j]+=json_object_get_double(value);
        }
    }
    printf("%zu\n%.17g\n%.17g\n%.17g\n",n,sums[0]/n,sums[1]/n,sums[2]/n);
    json_object_put(doc);
    return 0;
}
