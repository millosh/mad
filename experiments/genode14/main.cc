// Disposable Genode POSIX interpreter. No executable payloads.
#include <unistd.h>
#include <stddef.h>

struct Frame {
    unsigned char version, mode, a, b, state, generation, fuel, marker;
};
static_assert(sizeof(Frame)==8);

static Frame successor(Frame p)
{
    if (p.version != 1 || p.mode > 1 || p.marker != 0x4d ||
        !p.fuel || p.generation + p.fuel != 4) {
        p.marker = 0;
        return p;
    }
    unsigned value = p.b;
    if (p.mode == 0) {
        for (unsigned i=0; i<p.a; i++) value += p.state;
    } else {
        value += p.a * p.state;
    }
    p.state = static_cast<unsigned char>(value & 255);
    p.generation++;
    p.fuel--;
    return p;
}

extern "C" int main(int, char **)
{
    for (;;) {
        Frame f{};
        auto *buf = reinterpret_cast<unsigned char *>(&f);
        size_t used = 0;
        while (used < sizeof(f)) {
            ssize_t n = read(0,buf+used,sizeof(f)-used);
            if (n <= 0) { usleep(10000); continue; }
            used += static_cast<size_t>(n);
        }
        f = successor(f);
        used = 0;
        while (used < sizeof(f)) {
            ssize_t n = write(1,buf+used,sizeof(f)-used);
            if (n <= 0) return 1;
            used += static_cast<size_t>(n);
        }
    }
}
