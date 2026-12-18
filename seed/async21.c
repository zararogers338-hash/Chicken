/* Linux event source for the Kun coroutine scheduler. The caller packs
 * little-endian descriptors with one direction byte. This operation never
 * reads, writes or closes a user's descriptor. It only asks about readiness. */
#include <errno.h>
#include <poll.h>

struct result { long value; unsigned long written; };

struct result kun_async(unsigned op, unsigned arg, unsigned char *buf, unsigned long capacity) {
    struct pollfd fds[256];
    if (op != 72 || arg > 60000 || capacity < 2)
        return (struct result){-EINVAL, 0};
    unsigned n = buf[0] | ((unsigned)buf[1] << 8);
    if (n > 256 || capacity < 2 + 3 * n)
        return (struct result){-EINVAL, 0};
    for (unsigned i = 0; i < n; i++) {
        const unsigned char *p = buf + 2 + i * 3;
        unsigned fd = p[0] | ((unsigned)p[1] << 8);
        if (fd > 1023 || p[2] > 1)
            return (struct result){-EINVAL, 0};
        fds[i] = (struct pollfd){.fd=(int)fd, .events=p[2] ? POLLOUT : POLLIN};
    }
    int ready = poll(fds, n, (int)arg);
    if (ready < 0 && errno != EINTR)
        return (struct result){-errno, 0};
    /* An interruption wakes the event loop to recalculate absolute deadlines.
     * HUP is readable so the subsequent read can consume data or observe EOF. */
    for (unsigned i = 0; i < n; i++) {
        short flags = ready > 0 ? fds[i].revents : 0;
        buf[2 + i*3 + 2] = (flags & POLLNVAL) ? 2 : (flags ? 1 : 0);
    }
    return (struct result){ready < 0 ? 0 : ready, 2 + 3 * n};
}
