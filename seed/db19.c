/* Kun 0.19. SQLite is loaded on the first db.open. No SQLite symbols are
 * needed to start the VM, compile a program or run an unrelated module.
 * The four-byte little-endian prefix is an opaque number, never an address.
 * One VM runs on one thread. Each task has its own process and handle table. */
#include <dlfcn.h>
#include <limits.h>
#include <sqlite3.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <sys/types.h>
#include <unistd.h>
#include "handles.h"

struct result { long value; unsigned long written; };
enum {
    DB_OPEN = 48, DB_CLOSE, DB_EXEC, DB_PREPARE, DB_FINALIZE, DB_RESET,
    DB_NUMBER, DB_BYTES, DB_NULL, DB_STEP, DB_TYPE, DB_INT, DB_TEXT,
    DB_META, DB_ERROR, DB_BAD
};
enum { MAX_CONNECTIONS = 16, MAX_STATEMENTS = 128, MAX_PARAMS = 128,
       MAX_PACKET = 65536, NAME_FIELD = 0x4000, ALTERNATE = 0x8000 };

#define API(X) \
    X(open_v2) X(close) X(errmsg) X(busy_timeout) X(limit) X(changes) \
    X(last_insert_rowid) X(prepare_v2) X(finalize) X(step) X(reset) \
    X(clear_bindings) X(bind_parameter_count) X(bind_int64) X(bind_double) \
    X(bind_text) X(bind_blob) X(bind_null) X(column_count) X(column_type) \
    X(column_name) X(column_text) X(column_int64) X(column_double) \
    X(column_blob) X(column_bytes)

#define DECL(name) __typeof__(sqlite3_##name) *name;
static struct { API(DECL) } sql;
#undef DECL

static void *library;
static char last_error[512];
static pid_t owner;
static unsigned serial;

struct connection {
    unsigned id;
    sqlite3 *handle;
};
struct statement {
    unsigned id;
    sqlite3_stmt *handle;
    sqlite3 *db;
    unsigned parameters;
    unsigned char bound[MAX_PARAMS];
    enum { READY, ROW, DONE, FAILED } state;
};
static struct connection connections[MAX_CONNECTIONS];
static struct statement statements[MAX_STATEMENTS];

static struct result number(long value) {
    return (struct result){value, 0};
}
static struct result fail(int code, const char *description) {
    snprintf(last_error, sizeof last_error, "%s", description ? description : "SQLite error");
    return number(-(long)code);
}
static struct result sqlite_failure(sqlite3 *db, int code) {
    return fail(code, db ? sql.errmsg(db) : "SQLite allocation failure");
}
static struct result misuse(const char *description) {
    return fail(SQLITE_MISUSE, description);
}
static struct result copy_bytes(unsigned char *buf, unsigned long capacity,
                                const void *value, unsigned long size) {
    if (size > capacity) return fail(SQLITE_TOOBIG, "cell exceeds receive buffer");
    if (size && !value) return fail(SQLITE_NOMEM, "SQLite allocation failure");
    if (size) memcpy(buf, value, size);
    return (struct result){(long)size, size};
}
static int load_sqlite(void) {
    if (library) return 1;
    void *lib = dlopen("libsqlite3.so.0", RTLD_NOW | RTLD_LOCAL);
    if (!lib) return 0;
#define LOAD(name) do { \
        sql.name = (__typeof__(sql.name))dlsym(lib, "sqlite3_" #name); \
        if (!sql.name) { dlclose(lib); return 0; } \
    } while (0);
    API(LOAD)
#undef LOAD
    library = lib;
    return 1;
}

/* SQLite permits arbitrary octets even in a TEXT column. Report malformed
 * data rather than handing the user a truncated or silently repaired string. */
