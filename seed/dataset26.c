/* 0.26 streaming readers. All offsets point inside a bounded input block or
 * the current record. No per-file document tree, no guest pointer retention. */
#define _GNU_SOURCE
#include <stdint.h>
#include <stddef.h>
#include <stdbool.h>
#include <limits.h>
#include <string.h>
#include <stdlib.h>
#include <stdio.h>
#include <unistd.h>
#include <fcntl.h>
#include <sys/stat.h>
#include <errno.h>

struct result { long value; unsigned long written; };
extern int kun26_pointer(const unsigned char *, size_t);
extern int kun26_select(const unsigned char *,size_t,const unsigned char *,size_t,
                        unsigned,unsigned char *,size_t,size_t *,int64_t *);
extern void *kun26_document(const unsigned char *,size_t);
extern int kun26_lookup(const void *,const unsigned char *,size_t,unsigned,
                        unsigned char *,size_t,size_t *,int64_t *);
extern void kun26_free(void *);

enum { LIMIT=65536, CHANNELS=16, COLS=4096, LINES=75, ARRAY=76, CSV=77 };
struct stream {
    unsigned handle, type;
    int fd;
    int64_t rows;
    bool done, broken, at_row, started, last;
    unsigned n, off, end, cols;
    unsigned char block[LIMIT], record[LIMIT+2];
    unsigned starts[COLS], sizes[COLS];
    void *doc;
};
static struct stream *readers[CHANNELS];
static unsigned sequence;
static pid_t owner;
static char reason[256];
static unsigned char reply[LIMIT];
static size_t reply_n;
static unsigned reply_owner;

static struct result scalar(long v) { return (struct result){v,0}; }
static struct result error(const struct stream *s,const char *msg) {
    if (s) snprintf(reason,sizeof reason,"record %lld: %s",
                    (long long)s->rows+(s->at_row?0:1),msg);
    else snprintf(reason,sizeof reason,"%s",msg);
    return scalar(-1);
}
static void dispose(unsigned i) {
    struct stream *s=readers[i];
    if (!s) return;
    close(s->fd);
    if (s->doc) kun26_free(s->doc);
    free(s);
    readers[i]=NULL;
}
static struct result open_stream(unsigned op, const unsigned char *data, size_t n) {
    char name[4096];
    if (!n || n>=sizeof name || memchr(data,0,n)) return error(NULL,"invalid file name");
    unsigned i=0;
    while (i<CHANNELS && readers[i]) ++i;
    if (i==CHANNELS || sequence==65535) return error(NULL,"reader limit reached");
    memcpy(name,data,n); name[n]=0;
    int fd=open(name,O_RDONLY|O_CLOEXEC|O_NOFOLLOW|O_NONBLOCK|O_NOCTTY);
    if (fd<0) return error(NULL,"cannot open dataset");
    struct stat st;
    if (fstat(fd,&st) || !S_ISREG(st.st_mode)) { close(fd);return error(NULL,"expected regular file"); }
    struct stream *s=calloc(1,sizeof *s);
    if (!s) { close(fd); return error(NULL,"out of memory"); }
    readers[i]=s;
    s->type=op;
    s->fd=fd;
    s->handle=++sequence;
    return scalar(s->handle);
}
static int refill(struct stream *s) {
    if (s->off<s->end) return 1;
    if (s->fd<0) return 0; /* private in-memory CSV reader */
    ssize_t n;
    do n=read(s->fd,s->block,sizeof s->block);while(n<0 && errno==EINTR);
    if (n<0) return -1;
    s->off=0;s->end=(unsigned)n;
    return n>0;
}
static int next_byte(struct stream *s) {
    if (s->off==s->end) {
        int status=refill(s);
        if (status<=0) return status-1; /* -1 EOF, -2 error */
    }
    return s->block[s->off++];
}

