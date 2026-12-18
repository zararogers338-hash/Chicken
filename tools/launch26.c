/* Kun 0.26 single-file launcher. No daemon, no cached program output.
 * The shell retains the general driver. This helper only speeds up the
 * standalone .kun case and checks each complete bytecode object before use.
 */
#define _GNU_SOURCE
#include <dirent.h>
#include <errno.h>
#include <fcntl.h>
#include <limits.h>
#include <linux/if_alg.h>
#include <signal.h>
#include <spawn.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/socket.h>
#include <sys/stat.h>
#include <sys/wait.h>
#include <unistd.h>

extern char **environ;

enum { MAX_SOURCE = 131072, MAX_CVM = 4 + 262144 * 5 };
static char root[PATH_MAX], driver[PATH_MAX], vm[PATH_MAX], unit[PATH_MAX];
static char cache[PATH_MAX], stage[PATH_MAX], obj[PATH_MAX], sum[PATH_MAX];
static unsigned char source[MAX_SOURCE + 1], code[MAX_CVM + 1];
static int hasher = -1;
static bool checked, optimize, log_enabled;
static char python[PATH_MAX];
static char *entry;

static const char *env(const char *name) {
    const char *s = getenv(name);
    return s ? s : "";
}

static void log_cache(const char *event, const char *key) {
    if (log_enabled)
        fprintf(stderr, "Kun cache: %s%s%.12s\n", event, key ? " " : "", key ? key : "");
}

static bool join(char *out, const char *dir, const char *leaf) {
    int n = snprintf(out, PATH_MAX, "%s/%s", dir, leaf);
    return n >= 0 && n < PATH_MAX;
}

/* Find the interpreter without starting a subshell. A change of interpreter
 * invalidates artifacts even when the toolchain itself has not moved. */
static void interpreter(void) {
    const char *start=env("PATH");
    for (;;) {
        const char *end=strchr(start,':');
        size_t n=end ? (size_t)(end-start) : strlen(start);
        if (n+sizeof "/python3" <= sizeof python) {
            if (n) {
                memcpy(python,start,n);
                memcpy(python+n,"/python3",sizeof "/python3");
            } else strcpy(python,"./python3");
            struct stat st;
            if (!access(python,X_OK) && !stat(python,&st) && S_ISREG(st.st_mode)) return;
        }
        if (!end) break;
        start=end+1;
    }
    python[0]=0;
}

static int spawn_wait(char *const args[], int in, int out, int err, bool search) {
    posix_spawn_file_actions_t actions;
    if (posix_spawn_file_actions_init(&actions)) return -1;
    int rc = 0;
    if (in >= 0) rc = posix_spawn_file_actions_adddup2(&actions, in, 0);
    if (!rc && out >= 0) rc = posix_spawn_file_actions_adddup2(&actions, out, 1);
    if (!rc && err >= 0) rc = posix_spawn_file_actions_adddup2(&actions, err, 2);
    pid_t pid = -1;
    if (!rc) {
        rc = search ? posix_spawnp(&pid, args[0], &actions, NULL, args, environ)
                    : posix_spawn(&pid, args[0], &actions, NULL, args, environ);
    }
    posix_spawn_file_actions_destroy(&actions);
    if (rc) return -1;
    int status;
    while (waitpid(pid, &status, 0) < 0)
        if (errno != EINTR) return -1;
    return WIFEXITED(status) ? WEXITSTATUS(status) : 128 + WTERMSIG(status);
}

/* AF_ALG is optional. If not provided by the Linux kernel, caller falls back
 * to the original isolated Python implementation rather than a weak hash. */
static bool start_sha(void) {
    int fd = socket(AF_ALG, SOCK_SEQPACKET | SOCK_CLOEXEC, 0);
    if (fd < 0) return false;
    struct sockaddr_alg alg = {
        .salg_family=AF_ALG, .salg_type="hash", .salg_name="sha256"
    };
    if (!bind(fd, (struct sockaddr *)&alg, sizeof alg))
        hasher = accept4(fd, NULL, NULL, SOCK_CLOEXEC);
    close(fd);
    return hasher >= 0;
}