static int utf8(const unsigned char *p, size_t n) {
    while (n) {
        unsigned c = *p++;
        --n;
        if (c < 128) continue;
        if (c < 194 || c > 244) return 0;
        unsigned count = c < 224 ? 1 : c < 240 ? 2 : 3;
        if (n < count || (c == 224 && p[0] < 160) || (c == 237 && p[0] > 159)
            || (c == 240 && p[0] < 144) || (c == 244 && p[0] > 143)) return 0;
        n -= count;
        while (count--) if ((*p++ & 192) != 128) return 0;
    }
    return 1;
}

static struct connection *connection(unsigned id) {
    if (id && !kun_id_has(id, KUN_DATABASE)) return NULL;
    for (unsigned i = 0; i < MAX_CONNECTIONS; ++i)
        if (connections[i].id == id) return connections + i;
    return NULL;
}
static struct statement *statement(unsigned id) {
    if (id && !kun_id_has(id, KUN_STATEMENT)) return NULL;
    for (unsigned i = 0; i < MAX_STATEMENTS; ++i)
        if (statements[i].id == id) return statements + i;
    return NULL;
}

static struct result open_db(unsigned char *p, size_t n) {
    char path[4096];
    if (!n || n >= sizeof path || memchr(p, 0, n) || !utf8(p, n))
        return misuse("invalid UTF-8 database path");
    struct connection *c = connection(0);
    if (!c || !kun_id_available(serial)) return fail(SQLITE_FULL, "too many database connections");
    if (!load_sqlite()) return fail(SQLITE_CANTOPEN, "SQLite unavailable: install libsqlite3.so.0");
    memcpy(path, p, n);
    path[n] = 0;
    sqlite3 *db = NULL;
    int rc = sql.open_v2(path, &db, SQLITE_OPEN_READWRITE | SQLITE_OPEN_CREATE |
                         SQLITE_OPEN_PRIVATECACHE | SQLITE_OPEN_NOFOLLOW, NULL);
    if (rc == SQLITE_OK) rc = sql.busy_timeout(db, 1500);
    if (rc != SQLITE_OK) {
        struct result err = sqlite_failure(db, rc);
        if (db) sql.close(db);
        return err;
    }
    sql.limit(db, SQLITE_LIMIT_VARIABLE_NUMBER, MAX_PARAMS);
    sql.limit(db, SQLITE_LIMIT_LENGTH, 16 * 1024 * 1024);
    c->handle = db;
    c->id = kun_new_id(KUN_DATABASE, &serial);
    return number(c->id);
}

/* sqlite3_prepare_v2 parses the first complete statement. Allow whitespace
 * and SQL comments after it, but never step a prefix of a batch. */
static int trailing_comment(const char *p, const char *end) {
    while (p < end) {
        if (*p == ' ' || (*p >= '\t' && *p <= '\r')) { ++p; continue; }
        if (end-p >= 2 && p[0]=='-' && p[1]=='-') {
            p += 2;
            while (p < end && *p != '\n') ++p;
            continue;
        }
        if (end-p >= 2 && p[0]=='/' && p[1]=='*') {
            p += 2;
            while (end-p >= 2 && !(p[0]=='*' && p[1]=='/')) ++p;
            if (end-p < 2) return 0;
            p += 2;
            continue;
        }
        return 0;
    }
    return 1;
}

static struct result sql_command(unsigned op, sqlite3 *db, unsigned char *p, size_t n) {
    if (!n || memchr(p, 0, n) || !utf8(p, n)) return misuse("invalid UTF-8 SQL");
    struct statement *slot = statement(0);
    if (op == DB_PREPARE && (!slot || !kun_id_available(serial)))
        return fail(SQLITE_FULL, "too many live statements");
    const char *tail = NULL;
    sqlite3_stmt *s = NULL;
    int rc = sql.prepare_v2(db, (const char *)p, (int)n, &s, &tail);
    if (rc != SQLITE_OK) return sqlite_failure(db, rc);
    if (!s || !trailing_comment(tail, (const char *)p+n)) {
        sql.finalize(s);
        return misuse("expected exactly one SQL statement");
    }
    unsigned parameters = (unsigned)sql.bind_parameter_count(s);
    if (op == DB_EXEC) {
        if (parameters || sql.column_count(s)) {
            sql.finalize(s);
            return misuse("use db.prepare for parameters or returned rows");
        }
        rc = sql.step(s);
        struct result r = rc == SQLITE_DONE ? number(0) : sqlite_failure(db, rc);
        sql.finalize(s);
        return r;
    }
    *slot = (struct statement){.id = kun_new_id(KUN_STATEMENT, &serial), .handle = s, .db = db, .parameters = parameters};
    return number(slot->id);
}

