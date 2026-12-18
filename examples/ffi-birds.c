/* Build: cc -std=c11 -O2 -fPIC -shared examples/ffi-birds.c -o birds.so
 * Keep the signature string and C prototype in sync. */
#include <stdint.h>
#include <string.h>

const char kun_ffi_sig_total_grams[] = "(i32,f64)->f64";
double total_grams(int32_t birds, double average) {
    return birds * average;
}

const char kun_ffi_sig_label_bytes[] = "(str)->i64";
int64_t label_bytes(const char *name) {
    return (int64_t)strlen(name);
}