static int broken(struct stream *s,const char *msg) {
    s->broken=true;
    error(s,msg);
    return -1;
}
static int line(struct stream *s) {
    while (1) {
        int status=refill(s);
        if (status<0) return broken(s,"read failed");
        if (!status) {
            if (!s->n) return 0;
            break;
        }
        const unsigned char *start=s->block+s->off;
        const unsigned char *nl=memchr(start,'\n',s->end-s->off);
        size_t n=nl?(size_t)(nl-start):s->end-s->off;
        if (n>LIMIT+1-s->n) return broken(s,"record exceeds 65536 bytes");
        memcpy(s->record+s->n,start,n);
        s->n+=n; s->off+=n;
        if (nl) {
            ++s->off;
            if (s->n && s->record[s->n-1]=='\r') --s->n;
            break;
        }
    }
    if (!s->n) return broken(s,"empty JSON line");
    if (s->n>LIMIT) return broken(s,"record exceeds 65536 bytes");
    return 1;
}
static int significant(struct stream *s) {
    int c;
    do c=next_byte(s);while(c==' ' || c=='\r' || c=='\n' || c=='\t');
    return c;
}
static int finish_array(struct stream *s) {
    int c=significant(s);
    if (c!=-1) return broken(s,c==-2?"read failed":"trailing data after array");
    s->last=true;
    return 0;
}
static int element(struct stream *s) {
    if (s->last) return 0;
    int c=significant(s);
    if (!s->started) {
        s->started=true;
        if (c!='[') return broken(s,"expected a JSON array");
        c=significant(s);
        if (c==']') return finish_array(s);
    }
    if (c==',' || c==']') return broken(s,"missing array element");
    bool quoted=false,escape=false;
    unsigned depth=0, spaces=0;
    while (c>=0) {
        if (!quoted && !depth && (c==',' || c==']')) {
            if (!s->n) return broken(s,"missing array element");
            if (c==']' && finish_array(s)<0) return -1;
            return 1;
        }
        if (!quoted && !depth && (c==' ' || c=='\r'||c=='\t'||c=='\n')) {
            spaces=1;
            c=next_byte(s);continue;
        }
        if (spaces) return broken(s,"expected comma after array element");
        if (s->n>=LIMIT) return broken(s,"record exceeds 65536 bytes");
        s->record[s->n++]=(unsigned char)c;
        if (quoted) {
            if (escape) escape=false;
            else if (c=='\\') escape=true;
            else if (c=='"') quoted=false;
        } else if (c=='"') quoted=true;
        else if (c=='{' || c=='[') ++depth;
        else if (c=='}' || c==']') {
            if (!depth) return broken(s,"unmatched closing delimiter");
            --depth;
        }
        c=next_byte(s);
    }
    return broken(s,c==-2?"read failed":"unterminated JSON array");
}
static bool valid_text(const unsigned char *s,unsigned n) {
    for (unsigned i=0;i<n;) {
        unsigned a=s[i++];
        if (a<128) continue;
        if (a<194 || a>244) return false;
        unsigned count=a<224?1:a<240?2:3;
        if (count>n-i || (a==224 && s[i]<160) || (a==237 && s[i]>=160) ||
            (a==240 && s[i]<144) || (a==244 && s[i]>=144)) return false;
        while (count--) if ((s[i++]&192)!=128) return false;
    }
    return true;
}
static int csv_record(struct stream *s) {
    int c=next_byte(s);
    if (c==-1) return 0;
    if (!s->started) {
        s->started=true;
        if (c==239) {
            int b=next_byte(s), d=next_byte(s);
            if (b==187 && d==191) {
                c=next_byte(s);
                if (c==-1) return 0;
            } else {
                if (b<0 || d<0) return broken(s,"invalid UTF-8");
                s->record[s->n++]=239; s->record[s->n++]=(unsigned char)b; c=d;
            }
        }
    }
    enum { INITIAL, INSIDE, ESCAPED, PLAIN } state=s->n?PLAIN:INITIAL;
    unsigned start=0,total=s->n;
    s->cols=0;
    for (;;) {
        if (c==-2) return broken(s,"read failed");
        if (state!=INSIDE && (c==-1 || c==',' || c=='\r' || c=='\n')) {
            if (s->cols==COLS) return broken(s,"CSV column limit exceeded");
            if (!valid_text(s->record+start,s->n-start)) return broken(s,"invalid UTF-8");
            s->starts[s->cols]=start;
            s->sizes[s->cols++]=s->n-start;
            start=s->n;
            state=INITIAL;
            if (c=='\r' && next_byte(s)!='\n') return broken(s,"expected LF after CR");
            if (c!=',') return 1;
        } else if (c==-1) return broken(s,"unterminated CSV field");
        else if (c=='"') {
            if (state==PLAIN) return broken(s,"quote in unquoted CSV field");
            if (state==ESCAPED) s->record[s->n++]='"';
            state=state==INSIDE?ESCAPED:INSIDE;
        } else {
            if (state==ESCAPED) return broken(s,"text after closing quote");
            if (state==INITIAL) state=PLAIN;
            s->record[s->n++]=(unsigned char)c;
        }
        if (++total>LIMIT) return broken(s,"record exceeds 65536 bytes");
        c=next_byte(s);
    }
}
static int advance(struct stream *s) {
    if (s->broken) return broken(s,"reader failed; close and reopen");
    s->at_row=false;
    if (s->doc) {kun26_free(s->doc);s->doc=NULL;}
    if (s->done) return 0;
    s->n=0;
    int status=s->type==CSV?csv_record(s):s->type==ARRAY?element(s):line(s);
    if (!status) s->done=true;
    return status;
}

