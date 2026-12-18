/* One-shot compiler pipeline for a regular, native-grammar input.
 * This contains the same Feed assembler as kun-feed25, never an alternate
 * language parser. Exit 75 means let the reference driver report the error. */
#define _GNU_SOURCE
#include <sys/mman.h>
#include <sys/wait.h>
#include <fcntl.h>
#include <errno.h>
#include <limits.h>
#include <stdlib.h>
#define main feed25_cli
#include "kun_feed25.c"
#undef main

static int stage(const char *tool, int input, int output) {
    pid_t pid = fork();
    if (pid < 0) return 0;
    if (pid == 0) {
        int null = open("/dev/null", O_WRONLY);
        if (null<0 || dup2(input,0)<0 || dup2(output,1)<0 || dup2(null,2)<0) _exit(75);
        execl(tool,tool,(char *)NULL);
        _exit(75);
    }
    int code;
    while (waitpid(pid,&code,0)<0) if (errno!=EINTR) return 0;
    return WIFEXITED(code) && WEXITSTATUS(code)==0;
}

static int append_runtime(int dest) {
    int fd=open("view/aviary.feed",O_RDONLY|O_CLOEXEC);
    if (fd<0) return 0;
    char data[16384];
    ssize_t n;
    while ((n=read(fd,data,sizeof data))>0) {
        if (write(dest,data,n)!=n) {close(fd);return 0;}
    }
    close(fd);
    return n==0;
}

int main(int argc,char **argv) {
    int cwd=-1;
    const char *target=NULL;
    if (argc>=4 && !strcmp(argv[1],"--publish")) {
        target=argv[2];
        cwd=open(".",O_DIRECTORY|O_RDONLY|O_CLOEXEC);
        if (cwd<0) return 75;
        argv+=2;
        argc-=2;
    }
    int checked=argc==3 && !strcmp(argv[1],"--checked");
    if (argc!=2+checked) return 75;
    const char *file=argv[1+checked];
    const char *project=getenv("EGG_DRIVER_ROOT");
    if (project && *project) return 75;
    char path[PATH_MAX];
    ssize_t n=readlink("/proc/self/exe", path,sizeof path-1);
    if (n<1 || n>=(ssize_t)sizeof path-1) return 75;
    path[n]=0;
    char *sep=strrchr(path,'/');
    if (!sep) return 75;
    *sep=0;
    sep=strrchr(path,'/');
    if (!sep) return 75;
    *sep=0;
    int src=open(file,O_RDONLY|O_NONBLOCK|O_CLOEXEC);
    if (src<0 || dup2(src,0)<0 || plain() || chdir(path)!=0) return 75;
    int hcl=memfd_create("kun-hcl",MFD_CLOEXEC);
    int feed=memfd_create("kun-feed",MFD_CLOEXEC);
    if (hcl<0 || feed<0 || !stage("./bin/kun-front-core",src,hcl)) return 75;
    struct stat info;
    if (fstat(hcl,&info)<0 || info.st_size==0 || info.st_size>32*1024*1024) return 75;
    void *head=mmap(NULL,info.st_size,PROT_READ,MAP_PRIVATE,hcl,0);
    if (head==MAP_FAILED) return 75;
    int linked=memmem(head,info.st_size,"@import ",8)!=NULL ||
               memmem(head,info.st_size,"@export ",8)!=NULL;
    munmap(head,info.st_size);
    if (linked || lseek(hcl,0,SEEK_SET)<0) return 75;
    if (!stage(checked?"./bin/kun-high-checked":"./bin/kun-high",hcl,feed) ||
        !append_runtime(feed) || lseek(feed,0,SEEK_SET)<0 || dup2(feed,0)<0) return 75;
    /* The no-overwrite form stages in the destination directory. A
     * concurrent creator wins; link(2) cannot replace its file. */
    if (target) {
        if (fchdir(cwd)) return 75;
        char tmp[PATH_MAX];
        const char *slash=strrchr(target,'/');
        size_t prefix=slash ? (size_t)(slash-target+1) : 0;
        const char suffix[]=".kun-cvm-XXXXXX";
        if (prefix+sizeof suffix>sizeof tmp) return 75;
        memcpy(tmp,target,prefix);
        memcpy(tmp+prefix,suffix,sizeof suffix);
        int fd=mkstemp(tmp);
        if (fd<0) return 75;
        int ok=dup2(fd,1)>=0 && assemble()==0 && fchmod(fd,0644)==0;
        close(fd);
        if (ok) ok=link(tmp,target)==0;
        unlink(tmp);
        return ok?0:75;
    }
    int result=assemble();
    return result==65?75:result;
}
