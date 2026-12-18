/* 0.27 in-memory named tables. The public ABI contains no host pointers.
 * Cell slices refer to owned, NUL-terminated UTF-8 text; comparisons use lengths. */
#define _GNU_SOURCE
#include <errno.h>
#include <math.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>
#include "handles.h"

struct result { long value; unsigned long written; };
extern long kun_num_copy(const double *,size_t,size_t);
extern int kun27_visit_csv(const unsigned char *,size_t,int,
                           int (*)(void *,const unsigned char *,unsigned,
                                   const unsigned *,const unsigned *),
                           void *,char *,size_t);

enum {
    LIMIT=65536, MAX_COLUMNS=256, MAX_ROWS=4194304, MAX_TABLES=64,
    MAX_BYTES=256*1024*1024, MAX_NAME=4096,
    READ=1, PARSE, CLOSE, ROWS, COLUMNS, COLUMN, NAME, CELL, VALUE,
    FILTER_GE, WHERE, GROUP_SUM, GROUP_COUNT, GROUP_MEAN,
    SUM, MINIMUM, MAXIMUM, MEAN, ERROR_TEXT, INVALID, NAME_DATA, CELL_DATA
};

struct slice { const unsigned char *ptr; unsigned size; };
struct field { unsigned offset, size; };
struct table {
    unsigned id, cols, records; /* records includes the header */
    struct field *fields;
    unsigned char *bytes;
    size_t capacity, used, allocated;
};

static struct table *tables[MAX_TABLES];
static unsigned sequence;
static pid_t owner;
static char reason[256];
static size_t charged;

static struct result scalar(long v) { return (struct result){v,0}; }
static int problem(const char *text) {
    snprintf(reason,sizeof reason,"%s",text);
    return -1;
}
static struct result fail(const char *text) { return scalar(problem(text)); }
static void *resize_block(void *ptr,size_t old,size_t size) {
    if (size>MAX_BYTES-(charged-old)) {
        problem("table memory limit exceeded");
        return NULL;
    }
    void *q=realloc(ptr,size);
    if (!q) {problem("out of memory");return NULL;}
    charged=charged-old+size;
    return q;
}
static void release(void *ptr,size_t size) {
    if (ptr) {free(ptr);charged-=size;}
}
static void destroy(struct table *t) {
    if (!t) return;
    release(t->fields,t->capacity);
    release(t->bytes,t->allocated);
    free(t);
}
static struct slice field(const struct table *t,unsigned row,unsigned col) {
    struct field f=t->fields[(size_t)row*t->cols+col];
    return (struct slice){t->bytes+f.offset,f.size};
}
static int same(struct slice a,struct slice b) {
    return a.size==b.size && !memcmp(a.ptr,b.ptr,a.size);
}
static int find_col(const struct table *t,struct slice name) {
    for (unsigned j=0;j<t->cols;++j)
        if (same(field(t,0,j),name)) return (int)j;
    return problem("unknown table column");
}
static size_t expanded(size_t current,size_t need) {
    size_t next=current?current:256;
    while (next<need) next*=2;
    return next;
}
static int append(struct table *t,unsigned cols,const struct slice *values) {
    if (!cols || cols>MAX_COLUMNS) return problem("expected 1 to 256 columns");
    if (!t->records) {
        for (unsigned j=0;j<cols;++j) {
            if (!values[j].size || values[j].size>MAX_NAME ||
                memchr(values[j].ptr,0,values[j].size))
                return problem("invalid column name");
            for (unsigned k=0;k<j;++k)
                if (same(values[j],values[k])) return problem("duplicate column name");
        }
        t->cols=cols;
    } else if (cols!=t->cols) {
        snprintf(reason,sizeof reason,"record %u: expected %u columns, got %u",
                 t->records+1,t->cols,cols);
        return -1;
    }
    if (t->records>MAX_ROWS) return problem("table row limit exceeded");
    size_t end=t->used;
    for (unsigned j=0;j<cols;++j) end+=values[j].size+1;
    if (end>t->allocated) {
        size_t size=expanded(t->allocated,end);
        void *p=resize_block(t->bytes,t->allocated,size);
        if (!p) return -1;
        t->allocated=size;
        t->bytes=p;
    }
    size_t need=(size_t)(t->records+1)*cols*sizeof *t->fields;
    if (need>t->capacity) {
        size_t size=expanded(t->capacity,need);
        void *p=resize_block(t->fields,t->capacity,size);
        if (!p) return -1;
        t->capacity=size;
        t->fields=p;
    }
    struct field *out=t->fields+(size_t)t->records*cols;
    for (unsigned j=0;j<cols;++j) {
        out[j]=(struct field){(unsigned)t->used,values[j].size};
        memcpy(t->bytes+t->used,values[j].ptr,values[j].size);
        t->used+=values[j].size;
        t->bytes[t->used++]=0;
    }
    ++t->records;
    return 0;
}
static int csv_row(void *ctx,const unsigned char *record,unsigned count,
                   const unsigned *starts,const unsigned *lengths) {
    if (count>MAX_COLUMNS) return problem("CSV has more than 256 columns");
    struct slice values[MAX_COLUMNS];
    for (unsigned i=0;i<count;++i)
        values[i]=(struct slice){record+starts[i],lengths[i]};
    return append(ctx,count,values);
}
static int copy_row(struct table *dest,const struct table *src,unsigned row) {
    struct slice values[MAX_COLUMNS];
    for (unsigned j=0;j<src->cols;++j) values[j]=field(src,row,j);
    return append(dest,src->cols,values);
}