static const char *why(int rc) {
    switch (rc) {
        case -2:return "invalid JSON pointer";
        case -3:return "missing JSON field";
        case -4:return "wrong type or integer out of range";
        case -5:return "value too large";
        default:return "invalid JSON or document limit exceeded";
    }
}
static int integer(const unsigned char *p,unsigned n,int64_t *out) {
    bool neg=n>0 && *p=='-';
    if (n<=neg) return 0;
    uint64_t t=0,limit=neg?UINT64_C(1)<<63:INT64_MAX;
    for (unsigned i=neg;i<n;i++) {
        unsigned d=(unsigned)p[i]-48;
        if (d>9 || t>(limit-d)/10) return 0;
        t=t*10+d;
    }
    *out=neg?(t==(UINT64_C(1)<<63)?INT64_MIN:-(int64_t)t):(int64_t)t;
    return 1;
}
static struct result send_number(unsigned char *buf,int64_t n) {
    uint64_t x=n<0?(UINT64_C(1)<<63)|~(uint64_t)n:(uint64_t)n;
    memcpy(buf,&x,8);
    return (struct result){0,8};
}
static struct result sum(struct stream *s,const unsigned char *path,size_t plen,
                         unsigned col,unsigned char *buf) {
    int64_t total=0;
    int rc;
    while ((rc=advance(s))==1) {
        int64_t n=0;
        if (s->type==CSV) {
            if (col>=s->cols) return scalar(broken(s,"missing CSV column"));
            if (!integer(s->record+s->starts[col],s->sizes[col],&n))
                return scalar(broken(s,"invalid CSV integer"));
        } else {
            size_t used=0;
            int err=kun26_select(s->record,s->n,path,plen,3,NULL,0,&used,&n);
            if (err) return scalar(broken(s,why(err)));
        }
        if (__builtin_add_overflow(total,n,&total)) return scalar(broken(s,"integer sum overflow"));
        ++s->rows;
    }
    if (rc<0) return scalar(-1);
    return send_number(buf,total);
}
struct result kun_dataset(unsigned op,unsigned arg,unsigned char *buf,unsigned long cap) {
    if (!buf || cap>LIMIT) return error(NULL,"invalid request");
    pid_t pid=getpid();
    if (owner!=pid) {
        for (unsigned i=0;i<CHANNELS;i++) dispose(i);
        owner=pid; reply_owner=0; reason[0]=0;
    }
    /* The two halves of a lookup must be adjacent. Invalidate a pending
     * response before another operation can reuse the shared buffer. */
    if (op!=86) reply_owner=0;
    if (op>=90 && op<=92) {
        /* One full validated scan. Path and source share one input packet. */
        if (cap<8 || arg>cap-8) return scalar(-2);
        size_t n=cap-8-arg, len=0;
        int64_t value=0;
        int rc=kun26_select(buf+8,n,buf+8+n,arg,op==90?3:op==91?2:1,reply,LIMIT,&len,&value);
        if (rc) return scalar(rc);
        if (op==90) return send_number(buf,value);
        if (len>cap) return scalar(-5);
        memcpy(buf,reply,len);
        return (struct result){(long)len,len};
    }
    if (op==81) {
        size_t n=strlen(reason);
        if (n>cap) n=cap;
        memcpy(buf,reason,n);
        return (struct result){(long)n,n};
    }
    reason[0]=0;
    if (op>=LINES && op<=CSV) return open_stream(op,buf,cap);
    unsigned i=0;
    while (i<CHANNELS && (!readers[i] || readers[i]->handle!=arg)) ++i;
    if (i==CHANNELS) return error(NULL,"invalid or closed reader");
    struct stream *s=readers[i];
    if (op==80) { dispose(i); return scalar(0); }
    if (op==79) return scalar(s->rows);
    if (op==78) {
        int rc=advance(s);
        if (rc!=1) return scalar(rc);
        if (s->type!=CSV) {
            s->doc=kun26_document(s->record,s->n);
            if (!s->doc) return scalar(broken(s,"invalid JSON, memory or document limit exceeded"));
        }
        s->at_row=true;
        ++s->rows;
        return scalar(1);
    }
    if (op==86) {
        if (arg!=reply_owner || reply_n>cap) return error(s,"no pending result");
        reply_owner=0;
        memcpy(buf,reply,reply_n);
        return (struct result){(long)reply_n,reply_n};
    }
    if (op==89 && s->type==CSV && s->at_row) return scalar(s->cols);
    if (cap<8) return error(s,"incomplete dataset request");
    unsigned col=(unsigned)buf[0]+((unsigned)buf[1]<<8);
    const unsigned char *path=buf+8;
    size_t plen=cap-8;
    if (op==87 || op==88) {
        if (s->type!=CSV) return error(s,"expected CSV reader");
        if (op==88) return sum(s,NULL,0,col,buf);
        if (!s->at_row || col>=s->cols) return error(s,"missing CSV column");
        reply_n=s->sizes[col];
        memcpy(reply,s->record+s->starts[col],reply_n);
        reply_owner=arg;
        return scalar((long)reply_n);
    }
    if (op<82 || op>85 || s->type==CSV) return error(s,"expected JSON reader");
    if (!kun26_pointer(path,plen)) return error(NULL,"invalid JSON pointer");
    if (op==82) return sum(s,path,plen,0,buf);
    if (!s->at_row || !s->doc) return error(s,"no current record");
    int64_t n=0;
    int rc=kun26_lookup(s->doc,path,plen,op==83?3:op==84?1:2,reply,sizeof reply,&reply_n,&n);
    if (rc) return error(s,why(rc));
    if (op==83) return send_number(buf,n);
    reply_owner=arg;
    return scalar((long)reply_n);
}

