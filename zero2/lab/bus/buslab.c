/*
 * buslab - how fast GPU and CPU reach the RAM, at each speed of the RAM, the crossbar and the INT buses
 *
 * SPDX-License-Identifier: GPL-2.0
 *
 * For Insomniac Kernel Zero 2 on the Exynos 7420, with the module crossbar.ko.
 *
 *   buslab                                 Samsung's clocks and below: what holds the RAM back?
 *   buslab ROUNDS RAM:CROSSBAR[:INT] ...   own list, 4 to 20 rounds, the first one is what the others are compared with
 *   buslab 8 1812:532 1812:600 1812:632    the faster crossbar
 *
 * RAM is one of the kernel's levels, 1812 1552 1264 1026 ... The crossbar can only be chosen at the highest level, the
 * others have their own: 1552 532, 1264 468, 1026 400. INT is 560 (highest), 500, 400, 334, 266 ... The settings take turns
 * in every round, so all of them see the same heat. GPU at 772 MHz. All settings go back at the end.
 * What the GPU copied is compared bit by bit after every turn, and so is what the CPU copied. The first wrong bit with a
 * crossbar above 532 MHz ends the test.
 */
#define _GNU_SOURCE
#ifndef FAKE			/* test_buslab.c has a pretend phone */
#include <EGL/egl.h>
#include <GLES3/gl31.h>
#endif
#include <dirent.h>
#include <fcntl.h>
#include <pthread.h>
#include <sched.h>
#include <signal.h>
#include <stdarg.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <time.h>
#include <unistd.h>

#define MB	(1024UL * 1024)
#define BUF	(64 * MB)
#define ITEMS	(BUF / 64)		/* one work item moves 64 bytes */
#define SPD	(16 * MB)		/* per CPU core */
#define CHN	(64 * MB)
#define NT	8
#define MAXS	8
#define MAXR	20
#define GPU_MHZ	772
#define HOT	85
#define COOL	65
#define KNOB	"/proc/crossbar"
#define DEV	"/sys/class/devfreq/"

enum { G_READ, G_WRITE, G_COPY, C_READ, C_WRITE, C_COPY, C_DELAY, KINDS, FILL = 3, CHECK, PROGS };
static const char *names[KINDS] = { "GPU read ", "GPU write", "GPU copy ", "CPU read ", "CPU write", "CPU copy ", "CPU delay" };
static int logfd = -1;

static void say(const char *f, ...)
{
	char b[1024];
	va_list a;
	va_start(a, f);
	int n = vsnprintf(b, sizeof b, f, a);
	va_end(a);
	if (n >= (int)sizeof b)
		n = sizeof b - 1;
	(void)!write(1, b, n);
	if (logfd >= 0) {
		(void)!write(logfd, b, n);
		fdatasync(logfd);
	}
}
static double now(void)
{
	struct timespec t;
	clock_gettime(CLOCK_MONOTONIC, &t);
	return t.tv_sec + t.tv_nsec * 1e-9;
}
#ifndef FAKE
static int put(const char *p, const char *f, ...)
{
	char b[64];
	va_list a;
	va_start(a, f);
	int n = vsnprintf(b, sizeof b, f, a), fd = open(p, O_WRONLY | O_CLOEXEC), r;
	va_end(a);
	if (fd < 0)
		return -1;
	r = write(fd, b, n) == n ? 0 : -1;
	close(fd);
	return r;
}
static int get(const char *p, char *b, size_t size)
{
	int fd = open(p, O_RDONLY | O_CLOEXEC), r = fd < 0 ? -1 : read(fd, b, size - 1);

	if (fd >= 0)
		close(fd);
	b[r > 0 ? r : 0] = 0;
	return r;
}
#endif
static long num(const char *p)
{
	char b[32];
	return get(p, b, sizeof b) > 0 ? strtol(b, 0, 10) : -1;
}
static int hottest(void)
{
	long max = -1, v;
	char p[96];

	for (int i = 0; i < 16; i++) {
		snprintf(p, sizeof p, "/sys/class/thermal/thermal_zone%d/temp", i);
		v = num(p);
		if (v >= 1000)
			v /= 1000;
		if (v > max && v < 150)
			max = v;
	}
	return max;
}