static bool add(const void *data, size_t count) {
    const unsigned char *p = data;
    while (count) {
        ssize_t n = send(hasher,p,count,MSG_MORE | MSG_NOSIGNAL);
        if (n < 0 && errno == EINTR) continue;
        if (n <= 0) return false;
        count -= (size_t)n;
        p += n;
    }
    return true;
}

static bool finish(char hex[65]) {
    static const char alphabet[] = "0123456789abcdef";
    unsigned char result[32];
    ssize_t n;
    do n = recv(hasher, result, sizeof result, 0); while (n < 0 && errno == EINTR);
    if (n != (ssize_t)sizeof result) return false;
    for (size_t j=0;j<sizeof result;j++) {
        hex[2*j] = alphabet[result[j] >> 4];
        hex[2*j+1] = alphabet[result[j] & 15];
    }
    hex[64]=0;
    return true;
}

static bool string_field(const char *s) {
    return add(s, strlen(s)+1);
}

static bool identity(const char *absolute, bool optional) {
    if (!string_field(absolute)) return false;
    struct stat st;
    if (stat(absolute,&st)) return optional && errno==ENOENT && string_field("absent");
    if (!S_ISREG(st.st_mode)) return false;
    const uint64_t record[] = {
        st.st_dev, st.st_ino, st.st_mode, st.st_size,
        st.st_mtim.tv_sec, st.st_mtim.tv_nsec, st.st_ctim.tv_sec, st.st_ctim.tv_nsec
    };
    return add(record,sizeof record);
}

static bool suffix(const char *s,const char *tail) {
    size_t n=strlen(s), m=strlen(tail);
    return n>=m && !memcmp(s+n-m,tail,m);
}

static bool installed(const char *part, const char *ext, const char *alt) {
    char dir[PATH_MAX], path[PATH_MAX];
    if (!join(dir,root,part)) return false;
    struct dirent **names=NULL;
    int n = scandir(dir,&names,NULL,alphasort);
    if (n<0) return false;
    bool ok=true;
    for (int i=0;i<n;i++) {
        const char *name=names[i]->d_name;
        if (ok && (suffix(name,ext) || (alt && suffix(name,alt)))) {
            ok = join(path,dir,name) && identity(path,false);
        }
        free(names[i]);
    }
    free(names);
    return ok;
}

/* Keep standalone and graph compilers separate. Sources with uncertain
 * imports, public declarations, and nonstandard inputs use the full driver. */
static bool eligible(const unsigned char *data) {
    const char *p=(const char *)data;
    if (strstr(p,"pub") || strstr(p,"export")) return false;
    while ((p=strstr(p,"import"))) {
        p+=6;
        p+=strspn(p," \t\r\n\f\v");
        if (strncmp(p,"std.",4) && strncmp(p,"chicken.",8)) return false;
    }
    return true;
}

static ssize_t read_all(int fd, unsigned char *buf, size_t cap) {
    size_t used=0;
    while (used<=cap) {
        ssize_t n = read(fd, buf+used, cap+1-used);
        if (n == 0) return (ssize_t)used;
        if (n < 0 && errno==EINTR) continue;
        if (n < 0) break;
        used+=(size_t)n;
    }
    return -1;
}

