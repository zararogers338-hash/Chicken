/* Opaque, positive 31-bit wire IDs. The low 16-bit range is reserved
 * for the original dataset protocol. A tag identifies the service and
 * resource class before a lookup. An incrementing generation prevents
 * closed or inherited handles from aliasing a newly allocated slot.
 * Counters are never reset, including after fork. Exhaustion fails closed.
 * This is an ABI error check, not an authorization or security mechanism. */
#ifndef KUN_HANDLES_H
#define KUN_HANDLES_H

enum kun_resource {
    KUN_DATABASE    = 0x10000000u,
    KUN_STATEMENT   = 0x20000000u,
    KUN_LIBRARY     = 0x30000000u,
    KUN_FUNCTION    = 0x40000000u,
    KUN_MATRIX      = 0x50000000u,
    KUN_TABLE       = 0x60000000u
};
enum { KUN_GENERATIONS = 0x0fffffffu };

static inline int kun_id_has(unsigned id, enum kun_resource kind) {
    return (id & ~KUN_GENERATIONS) == (unsigned)kind && (id & KUN_GENERATIONS);
}
static inline int kun_id_available(unsigned serial) {
    return serial < KUN_GENERATIONS;
}
static inline unsigned kun_new_id(enum kun_resource kind, unsigned *serial) {
    return kun_id_available(*serial) ? (unsigned)kind | ++*serial : 0;
}
#endif