/************************ clocks ************************/
struct speed { int ram, xbar, in; };
static char mif[96], in_[96], gpu[160];		/* folders */
static long mif_min, mif_max, in_min, in_max, gpu_min, gpu_max, cpu_max[2], cpu_min[2];
static int changed;

static int gput(const char *f, long v)
{
	char p[192];
	snprintf(p, sizeof p, "%s/%s", gpu, f);
	return put(p, "%ld", v);
}
static long gnum(const char *f)
{
	char p[192];
	snprintf(p, sizeof p, "%s/%s", gpu, f);
	return num(p);
}
static long dnum(const char *dir, const char *f)
{
	char p[128];
	snprintf(p, sizeof p, "%s/%s", dir, f);
	return num(p);
}
#ifndef FAKE
static int find(void)
{
	static const char *where[] = { "/sys/devices", "/sys/devices/platform" };
	struct dirent *e;

	for (int i = 0; i < 2 && !gpu[0]; i++) {
		DIR *d = opendir(where[i]);
		while (d && (e = readdir(d))) {
			size_t n = strlen(e->d_name);
			if (n > 5 && n < 32 && !strcmp(e->d_name + n - 5, ".mali"))
				snprintf(gpu, sizeof gpu, "%s/%.31s", where[i], e->d_name);
		}
		if (d)
			closedir(d);
	}
	snprintf(mif, sizeof mif, DEV "exynos7-devfreq-mif");
	snprintf(in_, sizeof in_, DEV "exynos7-devfreq-int");
	return gpu[0] && dnum(mif, "max_freq") > 0 && dnum(in_, "max_freq") > 0 ? 0 : -1;
}
#endif
/* one fixed level: first open the limits, then close them around it */
static int fix(const char *dir, long khz, long lo, long hi)
{
	char a[128], b[128];

	snprintf(a, sizeof a, "%s/min_freq", dir);
	snprintf(b, sizeof b, "%s/max_freq", dir);
	if (put(a, "%ld", lo) || put(b, "%ld", hi > khz ? hi : khz))
		return -1;
	return put(b, "%ld", khz) || put(a, "%ld", khz) ? -1 : 0;
}
static int cpu(int c, const char *f, long v)
{
	char p[96];
	snprintf(p, sizeof p, "/sys/devices/system/cpu/cpu%d/cpufreq/%s", c * 4, f);
	return v < 0 ? (int)num(p) : put(p, "%ld", v);
}
static void leave(void)
{
	if (!changed)
		return;
	put(KNOB, "532");
	fix(mif, 1552000, mif_min, 1552000);
	put(DEV "exynos7-devfreq-mif/max_freq", "%ld", mif_max);
	put(DEV "exynos7-devfreq-mif/min_freq", "%ld", mif_min);
	put(DEV "exynos7-devfreq-int/min_freq", "%ld", in_min);
	put(DEV "exynos7-devfreq-int/max_freq", "%ld", in_max);
	gput("dvfs_min_lock", 0);
	gput("dvfs_max_lock", gpu_max > 0 ? gpu_max : 0);
	if (gpu_min > 0)
		gput("dvfs_min_lock", gpu_min);
	for (int c = 0; c < 2; c++) {
		if (cpu_min[c] > 0)
			cpu(c, "scaling_min_freq", cpu_min[c]);
		if (cpu_max[c] > 0)
			cpu(c, "scaling_max_freq", cpu_max[c]);
	}
	put("/sys/power/wake_unlock", "buslab");
	changed = 0;
}
static void quit(int s)
{
	leave();
	_exit(128 + s);
}
/* our own mistake: put the clocks back first, then let Android write its crash report */
static const int bugs[] = { SIGSEGV, SIGBUS, SIGILL, SIGFPE, SIGABRT };
static struct sigaction android[5];
static void crashed(int s)
{
	for (int i = 0; i < 5; i++)
		sigaction(bugs[i], &android[i], 0);
	leave();
	say("  buslab crashed (signal %d), the clocks are back\n", s);
}
static int set(const struct speed *s)
{
	int top = s->ram * 1000L == mif_max;

	/* the crossbar changes while the RAM is on its highest level, and is Samsung's again for the others */
	if (put(KNOB, "%d", top ? s->xbar : 532))
		return -1;
	if (fix(mif, s->ram * 1000L, mif_min, mif_max) || fix(in_, s->in * 1000L, in_min, in_max))
		return -1;
	usleep(60000);
	return 0;
}
/* the clocks in the hardware: 0 if they are the ones that were asked for */
static int state(const struct speed *s, char *out, size_t size)
{
	unsigned int ram = 0, xbar = 0, uv = 0, b0 = 0;
	char b[1024], *p;

	get(KNOB, b, sizeof b);
	if (!strncmp(b, "now: ", 5)) {		/* crossbar.c here, the other one is the first test module */
		sscanf(b, "now: crossbar %u MHz, RAM %u MHz at %u uV, INT %u MHz", &xbar, &ram, &uv, &b0);
		xbar *= 1000;
		b0 *= 1000;
	} else {
		sscanf(b, "RAM %u MHz, wanted %*u, at %u", &ram, &uv);
		if ((p = strstr(b, "crossbar ")))
			sscanf(p, "crossbar %u", &xbar);
		if ((p = strstr(b, "INT: BUS0 ")))
			sscanf(p, "INT: BUS0 %u", &b0);
	}
	snprintf(out, size, "RAM %u MHz, crossbar %u MHz, INT %u MHz, RAM controller %.2f mV", ram, xbar / 1000, b0 / 1000, uv / 1000.);
	return ram != (unsigned int)s->ram || (s->xbar && xbar != s->xbar * 1000U);
}