/* Accept decimal numbers, excluding whitespace, hexadecimal and nonfinite
 * extensions recognized by strtod. Every cell carries a trailing NUL. */
static int number(const struct table *t,unsigned row,unsigned col,double *out) {
    struct slice s=field(t,row,col);
    const char *p=(const char *)s.ptr;
    const char *q=p+(*p=='+' || *p=='-');
    if ((*q>='0' && *q<='9') || *q=='.') {
        char *end;
        errno=0;
        double v=strtod(p,&end);
        if (end==p+s.size && isfinite(v) && !(errno==ERANGE && v==0) &&
            !(q[0]=='0' && (q[1]=='x' || q[1]=='X'))) {
            *out=v;
            return 0;
        }
    }
    snprintf(reason,sizeof reason,"row %u column %u: expected finite decimal",row-1,col);
    return -1;
}
static int filter(struct table *out,const struct table *t,unsigned op,unsigned col,
                  double threshold,struct slice text) {
    if (op==FILTER_GE && !isfinite(threshold)) return problem("nonfinite filter bound");
    if (copy_row(out,t,0)) return -1;
    for (unsigned i=1;i<t->records;++i) {
        if (op==FILTER_GE) {
            double value;
            if (number(t,i,col,&value)) return -1;
            if (value<threshold) continue;
        } else if (!same(field(t,i,col),text)) continue;
        if (copy_row(out,t,i)) return -1;
    }
    return 0;
}
struct group { unsigned row, count; double sum; };
static uint64_t hash_key(struct slice s) {
    uint64_t h=UINT64_C(14695981039346656037);
    for (unsigned i=0;i<s.size;++i) h=(h^s.ptr[i])*UINT64_C(1099511628211);
    return h^(h>>32);
}
static int group_rows(struct table *out,const struct table *t,unsigned op,
                      unsigned key,struct slice colname) {
    struct slice header[2]={field(t,0,key),colname};
    int col=0;
    if (op==GROUP_COUNT) {
        header[1]=(struct slice){(const unsigned char *)"count",5};
        if (same(header[0],header[1]))
            header[1]=(struct slice){(const unsigned char *)"_count",6};
    } else {
        col=find_col(t,colname);
        if (col<0) return -1;
        if ((unsigned)col==key) return problem("key and value must be distinct columns");
    }
    if (append(out,2,header)) return -1;
    unsigned rows=t->records-1, size=2;
    if (!rows) return 0;
    while (size<rows*2) size*=2;
    size_t slotbytes=size*sizeof(unsigned), groupbytes=rows*sizeof(struct group);
    unsigned *slots=resize_block(NULL,0,slotbytes);
    if (!slots) return -1;
    struct group *groups=resize_block(NULL,0,groupbytes);
    if (!groups) {release(slots,slotbytes);return -1;}
    memset(slots,0,slotbytes);
    unsigned used=0;
    int rc=-1;
    for (unsigned i=1;i<=rows;++i) {
        struct slice name=field(t,i,key);
        unsigned slot=hash_key(name)&(size-1);
        unsigned probes=0;
        while (slots[slot]) {
            if (same(name,field(t,groups[slots[slot]-1].row,key))) break;
            if (++probes>1024) {problem("too many colliding group keys");goto done;}
            slot=(slot+1)&(size-1);
        }
        if (!slots[slot]) {
            groups[used]=(struct group){i,0,0.0};
            slots[slot]=++used;
        }
        struct group *g=groups+slots[slot]-1;
        ++g->count;
        if (op!=GROUP_COUNT) {
            double x;
            if (number(t,i,(unsigned)col,&x)) goto done;
            g->sum+=x;
            if (!isfinite(g->sum)) {problem("group sum overflow");goto done;}
        }
    }
    for (unsigned i=0;i<used;++i) {
        struct group g=groups[i];
        double x=op==GROUP_COUNT ? g.count : op==GROUP_MEAN ? g.sum/g.count : g.sum;
        char buf[48];
        int n=snprintf(buf,sizeof buf,"%.17g",x);
        if (n<0 || (size_t)n>=sizeof buf) {problem("number formatting failed");goto done;}
        struct slice values[2]={field(t,g.row,key),{(const unsigned char *)buf,(unsigned)n}};
        if (append(out,2,values)) goto done;
    }
    rc=0;
done:
    release(groups,groupbytes);
    release(slots,slotbytes);
    return rc;
}
static struct result real_result(unsigned char *buf,double x) {
    memcpy(buf,&x,sizeof x);
    return (struct result){0,sizeof x};
}
static struct result reduce(const struct table *t,unsigned op,unsigned col,
                            unsigned char *buf) {
    double result=0;
    if (t->records==1 && op!=SUM) return fail("empty column");
    for (unsigned i=1;i<t->records;++i) {
        double x;
        if (number(t,i,col,&x)) return scalar(-1);
        if (op==MINIMUM) {
            if (i==1 || x<result) result=x;
        } else if (op==MAXIMUM) {
            if (i==1 || x>result) result=x;
        } else {
            result+=x;
            if (!isfinite(result)) return fail("column sum overflow");
        }
    }
    if (op==MEAN) result/=(t->records-1);
    return real_result(buf,result);
}
static struct result export_column(const struct table *t,unsigned col) {
    size_t n=t->records-1;
    if (!n) return fail("cannot export empty column");
    double *p=resize_block(NULL,0,n*sizeof *p);
    if (!p) return scalar(-1);
    for (unsigned i=0;i<n;++i) {
        if (number(t,i+1,col,&p[i])) {
            release(p,n*sizeof *p);
            return scalar(-1);
        }
    }
    long id=kun_num_copy(p,n,1);
    release(p,n*sizeof *p);
    return id>0 ? scalar(id) : fail("numeric column allocation failed");
}
static struct result text_result(struct slice value,int copy,
                                 unsigned char *buf,size_t cap) {
    if (!copy) return scalar(value.size);
    if (value.size>cap) return fail("output buffer too small");
    memcpy(buf,value.ptr,value.size);
    return (struct result){value.size,value.size};
}

