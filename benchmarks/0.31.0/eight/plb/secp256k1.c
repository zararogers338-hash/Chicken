#include <stdio.h>
#include <stdlib.h>
#include <stdint.h>
#include <openssl/ec.h>
#include <openssl/obj_mac.h>
#include <openssl/bn.h>
// Public test input. Force normalization back to affine after each multiplication.
int main(int argc,char **argv){
    int n=atoi(argv[1]);
    EC_GROUP *grp=EC_GROUP_new_by_curve_name(NID_secp256k1);
    EC_POINT *p=EC_POINT_dup(EC_GROUP_get0_generator(grp),grp),*q=EC_POINT_new(grp);
    BN_CTX *ctx=BN_CTX_new();
    BIGNUM *k=NULL,*x=BN_new(),*y=BN_new();
    if(!BN_hex2bn(&k,"2dee927079283c3c4fca3ef970ff4d38b64592e3fe0ab0dad9132d70b5bc7693"))return 1;
    for(int i=0;i<n;i++){
        if(!EC_POINT_mul(grp,q,NULL,p,k,ctx))return 2;
        if(!EC_POINT_get_affine_coordinates(grp,q,x,y,ctx))return 3;
        if(!EC_POINT_set_affine_coordinates(grp,p,x,y,ctx))return 4;
    }
    unsigned char a[32],b[32];
    BN_bn2binpad(x,a,32);BN_bn2binpad(y,b,32);
    for(int i=0;i<32;i+=2)printf("%d\n%d\n",256*a[i]+a[i+1],256*b[i]+b[i+1]);
    BN_free(x);BN_free(y);BN_free(k);BN_CTX_free(ctx);
    EC_POINT_free(q);EC_POINT_free(p);EC_GROUP_free(grp);
}