/************************ GPU ************************/
static const char *body[PROGS] = {
	[G_READ] = "uvec4 v=a[i]^a[i+1u]^a[i+2u]^a[i+3u]; if(v==uvec4(k)) c[0]=1u;",
	[G_WRITE] = "uvec4 v=uvec4(i,k,i,k); b[i]=v; b[i+1u]=v; b[i+2u]=v; b[i+3u]=v;",
	[G_COPY] = "b[i]=a[i]; b[i+1u]=a[i+1u]; b[i+2u]=a[i+2u]; b[i+3u]=a[i+3u];",
	[FILL] = "for(uint n=i;n<i+4u;n++) b[n]=f(n);",
	[CHECK] = ("for(uint n=i;n<i+4u;n++){ uvec4 x=a[n]^f(n);"
		"if(x!=uvec4(0)){ atomicAdd(c[1],1u); atomicOr(c[2],x.x|x.y|x.z|x.w); } } if(gl_LocalInvocationIndex==0u) atomicAdd(c[3],1u);"),
};
static GLuint prog[PROGS], uk[PROGS], src, dst, cnt;

static int fail(const char *what, int code)
{
	say("  GPU: %s (%x)\n", what, code);
	return 1;
}
static int gl_start(void)
{
	static const EGLint ca[] = { EGL_SURFACE_TYPE, EGL_PBUFFER_BIT, EGL_RENDERABLE_TYPE, 0x40, EGL_NONE };
	static const EGLint pa[] = { EGL_WIDTH, 16, EGL_HEIGHT, 16, EGL_NONE };
	static const EGLint xa[] = { 0x3098, 3, 0x30FB, 1, EGL_NONE };
	static const char *head =
		"#version 310 es\nprecision highp float; precision highp int;\n"
		"layout(local_size_x=128) in; uniform uint k;\n"
		"layout(std430,binding=0) readonly buffer A{uvec4 a[];};\n"
		"layout(std430,binding=1) writeonly buffer B{uvec4 b[];};\n"
		"layout(std430,binding=2) buffer C{uint c[];};\n"
		"uvec4 f(uint n){ uvec4 x=uvec4(n)*uvec4(0x9e3779b1u,0x85ebca77u,0xc2b2ae3du,0x27d4eb2fu); return x^(x>>15); }\n"
		"void main(){ uint i=gl_GlobalInvocationID.x*4u; %s }\n";
	EGLDisplay d = eglGetDisplay(EGL_DEFAULT_DISPLAY);
	EGLConfig c;
	EGLContext x;
	EGLSurface s;
	EGLint n = 0;
	GLuint *bufs[] = { &src, &dst, &cnt };
	char text[2400], log[200];

	if (d == EGL_NO_DISPLAY || !eglInitialize(d, 0, 0))
		return fail("no display", eglGetError());
	eglBindAPI(EGL_OPENGL_ES_API);
	if (!eglChooseConfig(d, ca, &c, 1, &n) || n < 1)
		return fail("no configuration", eglGetError());
	s = eglCreatePbufferSurface(d, c, pa);
	x = eglCreateContext(d, c, EGL_NO_CONTEXT, xa);
	if (x == EGL_NO_CONTEXT || !eglMakeCurrent(d, s, s, x))
		return fail("no OpenGL ES 3.1", eglGetError());
	for (int i = 0; i < PROGS; i++) {
		GLuint sh = glCreateShader(GL_COMPUTE_SHADER);
		const char *t = text;
		GLint ok;

		snprintf(text, sizeof text, head, body[i]);
		glShaderSource(sh, 1, &t, 0);
		glCompileShader(sh);
		prog[i] = glCreateProgram();
		glAttachShader(prog[i], sh);
		glLinkProgram(prog[i]);
		glGetProgramiv(prog[i], GL_LINK_STATUS, &ok);
		if (!ok) {
			glGetShaderInfoLog(sh, sizeof log, 0, log);
			say("  %s\n", log);
			return fail("program", i);
		}
		uk[i] = glGetUniformLocation(prog[i], "k");
	}
	for (int i = 0; i < 3; i++) {
		glGenBuffers(1, bufs[i]);
		glBindBuffer(GL_SHADER_STORAGE_BUFFER, *bufs[i]);
		glBufferData(GL_SHADER_STORAGE_BUFFER, i < 2 ? BUF : 16, 0, GL_DYNAMIC_COPY);
	}
	n = glGetError();
	return n ? fail("no memory", n) : 0;
}
static int seen_lo = 9999, seen_hi;
/* runs one program over the whole buffer n times, returns seconds, < 0: hung */
static double work(int k, int n, GLuint a, GLuint b)
{
	static unsigned int seed;
	GLsync f;
	GLenum r = GL_TIMEOUT_EXPIRED;
	double t0;

	glFinish();
	glUseProgram(prog[k]);
	glBindBufferBase(GL_SHADER_STORAGE_BUFFER, 0, a);
	glBindBufferBase(GL_SHADER_STORAGE_BUFFER, 1, b);
	glBindBufferBase(GL_SHADER_STORAGE_BUFFER, 2, cnt);
	t0 = now();
	for (int i = 0; i < n; i++) {
		glUniform1ui(uk[k], ++seed);
		glDispatchCompute(ITEMS / 128, 1, 1);
		glMemoryBarrier(GL_SHADER_STORAGE_BARRIER_BIT);
	}
	f = glFenceSync(GL_SYNC_GPU_COMMANDS_COMPLETE, 0);
	glFlush();
	if (n > 4) {
		int c = gnum("clock");
		if (c > 0) {
			seen_lo = c < seen_lo ? c : seen_lo;
			seen_hi = c > seen_hi ? c : seen_hi;
		}
	}
	for (int i = 0; i < 100 && r == GL_TIMEOUT_EXPIRED; i++)
		r = glClientWaitSync(f, GL_SYNC_FLUSH_COMMANDS_BIT, 100000000);
	glDeleteSync(f);
	if (r != GL_ALREADY_SIGNALED && r != GL_CONDITION_SATISFIED)
		return -1;
	return now() - t0;
}
/* number of wrong 16 byte pieces, -1: the GPU did not do its work */
static long wrong(GLuint what, uint32_t *bits)
{
	static const uint32_t zero[4];
	uint32_t *p, r[4] = { 0 };

	glBindBuffer(GL_SHADER_STORAGE_BUFFER, cnt);
	glBufferSubData(GL_SHADER_STORAGE_BUFFER, 0, 16, zero);
	if (work(CHECK, 1, what, what == dst ? src : dst) < 0)
		return -1;
	glMemoryBarrier(GL_BUFFER_UPDATE_BARRIER_BIT);
	glBindBuffer(GL_SHADER_STORAGE_BUFFER, cnt);
	p = glMapBufferRange(GL_SHADER_STORAGE_BUFFER, 0, 16, GL_MAP_READ_BIT);
	if (!p)
		return -1;
	memcpy(r, p, 16);
	glUnmapBuffer(GL_SHADER_STORAGE_BUFFER);
	*bits |= r[2];
	return r[3] == ITEMS / 128 ? (long)r[1] : -1;
}