static bool fingerprint(char hex[65], struct stat *stamp) {
    if (stat(entry,stamp) || !S_ISREG(stamp->st_mode) ||
        stamp->st_size>MAX_SOURCE) return false;
    int fd=open(entry,O_RDONLY | O_CLOEXEC | O_NONBLOCK);
    if (fd<0) return false;
    ssize_t n=read_all(fd,source,MAX_SOURCE);
    close(fd);
    if (n<0 || n!=stamp->st_size || memchr(source,0,n)) return false;
    source[n]=0;
    if (!eligible(source)) return false;
    const char *files[]={
        "bin/kun","bin/kun-launch","bin/chicken","bin/kun-front","bin/kun-front-core",
        checked ? "bin/kun-high-checked" : "bin/kun-high",
        "bin/kun-feed25","bin/chicken-feed","bin/chickenc","view/aviary.feed","seed/egg-system"
    };
    if (!string_field("Kun-run-native-v1") || !string_field(root) ||
        !string_field(checked ? "checked" : "normal") ||
        !string_field(optimize ? "O" : "0") ||
        !add(source,(size_t)n+1) || !identity(unit,true)) return false;
    char path[PATH_MAX];
    for (size_t i=0;i<sizeof files / sizeof *files;i++)
        if (!join(path,root,files[i]) || !identity(path,false)) return false;
    if (!(*python ? identity(python,false) : string_field("without-python")) ||
        !installed("tools",".py",NULL)) return false;
    if (strstr((const char *)source,"import") || strstr((const char *)source,"async")) {
        if (!installed("stdlib/kun",".kun",NULL) || !installed("stdlib/hcl",".types",".body"))
            return false;
    }
    return finish(hex);
}

static bool safe_cache(void) {
    const char *base=env("KUN_CACHE_DIR");
    char path[PATH_MAX], xdg[PATH_MAX];
    if (!*base) {
        base=env("XDG_CACHE_HOME");
        if (!*base) {
            const char *home=env("HOME");
            if (!*home || !join(xdg,home,".cache")) return false;
            base=xdg;
        }
        if (!join(path,base,"kun")) return false;
        base=path;
    }
    if (*base!='/' || strpbrk(base,"\n\r") || !join(cache,base,"run-v1") ||
        strstr(cache,"/../")) return false;

    /* Open each component relative to the previously checked directory.
     * /tmp and other trusted sticky directories are allowed as ancestors. */
    int fd=open("/",O_PATH | O_DIRECTORY | O_CLOEXEC);
    if (fd<0) return false;
    uid_t uid=geteuid();
    struct stat st;
    memcpy(path,cache,strlen(cache)+1);
    char *save=NULL;
    bool ok=false;
    for (char *p=strtok_r(path,"/",&save);p;p=strtok_r(NULL,"/",&save)) {
        if (!strcmp(p,"..")) goto done;
        if (!strcmp(p,".")) continue;
        int flags=O_PATH | O_DIRECTORY | O_CLOEXEC | O_NOFOLLOW;
        int next=openat(fd,p,flags);
        if (next<0 && errno==ENOENT) {
            if (mkdirat(fd,p,0700) && errno!=EEXIST) goto done;
            next=openat(fd,p,flags);
        }
        if (next<0) goto done;
        close(fd);
        fd=next;
        if (fstat(fd,&st) || (st.st_uid!=uid && st.st_uid!=0) ||
            ((st.st_mode & 0022) && !(st.st_mode & S_ISVTX))) goto done;
    }
    ok=st.st_uid==uid && !(st.st_mode & 0077);
done:
    close(fd);
    return ok;
}

static ssize_t artifact(const char *path, unsigned char *dst, size_t max) {
    struct stat st;
    int fd=open(path,O_CLOEXEC | O_NOFOLLOW | O_NONBLOCK | O_RDONLY);
    if (fd<0) return -1;
    ssize_t bytes=-1;
    if (!fstat(fd,&st) && S_ISREG(st.st_mode) && st.st_uid==geteuid() &&
        st.st_nlink==1 && !(st.st_mode & 0077) && st.st_size<=(off_t)max)
        bytes=read_all(fd,dst,max);
    close(fd);
    return bytes;
}

static bool checksum(const char *key,const char *path,char digest[65]) {
    ssize_t n=artifact(path,code,MAX_CVM);
    if (n<9 || (n-4)%5 || memcmp(code,"CHV1",4)) return false;
    if (!add(key,64) || !add(code,(size_t)n) || !finish(digest)) return false;
    digest[64]='\n';
    return true;
}

