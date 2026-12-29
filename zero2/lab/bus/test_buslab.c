// SPDX-License-Identifier: GPL-2.0
/*
 * buslab.c on a pretend phone: devfreq files that behave like the kernel's, and a GPU whose speed depends on the clocks.
 *   gcc -O2 -o test_buslab test_buslab.c -lpthread && for i in 0 1 2 3 4 5; do ./test_buslab $i; done
 * On a PC the CPU copies are plain C. To run the real ARM code, build it for arm64 with -static and use qemu-aarch64 (Bionic also wants
 * -fno-emulated-tls and a __thread variable aligned to 64 bytes then). The first version
 * was only tested on a PC: its last copy missed the end and crashed on the phone.
 */
#define _GNU_SOURCE
#include <stdarg.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <stdint.h>
#include <assert.h>
#include <time.h>
#include <unistd.h>
#include <signal.h>
#include <sys/wait.h>
/* just enough of EGL and GLES */
typedef int EGLint, GLint, GLsizei; typedef unsigned int GLuint, GLenum; typedef void *EGLDisplay, *EGLConfig, *EGLContext, *EGLSurface, *GLsync;
enum { EGL_SURFACE_TYPE, EGL_PBUFFER_BIT, EGL_RENDERABLE_TYPE, EGL_NONE, EGL_WIDTH, EGL_HEIGHT, EGL_OPENGL_ES_API, GL_COMPUTE_SHADER, GL_LINK_STATUS,
	GL_SHADER_STORAGE_BUFFER, GL_DYNAMIC_COPY, GL_TIMEOUT_EXPIRED, GL_SHADER_STORAGE_BARRIER_BIT, GL_SYNC_GPU_COMMANDS_COMPLETE, GL_SYNC_FLUSH_COMMANDS_BIT,
	GL_ALREADY_SIGNALED, GL_CONDITION_SATISFIED, GL_BUFFER_UPDATE_BARRIER_BIT, GL_MAP_READ_BIT };
#define EGL_NO_DISPLAY NULL
#define EGL_NO_CONTEXT NULL
#define EGL_DEFAULT_DISPLAY NULL
#define eglGetDisplay(x) ((void *)1)
#define eglInitialize(a, b, c) 1
#define eglGetError() 0
#define eglBindAPI(x)
#define eglChooseConfig(d, a, c, n, p) (*(p) = 1, *(c) = NULL, 1)
#define eglCreatePbufferSurface(d, c, p) NULL
#define eglCreateContext(d, c, n, x) ((void *)1)
#define eglMakeCurrent(d, s, t, x) ((void)s, 1)
#define glCreateShader(x) 1
#define glShaderSource(a, b, c, d) (void)c
#define glCompileShader(x) (void)x
static int nprog; static uint32_t bound[3], cur_prog, stay; static char *mem[4];
static uint32_t counters[4];
static int wrong_bit, crash;
#define glCreateProgram() (nprog++)
#define glAttachShader(a, b)
#define glLinkProgram(x)
#define glGetProgramiv(a, b, c) (*(c) = 1)
#define glGetShaderInfoLog(a, b, c, d)
#define glGetUniformLocation(a, b) 0
#define glGenBuffers(n, p) (*(p) = ++stay)
#define glBindBuffer(a, b)
#define glBufferData(a, size, c, d) (mem[stay] = mem[stay] ? mem[stay] : calloc(1, size))
#define glGetError() 0
#define glFinish()
#define glUseProgram(x) (cur_prog = (x))
#define glBindBufferBase(a, i, b) (bound[i] = (b))
#define glUniform1ui(a, b)
#define glMemoryBarrier(x)
#define glFenceSync(a, b) ((void *)1)
#define glFlush()
#define glDeleteSync(x)
#define glBufferSubData(a, b, c, d) memcpy(counters, d, c)
#define glMapBufferRange(a, b, c, d) counters
#define glUnmapBuffer(a)
static void glDispatchCompute(int, int, int);
static GLenum glClientWaitSync(GLsync s, int f, long t) { (void)s; (void)f; (void)t; return GL_CONDITION_SATISFIED; }

