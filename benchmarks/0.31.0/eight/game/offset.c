#include <unistd.h>
#include <stdint.h>
int64_t seekinput(int fd,int64_t pos,int whence){
    if(fd!=0 || whence!=0 || pos<0)return -1;
    return lseek(fd,pos,SEEK_SET);
}
const char kun_ffi_sig_seekinput[]="(i32,i64,i32)->i64";