static bool prepare_paths(const char *key) {
    char name[80];
    snprintf(name,sizeof name,"%s.cvm",key);
    if (!join(obj,cache,name)) return false;
    snprintf(name,sizeof name,"%s.cvm.sum",key);
    return join(sum,cache,name);
}

static bool hit(const char *key) {
    unsigned char saved[66];
    char current[65];
    return artifact(sum,saved,65)==65 && checksum(key,obj,current) && !memcmp(saved,current,65);
}

/* A private output path and all O_CLOEXEC handles disappear at the
 * exec boundary. The VM receives exactly the original user arguments. */
static int compile(char *file) {
    if (!optimize && !access(unit,X_OK)) {
        char cwd[PATH_MAX], source_path[PATH_MAX];
        bool absolute=*entry=='/';
        if (absolute || (getcwd(cwd,sizeof cwd) && join(source_path,cwd,entry))) {
            int fd=open(file,O_CREAT | O_EXCL | O_WRONLY | O_CLOEXEC,0600);
            if (fd<0) return -1;
            char *args[4]={unit,NULL,NULL,NULL};
            int i=1;
            if (checked) args[i++]="--checked";
            args[i]=absolute ? entry : source_path;
            int rc=spawn_wait(args,-1,fd,-1,false);
            if (close(fd)) return -1;
            if (!rc) return 0;
            if (unlink(file)) return -1;
            /* A non-standalone unit, extended syntax or compiler error
             * needs the full pipeline to return authoritative diagnostics. */
        }
    }
    char *args[8]={driver,"bytecode",NULL};
    int i=2;
    if (optimize) args[i++]="-O";
    if (checked) args[i++]="--checked";
    args[i++]=entry;
    args[i]=file;
    return spawn_wait(args,-1,-1,-1,false);
}

static int publish(const char *key,const struct stat *before) {
    char temporary[PATH_MAX],proof[PATH_MAX],after[65],digest[65];
    if (!join(stage,cache,".build-XXXXXX") ||
        strlen(stage)+sizeof "/result.cvm.sum">PATH_MAX || !mkdtemp(stage)) return -1;
    int rc=-1;
    if (!join(temporary,stage,"result.cvm") || !join(proof,stage,"result.cvm.sum")) {
        rmdir(stage);
        return -1;
    }
    int err=compile(temporary);
    if (err) {
        rc=err;
        goto cleanup;
    }
    struct stat stamp;
    if (!fingerprint(after,&stamp) || strcmp(key,after) ||
        stamp.st_dev!=before->st_dev || stamp.st_ino!=before->st_ino ||
        stamp.st_size!=before->st_size ||
        stamp.st_ctim.tv_sec!=before->st_ctim.tv_sec ||
        stamp.st_ctim.tv_nsec!=before->st_ctim.tv_nsec ||
        chmod(temporary,0600) || !checksum(key,temporary,digest)) goto cleanup;
    int fd=open(proof,O_WRONLY | O_CREAT | O_EXCL | O_CLOEXEC,0600);
    if (fd<0) goto cleanup;
    bool complete=write(fd,digest,sizeof digest)==sizeof digest;
    if (close(fd) || !complete) goto cleanup;
    /* Each rename replaces one complete file. A concurrent observation of an
     * incomplete pair is a cache miss. No staging file is ever executed. */
    if (rename(temporary,obj) || rename(proof,sum)) goto cleanup;
    rc=0;
cleanup:
    unlink(temporary);
    unlink(proof);
    rmdir(stage);
    return rc;
}