/* ---- the kernel's side ---- */
struct df { long min, max, cur; const long *list; };
static const long ram_list[] = { 1812000, 1552000, 1264000, 1026000, 836000, 635000, 543000, 416000, 0 };
static const long int_list[] = { 560000, 550000, 540000, 530000, 520000, 510000, 500000, 400000, 334000, 266000, 200000, 100000, 0 };
static struct df ram = { 100000, 1812000, 1552000, ram_list }, in = { 100000, 560000, 100000, int_list };
static int xbar = 532, gmin, gmax, refused, today;
static long cpufreq[2][2] = { { 400000, 1500000 }, { 800000, 2100000 } };
static void update(struct df *d)
{
	int i = 0;
	while (d->list[i] > d->max) i++;
	if (d == &in) while (d->list[i + 1] >= d->min) i++;	/* wants little */
	d->cur = d->list[i];
}
static int crossbar(void) { return ram.cur == 1812000 ? xbar : ram.cur >= 1464000 ? 532 : ram.cur >= 1264000 ? 468 : 400; }
static int put(const char *p, const char *f, ...)
{
	char b[64]; va_list a; long v; struct df *d = strstr(p, "devfreq-mif/") ? &ram : strstr(p, "devfreq-int/") ? &in : NULL;
	va_start(a, f); vsnprintf(b, sizeof b, f, a); va_end(a); v = atol(b);
	if (d) {
		if (strstr(p, "min_freq")) { if (v > d->max) return refused++, -1; d->min = v; } else { if (v < d->min) return refused++, -1; d->max = v; }
		update(d);
	} else if (!strcmp(p, "/proc/crossbar")) { if (today ? v != 532 && (v < 600 || v > 656 || v % 8) : v != 400 && v != 468 && v != 532 && v != 668) return -1; xbar = v; }
	else if (strstr(p, "dvfs_min_lock")) gmin = v; else if (strstr(p, "dvfs_max_lock")) gmax = v;
	else if (strstr(p, "cpufreq/")) {
		long *c = cpufreq[strstr(p, "cpu4") != NULL];
		if (strstr(p, "min")) { assert(v <= c[1]); c[0] = v; } else { assert(v >= c[0]); c[1] = v; }
	} else if (!strstr(p, "/sys/power/wake_")) { printf("unknown file %s\n", p); exit(1); }
	return 0;
}
static int get(const char *p, char *b, size_t n)
{
	if (!strcmp(p, "/proc/crossbar") && today) return snprintf(b, n, "now: crossbar %d MHz, RAM %ld MHz at 900000 uV, INT %ld MHz at 725000 uV\n", crossbar(), ram.cur / 1000, in.cur / 1000);
	if (!strcmp(p, "/proc/crossbar")) return snprintf(b, n, "RAM %ld MHz, wanted %ld, at 900000 uV\ncrossbar %d kHz, its slow part 1 kHz, chosen for RAM 1812: %d MHz\nINT: BUS0 %d kHz, BUS1 1 kHz\n",
		ram.cur / 1000, ram.cur / 1000, crossbar() * 1000, xbar, in.cur >= 550000 ? 532000 : 400000);
	long v = strstr(p, "mif/min") ? ram.min : strstr(p, "mif/max") ? ram.max : strstr(p, "int/min") ? in.min : strstr(p, "int/max") ? in.max :
		strstr(p, "/clock") ? (gmin ? gmin : 266) : strstr(p, "dvfs_m") ? 0 : strstr(p, "scaling_min") ? cpufreq[strstr(p, "cpu4") != NULL][0] :
		strstr(p, "scaling_max") ? cpufreq[strstr(p, "cpu4") != NULL][1] : strstr(p, "temp") ? 55 : -1;
	if (v == -1) { printf("unknown file %s\n", p); exit(1); }
	return snprintf(b, n, "%ld\n", v);
}
#ifndef __aarch64__
static void rd(const char *p, size_t n) { volatile char x = 0; for (size_t i = 0; i < n; i += 64) x ^= p[i]; }
static void cp(char *d, const char *p, size_t n) { memcpy(d, p, n); }
static void wr(char *d, size_t n) { memset(d, 0x5a, n); }
#endif
static int find(void);
#define FAKE
#define main buslab_main
#include "buslab.c"
#undef main
static int find(void) { strcpy(gpu, "/sys/devices/14ac0000.mali"); strcpy(mif, "/sys/class/devfreq/exynos7-devfreq-mif"); strcpy(in_, "/sys/class/devfreq/exynos7-devfreq-int"); return 0; }
static void glDispatchCompute(int groups, int y, int z)
{
	uint32_t (*a)[4] = (void *)mem[bound[0]], (*b)[4] = (void *)mem[bound[1]];
	size_t n = BUF / 16;
	(void)y; (void)z; assert(groups == ITEMS / 128 && gmin == 772 && gmax == 772);
	/* the crossbar limits writing, the RAM limits copying */
	double gbs = cur_prog == G_WRITE ? crossbar() * 29.3e-3 : cur_prog == G_COPY ? ram.cur * 3.3e-6 : crossbar() * 34e-3, t = now() + BUF / gbs / 1e9;
	if (cur_prog >= FILL) for (uint32_t i = 0; i < n; i++) {
		static const uint32_t m[4] = { 0x9e3779b1u, 0x85ebca77u, 0xc2b2ae3du, 0x27d4eb2fu };
		for (int j = 0; j < 4; j++) { uint32_t x = i * m[j]; x ^= x >> 15; if (cur_prog == FILL) b[i][j] = x; else if (a[i][j] != x) counters[1]++, counters[2] |= a[i][j] ^ x; }
	}
	if (crash && cur_prog == CHECK) *(volatile int *)8 = 1;
	if (cur_prog == G_WRITE) memset(b, 7, 4096);
	if (cur_prog == G_COPY) { memcpy(b, a, BUF); if (wrong_bit && crossbar() == 668) b[77][1] ^= 1 << 9; }
	if (cur_prog == CHECK) counters[3] += groups;
	while (now() < t) ;
}
int main(int argc, char **argv)
{
	char *all[] = { "buslab", "4", "1812:532", "1264:468", "1812:532:560", NULL }, *two[] = { "buslab", "4", "1812:532", "1812:668", NULL }, *no[] = { "buslab", "4", "1900:532", "1812:668", NULL }, *half[] = { "buslab", "4", "1812:700", NULL };
	int which = argc > 1 ? atoi(argv[1]) : 0;
	unlink("/tmp/buslab.txt");
	if (which == 0) { assert(!buslab_main(5, all)); }
	else if (which == 1) { wrong_bit = 1; assert(buslab_main(4, two) == 2 && xbar == 668); }
	else if (which == 3) { in.min = in.max = 400000; assert(buslab_main(5, all) == 1 && !changed && ram.min == 100000); in.min = 100000; in.max = 560000; }
	else if (which == 4) { crash = 1; if (!fork()) exit(buslab_main(5, all)); int st; wait(&st); assert(WIFSIGNALED(st) && WTERMSIG(st) == SIGSEGV); puts("a crash puts the clocks back"); return 0; }
	else if (which == 5) { char *now3[] = { "buslab", "4", "1812:532", "1812:600", "1812:632", NULL }; today = 1; assert(!buslab_main(5, now3)); }
	else { assert(buslab_main(4, no) && !changed); assert(buslab_main(3, half)); }
	leave();
	assert(ram.min == 100000 && ram.max == 1812000 && in.min == 100000 && in.max == 560000 && xbar == 532 && !gmin && !gmax && !refused);
	assert(cpufreq[0][0] == 400000 && cpufreq[0][1] == 1500000 && cpufreq[1][0] == 800000 && cpufreq[1][1] == 2100000);
	puts("everything is back as it was");
	return 0;
}