/* Opcode 94. read/parse take raw input. All other requests (except error)
 * carry little-endian id, index and name length (u32), threshold (binary64),
 * name and optional second string. Text is queried twice against immutable
 * data, so unrelated calls cannot steal or overwrite a pending reply. */
struct result kun_table(unsigned op,unsigned arg,unsigned char *buf,unsigned long cap) {
    pid_t pid=getpid();
    if (owner!=pid) {
        for (unsigned i=0;i<MAX_TABLES;++i) {destroy(tables[i]);tables[i]=NULL;}
        owner=pid;
        reason[0]=0;
    }
    if (!buf || cap>LIMIT || op!=94) return fail("bad table request");
    if (arg==ERROR_TEXT) {
        size_t n=strlen(reason);
        if (n>cap) n=cap;
        memcpy(buf,reason,n);
        return (struct result){(long)n,n};
    }
    reason[0]=0;
    if (arg==INVALID || arg<READ || arg>CELL_DATA) return fail("bad table arguments");
    struct table *src=NULL;
    int col=-1;
    double threshold=0;
    struct slice extra={0};
    if (arg!=READ && arg!=PARSE) {
        if (cap<20) return fail("truncated table request");
        unsigned id,index,length;
        memcpy(&id,buf,4);
        if (!kun_id_has(id, KUN_TABLE)) return fail("invalid or closed table");
        memcpy(&index,buf+4,4);
        memcpy(&length,buf+8,4);
        memcpy(&threshold,buf+12,8);
        if (length>cap-20) return fail("bad column length");
        struct slice key={buf+20,length};
        extra=(struct slice){buf+20+length,(unsigned)(cap-20-length)};
        unsigned i=0;
        while (i<MAX_TABLES && (!tables[i] || tables[i]->id!=id)) ++i;
        if (i==MAX_TABLES) return fail("invalid or closed table");
        src=tables[i];
        if (arg==CLOSE) {destroy(src);tables[i]=NULL;return scalar(0);}
        if (arg==ROWS) return scalar(src->records-1);
        if (arg==COLUMNS) return scalar(src->cols);
        if (arg==NAME || arg==NAME_DATA) {
            if (index>=src->cols) return fail("column index out of range");
            return text_result(field(src,0,index),arg==NAME_DATA,buf,cap);
        }
        col=find_col(src,key);
        if (col<0) return scalar(-1);
        if (arg==CELL || arg==CELL_DATA || arg==VALUE) {
            if (index>=src->records-1) return fail("row index out of range");
            if (arg==VALUE) {
                double x;
                if (number(src,index+1,(unsigned)col,&x)) return scalar(-1);
                return real_result(buf,x);
            }
            return text_result(field(src,index+1,(unsigned)col),arg==CELL_DATA,buf,cap);
        }
        if (arg==COLUMN) return export_column(src,(unsigned)col);
        if (arg>=SUM && arg<=MEAN) return reduce(src,arg,(unsigned)col,buf);
    }

    unsigned slot=0;
    while (slot<MAX_TABLES && tables[slot]) ++slot;
    if (slot==MAX_TABLES || !kun_id_available(sequence)) return fail("table handle limit exceeded");
    struct table *t=calloc(1,sizeof *t);
    if (!t) return fail("out of memory");
    int rc;
    if (arg==READ || arg==PARSE) {
        rc=kun27_visit_csv(buf,cap,arg==PARSE,csv_row,t,reason,sizeof reason);
        if (!rc && !t->records) rc=problem("missing CSV header");
    } else if (arg==WHERE || arg==FILTER_GE) {
        rc=filter(t,src,arg,(unsigned)col,threshold,extra);
    } else {
        rc=group_rows(t,src,arg,(unsigned)col,extra);
    }
    if (rc) {destroy(t);return scalar(-1);}
    t->id=kun_new_id(KUN_TABLE, &sequence);
    tables[slot]=t;
    return scalar(t->id);
}