static struct result bind_value(unsigned op, struct statement *s, unsigned arg,
                                unsigned char *p, size_t n) {
    unsigned index = arg & (ALTERNATE-1);
    if (s->state != READY) return misuse("reset statement before binding");
    if (!index || index > s->parameters || index > MAX_PARAMS)
        return fail(SQLITE_RANGE, "parameter index out of range");
    int rc;
    if (op == DB_NULL) {
        rc = sql.bind_null(s->handle, (int)index);
    } else if (op == DB_NUMBER) {
        if (n != 8) return misuse("invalid numeric packet");
        uint64_t bits;
        memcpy(&bits, p, 8);
        if (arg & ALTERNATE) {
            if (((bits>>52) & 2047) == 2047) return misuse("non-finite real");
            double value;
            memcpy(&value, p, 8);
            rc = sql.bind_double(s->handle, (int)index, value);
        } else {
            sqlite3_int64 value = (sqlite3_int64)(bits & INT64_MAX);
            if (bits >> 63) value = -1 - value;
            rc = sql.bind_int64(s->handle, (int)index, value);
        }
    } else if (arg & ALTERNATE) {
        rc = sql.bind_blob(s->handle, (int)index, p, (int)n, SQLITE_TRANSIENT);
    } else {
        if (!utf8(p,n)) return misuse("invalid UTF-8 text");
        rc = sql.bind_text(s->handle, (int)index, (const char *)p, (int)n, SQLITE_TRANSIENT);
    }
    if (rc != SQLITE_OK) return sqlite_failure(s->db, rc);
    s->bound[index-1] = 1;
    return number(0);
}

static struct result write_int(unsigned char *buf, size_t capacity, sqlite3_int64 value) {
    uint64_t bits = value < 0 ? (uint64_t)(-1 - value) | (UINT64_C(1) << 63) : (uint64_t)value;
    return copy_bytes(buf,capacity,&bits,8);
}
static struct result get_cell(unsigned op, struct statement *s, unsigned arg,
                              unsigned char *buf, size_t capacity) {
    int col = (int)(arg & (NAME_FIELD-1));
    if (col >= sql.column_count(s->handle)) return fail(SQLITE_RANGE, "column index out of range");
    if (op == DB_TEXT && (arg & NAME_FIELD)) {
        const char *name = sql.column_name(s->handle,col);
        if (!name) return fail(SQLITE_NOMEM, "missing column name");
        return copy_bytes(buf,capacity,name,strlen(name));
    }
    if (s->state != ROW) return misuse("no current row");
    int type = sql.column_type(s->handle,col);
    if (op == DB_TYPE) return number(type);
    if (type == SQLITE_NULL) return fail(SQLITE_MISMATCH, "column is NULL");
    if (op == DB_INT && (arg & ALTERNATE)) {
        if (type != SQLITE_FLOAT && type != SQLITE_INTEGER)
            return fail(SQLITE_MISMATCH, "column is not numeric");
        double d = sql.column_double(s->handle,col);
        uint64_t bits;
        memcpy(&bits, &d, 8);
        if (((bits >> 52) & 2047) == 2047) return fail(SQLITE_MISMATCH, "non-finite real");
        return copy_bytes(buf,capacity,&d,8);
    }
    if (op == DB_INT) {
        if (type != SQLITE_INTEGER) return fail(SQLITE_MISMATCH, "column is not an integer");
        return write_int(buf,capacity,sql.column_int64(s->handle,col));
    }
    int blob = (arg & ALTERNATE) != 0;
    if (type != (blob ? SQLITE_BLOB : SQLITE_TEXT))
        return fail(SQLITE_MISMATCH, blob ? "column is not a blob" : "column is not text");
    const unsigned char *data = blob ? sql.column_blob(s->handle,col) : sql.column_text(s->handle,col);
    int n = sql.column_bytes(s->handle,col);
    if (!blob && (!data || !utf8(data,(size_t)n))) return fail(SQLITE_MISMATCH, "invalid UTF-8 column");
    return copy_bytes(buf,capacity,data,(size_t)n);
}