/* std.table shares the exact CSV grammar without using a guest reader handle.
 * Borrowed slices are valid only during the callback. Preserve dataset.error. */
int kun27_visit_csv(const unsigned char *source,size_t n,int memory,
                    int (*visit)(void *,const unsigned char *,unsigned,
                                 const unsigned *,const unsigned *),
                    void *ctx,char *msg,size_t limit) {
    struct stream *s=calloc(1,sizeof *s);
    if (!s) { snprintf(msg,limit,"out of memory"); return -1; }
    s->fd=-1;
    s->type=CSV;
    if (memory) {
        if (n>sizeof s->block) { free(s);snprintf(msg,limit,"CSV input too long");return -1; }
        memcpy(s->block,source,n);
        s->end=(unsigned)n;
    } else {
        char path[4096];
        struct stat st;
        if (n && n<sizeof path && !memchr(source,0,n)) {
            memcpy(path,source,n);
            path[n]=0;
            s->fd=open(path,O_RDONLY|O_CLOEXEC|O_NOFOLLOW|O_NONBLOCK|O_NOCTTY);
        }
        if (s->fd<0 || fstat(s->fd,&st) || !S_ISREG(st.st_mode)) {
            if (s->fd>=0) close(s->fd);
            free(s);
            snprintf(msg,limit,"expected readable regular CSV file");
            return -1;
        }
    }
    char old[sizeof reason];
    memcpy(old,reason,sizeof old);
    int rc;
    while ((rc=advance(s))==1) {
        if (visit(ctx,s->record,s->cols,s->starts,s->sizes)) {rc=-2;break;}
        ++s->rows;
    }
    if (rc==-1) snprintf(msg,limit,"%s",reason);
    memcpy(reason,old,sizeof old);
    if (s->fd>=0 && close(s->fd) && !rc) {
        snprintf(msg,limit,"error closing CSV file");
        rc=-1;
    }
    free(s);
    return rc;
}