static void report(int fd) {
    if (lseek(fd,0,SEEK_END)<=0) return;
    char script[PATH_MAX],lib[PATH_MAX],relative[PATH_MAX];
    if ((*entry=='/' || join(relative,".",entry)) &&
        join(script,root,"bin/hcl-report.awk") && join(lib,root,"stdlib/kun")) {
        char *source=*entry=='/' ? entry : relative;
        if (access(source,R_OK)==0 && !setenv("LC_ALL","C",1) &&
            !setenv("CHICKEN_LIB",lib,1) && !setenv("CHICKEN_SOURCE",entry,1) &&
            !setenv("CHICKEN_MODULES","",1)) {
            char *args[]={"awk","-f",script,"/dev/stdin",source,NULL};
            if (lseek(fd,0,SEEK_SET)>=0 && !spawn_wait(args,fd,2,-1,true)) return;
        }
    }
    if (lseek(fd,0,SEEK_SET)<0) return;
    ssize_t n;
    while ((n=read(fd,code,sizeof code))>0)
        if (fwrite(code,1,(size_t)n,stderr)!=(size_t)n) break;
}

static int original(char **argv) {
    log_cache("BYPASS",NULL);
    argv[0]=driver;
    execv(driver,argv);
    return 69;
}

static int python_cache(int argc,char **argv) {
    char script[PATH_MAX];
    char **args=calloc(argc+5,sizeof *args);
    if (*python && args && join(script,root,"tools/kun_cache.py")) {
        args[0]=python;
        args[1]="-I"; args[2]="-B"; args[3]="-S"; args[4]=script;
        for (int i=2;i<argc;i++) args[i+3]=argv[i];
        execv(python,args);
    }
    free(args);
    return original(argv);
}

int main(int argc,char **argv) {
    /* Invocation: kun-launch run [flags] file.kun [-- args] */
    if (argc<2 || strcmp(argv[1],"run")) return 64;
    ssize_t n=readlink("/proc/self/exe",root,sizeof root-1);
    if (n<1 || n>=(ssize_t)sizeof root-1) return 69;
    root[n]=0;
    char *p=strrchr(root,'/');
    if (!p) return 69;
    *p=0;
    p=strrchr(root,'/');
    if (!p) return 69;
    *p=0;
    if (!join(driver,root,"bin/chicken") || !join(vm,root,"seed/egg-system") ||
        !join(unit,root,"bin/kun-unit")) return 69;
    log_enabled=!strcmp(env("KUN_CACHE_LOG"),"1");
    if (*env("EGG_DRIVER_ROOT") || !strcmp(env("KUN_REFERENCE"),"1") ||
        (*env("KUN_NO_CACHE") && strcmp(env("KUN_NO_CACHE"),"0"))) return original(argv);
    int i=2;
    for (;i<argc;++i) {
        if (!strcmp(argv[i],"--checked")) checked=true;
        else if (!strcmp(argv[i],"-O") || !strcmp(argv[i],"--opt")) optimize=true;
        else break;
    }
    if (i>=argc || !suffix(argv[i],".kun") ||
        (i+1<argc && strcmp(argv[i+1],"--"))) return original(argv);
    entry=argv[i];
    for (int j=0;j<3;j++) if (fcntl(j,F_GETFD)<0) return original(argv);
    interpreter();
    if (!start_sha()) return python_cache(argc,argv);
    char key[65];
    struct stat before;
    if (!fingerprint(key,&before) || !safe_cache() || !prepare_paths(key))
        return original(argv);
    int fd=open(cache,O_TMPFILE | O_RDWR | O_CLOEXEC,0600);
    if (fd<0) return original(argv);
    if (hit(key)) log_cache("HIT",key);
    else {
        log_cache("MISS",key);
        int rc=publish(key,&before);
        if (rc<0) return original(argv);
        if (rc) return rc;
    }
    char **args=calloc(argc+1,sizeof *args);
    if (!args) return original(argv);
    args[0]=vm;
    args[1]=obj;
    for (int j=i+2;j<argc;j++) args[j-i]=argv[j];
    /* After this point, never rerun the guest, even if reporting fails. */
    int rc=spawn_wait(args,-1,-1,fd,false);
    free(args);
    report(fd);
    close(fd);
    return rc<0 ? 69 : rc;
}
