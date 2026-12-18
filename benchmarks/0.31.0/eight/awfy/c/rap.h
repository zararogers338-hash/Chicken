/* A recursive-descent parser for the AWFY RAP test. Builds all nodes and
 * object keys, and retains the scalar source slices (including escapes).
 * It does not provide a general-purpose JSON/Unicode conversion API. */
static char *rap;
static size_t rap_size;
typedef struct {
    const char *bytes;
    size_t size;
} Slice;
typedef struct JNode JNode;
struct JNode {
    char kind;
    Slice key, source;
    size_t count;
    JNode *first, *next;
};
typedef struct {
    const char *p;
    JNode *pool;
    size_t used;
} Parser;

static void load_rap(void) {
    FILE *input = fopen("rap.json", "rb");
    if (!input || fseek(input,0,SEEK_END)) abort();
    long n = ftell(input);
    if (n <= 0 || n > 65536) abort();
    rap_size = (size_t)n;
    rewind(input);
    rap = allocate(rap_size+1,1);
    if (fread(rap,1,rap_size,input) != rap_size || fclose(input)) abort();
}

static void white(Parser *s) {
    while (*s->p==' ' || *s->p=='\t' || *s->p=='\n' || *s->p=='\r') s->p++;
}

static Slice json_string(Parser *s) {
    if (*s->p != '"') abort();
    const char *start = ++s->p;
    while (*s->p != '"') {
        unsigned char ch = (unsigned char)*s->p++;
        if (ch < 32) abort();
        if (ch == '\\') {
            ch = (unsigned char)*s->p++;
            if (ch == 'u') {
                for (int i=0;i<4;i++) if (!isxdigit((unsigned char)*s->p++)) abort();
            } else if (!ch || !strchr("\"\\/bfnrt", ch)) abort();
        }
    }
    size_t len = (size_t)(s->p-start);
    s->p++;
    return (Slice){start,len};
}

static void digits(Parser *s) {
    if (!isdigit((unsigned char)*s->p)) abort();
    do { ++s->p; } while (isdigit((unsigned char)*s->p));
}

static void json_number(Parser *s) {
    if (*s->p=='-') ++s->p;
    if (*s->p=='0') ++s->p;
    else digits(s);
    if (*s->p=='.') {
        ++s->p;
        digits(s);
    }
    if (*s->p=='e' || *s->p=='E') {
        ++s->p;
        if (*s->p=='-' || *s->p=='+') ++s->p;
        digits(s);
    }
}

static JNode *json_value(Parser *s, unsigned depth) {
    white(s);
    if (depth>128 || s->used >= rap_size/2+2) abort();
    JNode *item = s->pool + s->used++;
    const char *start = s->p;
    char ch = *start;
    item->kind = ch;
    if (ch=='{' || ch=='[') {
        JNode **end = &item->first;
        char close = ch=='{' ? '}' : ']';
        ++s->p;
        white(s);
        if (*s->p!=close) {
            for (;;) {
                Slice name={0};
                if (ch=='{') {
                    name=json_string(s);
                    white(s);
                    if (*s->p++!=':') abort();
                }
                JNode *child=json_value(s,depth+1);
                child->key = name;
                *end=child;
                end=&child->next;
                item->count++;
                white(s);
                if (*s->p!=',') break;
                ++s->p;
                white(s);
            }
        }
        if (*s->p++ != close) abort();
    } else if (ch=='"') {
        json_string(s);
    } else if (ch=='t' || ch=='f' || ch=='n') {
        const char *word=ch=='t' ? "true" : ch=='f' ? "false" : "null";
        size_t n=strlen(word);
        if (strncmp(s->p,word,n)) abort();
        s->p+=n;
    } else {
        json_number(s);
        item->kind='#';
    }
    item->source=(Slice){start,(size_t)(s->p-start)};
    return item;
}

static JNode *field(JNode *obj,const char *key) {
    size_t n=strlen(key);
    for (JNode *i=obj->first;i;i=i->next)
        if (i->key.size==n && !memcmp(i->key.bytes,key,n)) return i;
    return NULL;
}

static int json_bench(int size) {
    (void)size;
    Parser parser={rap,allocate(rap_size/2+2,sizeof(JNode)),0};
    JNode *doc=json_value(&parser,0);
    white(&parser);
    if (parser.p != rap+rap_size || doc->kind!='{') abort();
    JNode *head=field(doc,"head"), *ops=field(doc,"operations");
    if (!head || head->kind!='{' || !ops || ops->kind!='[') abort();
    int count=(int)ops->count;
    expose(doc);
    free(parser.pool);
    return count;
}