struct result kun_db(unsigned op, unsigned arg, unsigned char *buf, unsigned long capacity) {
    if (!buf || capacity < 4 || capacity > MAX_PACKET || arg > 65535)
        return misuse("invalid database packet");
    if (op == DB_ERROR) return copy_bytes(buf,capacity,last_error,strlen(last_error));
    last_error[0] = 0;
    if (op == DB_BAD) return misuse("invalid handle, index or payload size");
    pid_t pid = getpid();
    if (owner && owner != pid) {
        /* sqlite3_close is also unsafe on inherited open connections. */
        for (unsigned j = 0; j < MAX_CONNECTIONS; ++j)
            if (connections[j].id) return misuse("close database before task.fork");
    }
    owner = pid;
    unsigned id;
    memcpy(&id, buf, 4);
    unsigned char *p = buf + 4;
    size_t n = capacity - 4;
    if (op == DB_OPEN) return open_db(p,n);
    if (!id) return misuse("invalid database handle");
    if (op == DB_CLOSE || op == DB_PREPARE || op == DB_EXEC || (op == DB_META && arg != 1)) {
        struct connection *c = connection(id);
        if (!c) return misuse("closed or invalid database handle");
        if (op == DB_CLOSE) {
            int rc = sql.close(c->handle);
            if (rc != SQLITE_OK) return sqlite_failure(c->handle,rc);
            *c = (struct connection){0};
            return number(0);
        }
        if (op == DB_META) {
            if (arg == 0) return number(sql.changes(c->handle));
            if (arg == 2) return write_int(buf,capacity,sql.last_insert_rowid(c->handle));
            return misuse("bad database command");
        }
        return sql_command(op,c->handle,p,n);
    }
    struct statement *s = statement(id);
    if (!s) return misuse("closed or invalid statement");
    switch (op) {
    case DB_FINALIZE:
        /* A prior step failure was reported at step time. The handle is
         * consumed either way; finalize does not repeat that error. */
        sql.finalize(s->handle);
        *s = (struct statement){0};
        return number(0);
    case DB_RESET: {
        sql.reset(s->handle);
        int rc = sql.clear_bindings(s->handle);
        if (rc != SQLITE_OK) return sqlite_failure(s->db,rc);
        s->state = READY;
        memset(s->bound,0,sizeof s->bound);
        return number(0);
    }
    case DB_NUMBER: case DB_BYTES: case DB_NULL:
        return bind_value(op,s,arg,p,n);
    case DB_STEP: {
        if (s->state == DONE || s->state == FAILED) return misuse("reset statement before stepping");
        for (unsigned i = 0; i < s->parameters; ++i)
            if (!s->bound[i]) return misuse("unbound SQL parameter");
        int rc = sql.step(s->handle);
        if (rc == SQLITE_ROW) { s->state = ROW; return number(1); }
        if (rc == SQLITE_DONE) { s->state = DONE; return number(0); }
        s->state = FAILED;
        return sqlite_failure(s->db,rc);
    }
    case DB_TYPE: case DB_INT: case DB_TEXT:
        return get_cell(op,s,arg,buf,capacity);
    case DB_META:
        return number(sql.column_count(s->handle));
    default:
        return misuse("unknown database operation");
    }
}