/************************ CPU ************************/
static char *buf[NT];
static uint32_t *chain;
static volatile int go, stop, kind;
static uint64_t done[NT][8];
static int cpus[NT], ncpu;

static int pin(int c)
{
	cpu_set_t s;
	CPU_ZERO(&s);
	CPU_SET(c, &s);
	return sched_setaffinity(0, sizeof s, &s);
}
/* "&": in a copy between neighbours the end of the source is the start of the target, they must not share a register */
#if !defined(FAKE) || defined(__aarch64__)
static void rd(const char *p, size_t n)
{
	const char *e = p + n;
	__asm__ volatile("1: ldp q0,q1,[%0]\n ldp q2,q3,[%0,#32]\n prfm pldl1strm,[%0,#512]\n add %0,%0,#64\n cmp %0,%1\n b.lo 1b\n"
		: "+&r"(p) : "r"(e) : "v0", "v1", "v2", "v3", "cc", "memory");
}
static void cp(char *d, const char *p, size_t n)
{
	const char *e = p + n;
	__asm__ volatile("1: ldp q0,q1,[%0]\n ldp q2,q3,[%0,#32]\n prfm pldl1strm,[%0,#512]\n stp q0,q1,[%1]\n stp q2,q3,[%1,#32]\n"
		"add %0,%0,#64\n add %1,%1,#64\n cmp %0,%2\n b.lo 1b\n"
		: "+&r"(p), "+&r"(d) : "r"(e) : "v0", "v1", "v2", "v3", "cc", "memory");
}
static void wr(char *d, size_t n)
{
	const char *e = d + n;
	__asm__ volatile("movi v0.16b,#0x5a\n movi v1.16b,#0xa5\n 1: stp q0,q1,[%0]\n stp q0,q1,[%0,#32]\n add %0,%0,#64\n cmp %0,%1\n b.lo 1b\n"
		: "+&r"(d) : "r"(e) : "v0", "v1", "cc", "memory");
}
#endif
static uint64_t pattern(uint64_t i)
{
	i *= 0x9e3779b97f4a7c15ull;
	return i ^ i >> 29;
}
static void *worker(void *a)
{
	long id = (long)a;
	size_t half = SPD / 2;

	pin(cpus[id]);
	while (!go)
		;
	while (!stop)
		for (size_t o = 0; o < half && !stop; o += MB / 2) {
			if (kind == C_READ)
				rd(buf[id] + o, MB / 2);
			else if (kind == C_WRITE)
				wr(buf[id] + half + o, MB / 2);
			else
				cp(buf[id] + half + o, buf[id] + o, MB / 2);
			done[id][0] += MB / 2;
		}
	if (kind == C_COPY)			/* a whole copy, for the check */
		cp(buf[id] + half, buf[id], half);
	return 0;
}
static double bandwidth(int k, double sec)
{
	pthread_t t[NT];
	uint64_t s = 0;
	double a, b;

	go = stop = 0;
	kind = k;
	memset(done, 0, sizeof done);
	for (long i = 0; i < ncpu; i++)
		pthread_create(&t[i], 0, worker, (void *)i);
	usleep(20000);
	a = now();
	go = 1;
	usleep(sec * 1e6);
	for (int i = 0; i < ncpu; i++)
		s += __atomic_load_n(&done[i][0], __ATOMIC_RELAXED);
	b = now();
	stop = 1;
	for (int i = 0; i < ncpu; i++)
		pthread_join(t[i], 0);
	return s * (k == C_COPY ? 2 : 1) / (b - a) / 1e9;
}
static long cpu_wrong(uint32_t *bits)
{
	long n = 0;

	for (int i = 0; i < ncpu; i++) {
		uint64_t *p = (uint64_t *)buf[i];
		for (size_t j = 0; j < SPD / 2 / 8; j++) {
			uint64_t x = (p[j] ^ pattern(j + i)) | (p[j + SPD / 2 / 8] ^ pattern(j + i));
			if (x)
				n++, *bits |= x | x >> 32;
		}
	}
	return n;
}
static void cpu_fill(void)
{
	for (int i = 0; i < ncpu; i++)
		for (size_t j = 0; j < SPD / 2 / 8; j++)
			((uint64_t *)buf[i])[j] = pattern(j + i);
}
static double latency(double sec)
{
	static uint32_t p;
	long n = 0;
	double a = now(), b;

	pin(cpus[ncpu - 1]);
	do {
		for (int i = 0; i < 20000; i++)
			p = chain[p * 16UL];
		n += 20000;
		b = now();
	} while (b - a < sec);
	return (b - a) / n * 1e9;
}
static int cpu_start(void)
{
	uint32_t n = CHN / 64, *perm = malloc(n * 4UL);

	for (int i = 0; i < NT; i++)
		if (pin(i) == 0)
			cpus[ncpu++] = i;
	if (!ncpu)
		return 1;
	for (int i = 0; i < ncpu; i++) {
		buf[i] = mmap(0, SPD, PROT_READ | PROT_WRITE, MAP_PRIVATE | MAP_ANONYMOUS, -1, 0);
		if (buf[i] == MAP_FAILED)
			return 1;
		memset(buf[i], 1, SPD);
	}
	chain = mmap(0, CHN, PROT_READ | PROT_WRITE, MAP_PRIVATE | MAP_ANONYMOUS, -1, 0);
	if (chain == MAP_FAILED || !perm)
		return 1;
	for (uint32_t i = 0; i < n; i++)
		perm[i] = i;
	srand(1);
	for (uint32_t i = n - 1; i > 0; i--) {
		uint32_t j = (((uint32_t)rand() << 8) ^ rand()) % i, t = perm[i];
		perm[i] = perm[j];
		perm[j] = t;
	}
	for (uint32_t i = 0; i < n; i++)
		chain[perm[i] * 16UL] = perm[(i + 1) % n];
	free(perm);
	cpu_fill();
	return 0;
}

/************************ numbers ************************/
static int cmp(const void *a, const void *b)
{
	double x = *(const double *)a, y = *(const double *)b;
	return x < y ? -1 : x > y;
}
static double at(const double *v, int n, double q)
{
	double s[MAXR], x = q * (n - 1);
	int i = x;
	memcpy(s, v, n * sizeof *s);
	qsort(s, n, sizeof *s, cmp);
	return i + 1 < n ? s[i] + (x - i) * (s[i + 1] - s[i]) : s[i];
}

int main(int argc, char **argv)
{
	static const struct speed usual[] = { { 0, 532, 400 }, { 1552, 532, 400 }, { 1264, 468, 400 }, { 0, 468, 400 }, { 0, 400, 400 }, { 0, 532, 560 } };
	static double v[MAXS][KINDS][MAXR], d[MAXR];
	static struct speed want[MAXS];
	static char seen[MAXS][200];
	static long bad[MAXS], cbad[MAXS];
	static uint32_t bits[MAXS];
	int rounds = 8, ns = 0, loops[3], off[MAXS] = { 0 }, runs[MAXS] = { 0 };

	if (find() || num(KNOB) == -1)
		return puts("Load crossbar.ko first (as root, on Insomniac Kernel Zero 2)."), 1;
	mif_min = dnum(mif, "min_freq");
	mif_max = dnum(mif, "max_freq");
	in_min = dnum(in_, "min_freq");
	in_max = dnum(in_, "max_freq");
	if (mif_min <= 0 || mif_max < 1552000 || in_min <= 0 || in_max < 400000)
		return printf("Unexpected limits: RAM %ld to %ld, INT %ld to %ld\n", mif_min, mif_max, in_min, in_max), 1;
	if (in_min == in_max)
		return puts("An earlier test left its clocks locked. Restart the phone, load the module again, then start this again."), 1;
	if (argc == 1) {
		for (; ns < (int)(sizeof usual / sizeof *usual); ns++) {
			want[ns] = usual[ns];
			if (!want[ns].ram)
				want[ns].ram = mif_max / 1000;
		}
	} else {
		rounds = atoi(argv[1]);
		if (argc < 3 || argc - 2 > MAXS || rounds < 4 || rounds > MAXR)
			return puts("buslab [ROUNDS, 4 to 20] RAM:CROSSBAR[:INT] ... up to 8"), 1;
		for (int i = 2; i < argc; i++, ns++) {
			want[ns].in = 400;
			if (sscanf(argv[i], "%d:%d:%d", &want[ns].ram, &want[ns].xbar, &want[ns].in) < 2 || want[ns].ram * 1000L > mif_max)
				return printf("not possible: %s (RAM up to %ld)\n", argv[i], mif_max / 1000), 1;
		}
	}
	logfd = open("/data/local/tmp/buslab.txt", O_WRONLY | O_CREAT | O_APPEND | O_CLOEXEC, 0644);
	gpu_min = gnum("dvfs_min_lock");
	gpu_max = gnum("dvfs_max_lock");
	for (int c = 0; c < 2; c++) {
		cpu_max[c] = cpu(c, "scaling_max_freq", -1);
		cpu_min[c] = cpu(c, "scaling_min_freq", -1);
	}
	sync();
	changed = 1;
	atexit(leave);
	signal(SIGINT, quit);
	signal(SIGTERM, quit);
	signal(SIGHUP, quit);
	signal(SIGPIPE, quit);
	for (int i = 0; i < 5; i++) {
		struct sigaction a = { .sa_handler = crashed };
		sigaction(bugs[i], &a, &android[i]);
	}
	put("/sys/power/wake_lock", "buslab");
	/* fixed CPU clocks that all 8 cores can hold for a second */
	cpu(0, "scaling_min_freq", 1200000);
	cpu(0, "scaling_max_freq", 1200000);
	cpu(1, "scaling_min_freq", 1600000);
	cpu(1, "scaling_max_freq", 1600000);
	gput("dvfs_min_lock", 0);
	gput("dvfs_max_lock", GPU_MHZ);
	gput("dvfs_min_lock", GPU_MHZ);
	if (set(&want[0]))
		return say("The kernel refused RAM %d, crossbar %d, INT %d.\n", want[0].ram, want[0].xbar, want[0].in), 1;
	if (gl_start() || cpu_start())
		return say("Not enough free memory, or no GPU.\n"), 1;

	work(FILL, 1, dst, src);
	for (int k = 0; k < 3; k++) {			/* as many runs as fit in a quarter of a second */
		double t;

		work(k, 2, src, dst);
		t = work(k, 4, src, dst);
		if (t <= 0)
			return fail("no answer", k);
		loops[k] = t < 0.005 ? 200 : 0.25 / (t / 4) + 1;
	}
	say("%d cores, %d settings, %d rounds, about %d seconds\n", ncpu, ns, rounds, rounds * ns * 3);
	for (int r = 0; r < rounds; r++) {
		for (int j = 0; j < ns; j++) {
			int s = (r + j) % ns;		/* takes turns at going first */
			long w1, w2;

			if (hottest() >= HOT)
				for (double t0 = now(); hottest() > COOL && now() - t0 < 120;)
					usleep(200000);
			if (!r)
				say("  RAM %d, crossbar %d, INT %d ...\n", want[s].ram, want[s].xbar, want[s].in);
			if (set(&want[s]))
				return say("  the kernel refused it\n"), 1;
			runs[s]++;
			if (state(&want[s], seen[s], sizeof seen[s]))
				off[s]++;
			work(FILL, 1, dst, src);
			for (int k = 0; k < 3; k++) {
				double t = work(k, loops[k], src, dst);
				if (t <= 0)
					return say("  %s\n", seen[s]), fail("no answer", k);
				v[s][k][r] = (double)BUF * loops[k] * (k == G_COPY ? 2 : 1) / t / 1e9;
			}
			w1 = wrong(src, &bits[s]);
			w2 = wrong(dst, &bits[s]);
			if (w1 < 0 || w2 < 0)
				return fail("no answer", CHECK);
			bad[s] += w1 + w2;
			for (int k = C_READ; k <= C_COPY; k++)
				v[s][k][r] = bandwidth(k, 0.25);
			v[s][C_DELAY][r] = latency(0.15);
			w1 = cpu_wrong(&bits[s]);
			if (w1)
				cpu_fill();
			cbad[s] += w1;
			if (state(&want[s], seen[s], sizeof seen[s]))
				off[s]++;
			if (want[s].xbar > 532 && (bad[s] || cbad[s]))
				return say("  %s\n  WRONG DATA: GPU %ld, CPU %ld (bits %08x). Stopped, the crossbar is at 532 MHz again.\n",
					   seen[s], bad[s], cbad[s], bits[s]), 2;
		}
		say("  round %d of %d, %d C\n", r + 1, rounds, hottest());
	}
	say("GPU at %d to %d MHz\n", seen_lo, seen_hi);
	for (int s = 0; s < ns; s++) {
		say("%s\n    wrong data: GPU %ld, CPU %ld", seen[s], bad[s], cbad[s]);
		if (bad[s] || cbad[s])
			say(" (bits %08x)", bits[s]);
		say(off[s] ? ", NOT the clocks that were asked for in %d of %d looks\n" : "\n", off[s], 2 * runs[s]);
		for (int k = 0; k < KINDS; k++) {
			for (int r = 0; r < rounds; r++)
				d[r] = (v[s][k][r] / v[0][k][r] - 1) * 100;
			if (s)
				say("    %s %7.2f %s  %+5.1f %%  (half of the rounds: %+.1f to %+.1f)\n", names[k], at(v[s][k], rounds, .5),
				    k == C_DELAY ? "ns  " : "GB/s", at(d, rounds, .5), at(d, rounds, .25), at(d, rounds, .75));
			else
				say("    %s %7.2f %s\n", names[k], at(v[s][k], rounds, .5), k == C_DELAY ? "ns  " : "GB/s");
		}
	}
	return 0;
}
