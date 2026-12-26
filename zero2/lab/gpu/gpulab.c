/*
 * gpulab - tests the GPU steps of Insomniac Kernel Zero 2 on the phone
 *
 * SPDX-License-Identifier: GPL-2.0
 *
 *   gpulab                       speeds, voltages and temperatures now, changes nothing
 *   gpulab find [MHZ [mV]]       a clean voltage for every speed above 852 MHz, or for one
 *                                speed. Never above 1000 mV, or above mV if it is given
 *   gpulab try MHZ [mV] [S]      one speed at one voltage, 20 seconds
 *   gpulab map MHZ [FROM [TO]]   counts wrong pictures at each voltage, with a steady load, with
 *                                pauses and with speed changes
 *   gpulab long MHZ [mV] [MIN]   5 minutes with speed changes, pauses and the RAM at full speed
 *
 * A speed is proven by arithmetic that never leaves the GPU's registers: it has to get
 * faster by exactly as much as the clock. Errors are found by drawing the same pictures as
 * at 772 MHz and comparing every bit: shading, textures, blending, depth and small triangles.
 *
 * All settings go back at the end. The log is /data/local/tmp/gpulab.txt and reaches the
 * flash before each step starts. If the phone freezes, "find" goes on where it stopped and
 * counts that step as failed.
 */
#include <EGL/egl.h>
#include <GLES3/gl31.h>
#include <dirent.h>
#include <fcntl.h>
#include <pthread.h>
#include <signal.h>
#include <stdarg.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include <unistd.h>

#ifndef DIR_
#define DIR_	"/data/local/tmp/"
#endif
#define RAM	"/sys/class/devfreq/exynos7-devfreq-mif/"
#define BASE	772
#define STEP	12500		/* uV */
#define MARGIN	25000
#define KERNEL	1000000		/* the kernel's own limit, more only by hand */
#define MOST	1100000
#ifndef SECS
#define SECS	20		/* per voltage */
#endif
#define HOT	80
#define COOL	62

#ifndef OPEN
#define OPEN(p)	fopen(p, "r")
#define FIND_DIR	"/sys/devices"
#endif

static int logfd = -1;

static void say(const char *f, ...)
{
	char b[2048];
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

#ifndef FAKE			/* test_gpulab.c has a pretend phone */
static int put(const char *path, const char *s)
{
	int f = open(path, O_WRONLY | O_CLOEXEC), r;
	if (f < 0)
		return -1;
	r = write(f, s, strlen(s)) < 0 ? -1 : 0;
	close(f);
	return r;
}

static long get_num(const char *path)
{
	char b[32];
	int f = open(path, O_RDONLY | O_CLOEXEC), n;
	if (f < 0)
		return -1;
	n = read(f, b, sizeof b - 1);
	close(f);
	if (n <= 0)
		return -1;
	b[n] = 0;
	return strtol(b, NULL, 10);
}
#define fake_error(i)
#define fake_rate(r)	(r)
#endif

static int hottest(void)
{
	long max = -1;
	for (int i = 0; i < 16; i++) {
		char p[128];
		snprintf(p, sizeof p, "/sys/class/thermal/thermal_zone%d/temp", i);
		long v = get_num(p);
		if (v >= 1000)
			v /= 1000;
		if (v > max && v < 150)
			max = v;
	}
	return max;
}

/* ---- the kernel's GPU files ---------------------------------------------- */
static char dir[128];
static int nrow, mhz_of[16], uv_of[16];		/* volt_table as it was */
static long old_cap, old_min, old_max, old_ram;
static int touched, ram_held;
static volatile int want_mhz;

static int gpu_put(const char *name, const char *f, ...)
{
	char p[192], b[48];
	va_list a;
	va_start(a, f);
	vsnprintf(b, sizeof b, f, a);
	va_end(a);
	snprintf(p, sizeof p, "%s/%s", dir, name);
	return put(p, b);
}

static long gpu_get(const char *name)
{
	char p[192];
	snprintf(p, sizeof p, "%s/%s", dir, name);
	return get_num(p);
}

static int row(int mhz)
{
	for (int i = 0; i < nrow; i++)
		if (mhz_of[i] == mhz)
			return i;
	return -1;
}

static int read_volts(int *mhz, int *uv)
{
	char p[192];
	int n = 0;
	snprintf(p, sizeof p, "%s/volt_table", dir);
	FILE *f = OPEN(p);
	if (!f)
		return 0;
	while (n < 16 && fscanf(f, "%d %d", &mhz[n], &uv[n]) == 2)
		n++;
	fclose(f);
	return n;
}

static int find_gpu(void)
{
	static const char *where[] = { FIND_DIR, FIND_DIR "/platform" };
	for (int i = 0; i < 2 && !dir[0]; i++) {
		DIR *d = opendir(where[i]);
		struct dirent *e;
		while (d && (e = readdir(d))) {
			size_t n = strlen(e->d_name);
			if (n > 5 && n < 32 && !strcmp(e->d_name + n - 5, ".mali"))
				snprintf(dir, sizeof dir, "%s/%.31s", where[i], e->d_name);
		}
		if (d)
			closedir(d);
	}
	nrow = dir[0] ? read_volts(mhz_of, uv_of) : 0;
	return nrow;
}

static int set_volt(int mhz, int uv)
{
	int m[16], v[16], n, i = row(mhz);
	if (i < 0 || gpu_put("volt_table", "%d %d", mhz, uv))
		return -1;
	n = read_volts(m, v);
	return i < n && m[i] == mhz && v[i] == uv ? 0 : -1;
}

/* one fixed speed */
static void fix(int mhz)
{
	want_mhz = mhz;
	touched = 1;
	gpu_put("dvfs_min_lock", "0");
	gpu_put("max_clock", "%d", mhz);
	gpu_put("dvfs_max_lock", "%d", mhz);
	gpu_put("dvfs_min_lock", "%d", mhz);
}

static void leave(void)
{
	if (touched) {
		gpu_put("dvfs_min_lock", "0");
		gpu_put("max_clock", "%ld", old_cap);
		gpu_put("dvfs_max_lock", "%ld", old_max > 0 ? old_max : 0);
		for (int i = 0; i < nrow; i++)
			gpu_put("volt_table", "%d %d", mhz_of[i], uv_of[i]);
		if (old_min > 0)
			gpu_put("dvfs_min_lock", "%ld", old_min);
	}
	if (ram_held && old_ram > 0) {
		char b[24];
		snprintf(b, sizeof b, "%ld", old_ram);
		put(RAM "max_freq", b);
	}
	put("/sys/power/wake_unlock", "gpulab");
}

static void on_signal(int s)
{
	leave();
	_exit(128 + s);
}

/* ---- watching ------------------------------------------------------------ */
static volatile int busy;		/* the GPU has work */
static volatile double beat;		/* last sign of life */
static volatile int seen_lo, seen_hi, seen_uv_lo, seen_uv_hi, seen_hot, seen_mv;
static volatile int looking, on, off;	/* looks at the clock while pictures are drawn */

static void watch_reset(void)
{
	seen_lo = seen_uv_lo = seen_mv = 1 << 30;
	seen_hi = seen_uv_hi = seen_hot = on = off = 0;
}

static void *watcher(void *arg)
{
	(void)arg;
	for (int n = 0;; n++) {
		int c = gpu_get("clock"), v = gpu_get("vol");
		if (busy && busy == 2 && c > 0) {
			if (c < seen_lo) seen_lo = c;
			if (c > seen_hi) seen_hi = c;
			if (looking) *(c == want_mhz ? &on : &off) += 1;
			if (v < seen_uv_lo && v > 500000) seen_uv_lo = v;	/* 500 mV is the standby in a pause */
			if (v > seen_uv_hi) seen_uv_hi = v;
		}
		if (n % 5 == 0) {
			int t = hottest();
			long b = get_num("/sys/class/power_supply/battery/voltage_now");
			if (t > seen_hot) seen_hot = t;
			if (b > 100000) b /= 1000;
			if (b > 0 && b < seen_mv) seen_mv = b;
		}
		if (busy && now() - beat > 20) {
			say("\nThe GPU hangs: no answer for 20 seconds. Everything goes back to normal. Restart the phone.\n");
			leave();
			_exit(3);
		}
		usleep(20000);
	}
	return NULL;
}

static double cool_down(int hot)		/* returns the seconds it took */
{
	double t0 = now();
	if (hottest() < hot)
		return 0;
	say("  [%d C, waits for %d C]\n", hottest(), COOL);
	while (hottest() > COOL && now() - t0 < 180)
		usleep(200000);
	return now() - t0;
}

/* ---- the GPU's work ------------------------------------------------------ */
#ifndef W
#define W	1024
#endif
#define NPIC	6			/* three of each kind */
#define GRID	96			/* mesh: 2 * GRID * GRID triangles, in two layers */
#define ALU	4096			/* work groups of 64 */

#define HEAD "#version 310 es\nprecision highp float; precision highp int; precision highp sampler2D; precision highp usampler2D;\n"

static const char VERT[] = HEAD
	"layout(location = 0) uniform uint seed;\n"
	"out vec4 v; out vec4 w;\n"
	"void main() {\n"		/* a crumpled sheet, nearer layer second */
	" int q = gl_VertexID / 6, c = gl_VertexID % 6, layer = gl_InstanceID;\n"
	" ivec2 g = ivec2(q % GRID, q / GRID) + ivec2(c == 1 || c == 2 || c == 4 ? 1 : 0, c == 2 || c == 4 || c == 5 ? 1 : 0);\n"
	" vec2 p = vec2(g) / float(GRID);\n"
	" uint h = (uint(g.x) * 7919u + uint(g.y) * 104729u + seed) * 2654435761u;\n"
	" bool edge = g.x == 0 || g.y == 0 || g.x == GRID || g.y == GRID;\n"
	" vec2 j = edge ? vec2(0.0) : (vec2(h >> 24u, h >> 16u & 255u) / 255.0 - 0.5) * 0.7 / float(GRID);\n"
	" v = vec4(p * 7.0, float(h >> 8u & 255u) / 255.0, float(seed & 63u) * 0.03125);\n"
	" w = vec4(p.yx, float(layer), float(h & 255u) / 255.0);\n"
	" gl_Position = vec4((p + j) * 2.0 - 1.0, 0.5 - 0.4 * float(layer) + 0.3 * w.w, 1.0);\n"
	"}\n";
static const char F_SHADE[] = HEAD
	"in vec4 v; in vec4 w;\n"
	"layout(binding = 0) uniform sampler2D tex;\n"
	"layout(location = 0) out uvec4 o;\n"
	"void main() {\n"
	" vec4 a = fract(v), b = v.wzyx * 0.7 + w; uvec4 k = uvec4(gl_FragCoord.xyxy) * uvec4(3u, 5u, 7u, 11u) + 77u;\n"
	" for (int i = 0; i < 16; i++) {\n"
	"  a = fract(a * b + vec4(0.37, 0.61, 0.13, 0.83));\n"
	"  b = b * 0.875 + textureLod(tex, a.xy * 3.0 + b.zw * 0.0625, a.z * 6.0);\n"
	"  a = a * 0.75 + inversesqrt(b * b + 0.5) * 0.25;\n"
	"  b.x += sin(a.w * 3.0) * 0.5; b.y += sqrt(a.z + 0.25);\n"
	"  k = k * 1664525u + floatBitsToUint(a); k ^= k >> 13u;\n"
	" }\n"
	" o = k ^ floatBitsToUint(b);\n"
	"}\n";
static const char F_BLEND[] = HEAD
	"in vec4 v; in vec4 w;\n"
	"layout(binding = 0) uniform sampler2D tex;\n"
	"layout(location = 0) out vec4 o;\n"
	"void main() {\n"
	" vec4 c = texture(tex, v.xy) + texture(tex, v.yx * 1.7 + w.zw) * 0.5 + texture(tex, v.xy * 0.31 + v.wz);\n"
	" vec3 n = normalize(c.xyz - 0.8 + w.xyz * 0.1); float d = max(dot(n, normalize(vec3(0.3, 0.6, 0.7))), 0.0);\n"
	" o = vec4(c.xyz * (0.15 + 0.35 * d) + pow(d, 24.0) * 0.2, 0.2 + 0.25 * c.w);\n"
	"}\n";
#define CMP(S) HEAD \
	"layout(local_size_x = 8, local_size_y = 8) in;\n" \
	"layout(binding = 0) uniform " S " want; layout(binding = 1) uniform " S " got;\n" \
	"layout(std430, binding = 2) buffer R { uint bad, done, x, y; uvec4 a, b; };\n" \
	"void main() { ivec2 p = ivec2(gl_GlobalInvocationID.xy);\n" \
	" if (texelFetch(want, p, 0) != texelFetch(got, p, 0) && atomicAdd(bad, 1u) == 0u) {\n" \
	"  x = uint(p.x); y = uint(p.y); a = uvec4(texelFetch(want, p, 0)" , "); b = uvec4(texelFetch(got, p, 0)" , "); }\n" \
	" if (gl_LocalInvocationIndex == 0u) atomicAdd(done, 1u); }\n"
static const char C_ALU[] = HEAD	/* nothing but registers. The sum of all results is checked */
	"layout(local_size_x = 64) in;\n"
	"layout(std430, binding = 2) buffer R { uint bad, done, x, y; uvec4 a, b; };\n"
	"void main() { uvec4 k = gl_GlobalInvocationID.xxxx * uvec4(1u, 3u, 5u, 7u) + 1u;\n"
	" vec4 f = vec4(k & 1023u) * 0.0009765625, g = f.wzyx + 0.5;\n"
	" for (int i = 0; i < 96; i++) {\n"
	"  k = k * 1664525u + 1013904223u; f = f * g + 0.21; g = g * 0.8125 - f * 0.375; k ^= k >> 15u; f = f * 0.5 + g * g * 0.125;\n"
	" }\n"
	" k ^= floatBitsToUint(f) ^ floatBitsToUint(g);\n"
	" atomicAdd(x, k.x ^ k.y ^ k.z ^ k.w);\n"
	" if (gl_LocalInvocationIndex == 0u) atomicAdd(done, 1u); }\n";

struct res { uint32_t bad, done, x, y, want[4], got[4]; };
static GLuint p_shade, p_blend, p_cmpu, p_cmpf, p_alu, res_buf, tex, fbo[2], pic[2], depth, ref[NPIC];
static uint32_t alu_sum;
static int alu_known;

static GLuint compile(GLenum type, const char *src)
{
	GLuint s = glCreateShader(type);
	GLint ok = 0;
	glShaderSource(s, 1, &src, NULL);
	glCompileShader(s);
	glGetShaderiv(s, GL_COMPILE_STATUS, &ok);
	if (!ok) {
		char log[1024] = "";
		glGetShaderInfoLog(s, sizeof log, NULL, log);
		say("GPU program: %s\n", log);
	}
	return s;
}

static GLuint program(const char *vs, const char *fs)
{
	GLuint p = glCreateProgram();
	GLint ok = 0;
	if (vs) {
		static char v[4096];		/* GRID is ours, not the shader's */
		snprintf(v, sizeof v, "#version 310 es\n#define GRID %d\n%s", GRID, strchr(vs, '\n') + 1);
		glAttachShader(p, compile(GL_VERTEX_SHADER, v));
		glAttachShader(p, compile(GL_FRAGMENT_SHADER, fs));
	} else {
		glAttachShader(p, compile(GL_COMPUTE_SHADER, fs));
	}
	glLinkProgram(p);
	glGetProgramiv(p, GL_LINK_STATUS, &ok);
	return ok ? p : 0;
}

static GLuint texture2d(GLenum format, int levels, int size)
{
	GLuint t;
	glGenTextures(1, &t);
	glBindTexture(GL_TEXTURE_2D, t);
	glTexStorage2D(GL_TEXTURE_2D, levels, format, size, size);
	glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, levels > 1 ? GL_LINEAR_MIPMAP_LINEAR : GL_NEAREST);
	glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, levels > 1 ? GL_LINEAR : GL_NEAREST);
	return t;
}

static const char *gl_open(void)
{
	static const EGLint want[] = { EGL_SURFACE_TYPE, EGL_PBUFFER_BIT, EGL_RENDERABLE_TYPE, 0x40 /* ES3 */, EGL_NONE };
	static const EGLint size[] = { EGL_WIDTH, 16, EGL_HEIGHT, 16, EGL_NONE };
	static const EGLint ver[] = { 0x3098, 3, 0x30FB, 1, EGL_NONE };
	static const char *cmp[2][3] = { { CMP("usampler2D") }, { CMP("sampler2D") } };
	EGLConfig c;
	EGLint n = 0;
	EGLDisplay d = eglGetDisplay(EGL_DEFAULT_DISPLAY);

	if (d == EGL_NO_DISPLAY || !eglInitialize(d, NULL, NULL))
		return "display";
	eglBindAPI(EGL_OPENGL_ES_API);
	if (!eglChooseConfig(d, want, &c, 1, &n) || n < 1)
		return "config";
	EGLSurface s = eglCreatePbufferSurface(d, c, size);
	EGLContext x = eglCreateContext(d, c, EGL_NO_CONTEXT, ver);
	if (s == EGL_NO_SURFACE || x == EGL_NO_CONTEXT || !eglMakeCurrent(d, s, s, x))
		return "context";
	for (int i = 0; i < 2; i++) {
		char src[2048];
		if (i)			/* bits of the bytes */
			snprintf(src, sizeof src, "%s * 255.0 + 0.5%s * 255.0 + 0.5%s", cmp[i][0], cmp[i][1], cmp[i][2]);
		else
			snprintf(src, sizeof src, "%s%s%s", cmp[i][0], cmp[i][1], cmp[i][2]);
		*(i ? &p_cmpf : &p_cmpu) = program(NULL, src);
	}
	p_shade = program(VERT, F_SHADE);
	p_blend = program(VERT, F_BLEND);
	p_alu = program(NULL, C_ALU);
	if (!p_shade || !p_blend || !p_cmpu || !p_cmpf || !p_alu)
		return "program";

	static uint32_t px[512 * 512];
	tex = texture2d(GL_RGBA8, 10, 512);
	for (uint32_t i = 0, r = 1; i < 512 * 512; i++) {
		r = r * 1664525u + 1013904223u;
		px[i] = (r ^ r >> 16) + (i % 512 ^ i / 512) * 0x00010203u;
	}
	glTexSubImage2D(GL_TEXTURE_2D, 0, 0, 0, 512, 512, GL_RGBA, GL_UNSIGNED_BYTE, px);
	glGenerateMipmap(GL_TEXTURE_2D);
	glGenRenderbuffers(1, &depth);
	glBindRenderbuffer(GL_RENDERBUFFER, depth);
	glRenderbufferStorage(GL_RENDERBUFFER, GL_DEPTH_COMPONENT24, W, W);
	glGenFramebuffers(2, fbo);
	for (int i = 0; i < 2; i++) {
		pic[i] = texture2d(i ? GL_RGBA8 : GL_RGBA32UI, 1, W);
		glBindFramebuffer(GL_FRAMEBUFFER, fbo[i]);
		glFramebufferTexture2D(GL_FRAMEBUFFER, GL_COLOR_ATTACHMENT0, GL_TEXTURE_2D, pic[i], 0);
		glFramebufferRenderbuffer(GL_FRAMEBUFFER, GL_DEPTH_ATTACHMENT, GL_RENDERBUFFER, depth);
		if (glCheckFramebufferStatus(GL_FRAMEBUFFER) != GL_FRAMEBUFFER_COMPLETE)
			return "picture";
	}
	for (int i = 0; i < NPIC; i++)
		ref[i] = texture2d(i & 1 ? GL_RGBA8 : GL_RGBA32UI, 1, W);
	glGenBuffers(1, &res_buf);
	glBindBuffer(GL_SHADER_STORAGE_BUFFER, res_buf);
	glBufferData(GL_SHADER_STORAGE_BUFFER, sizeof(struct res), NULL, GL_DYNAMIC_READ);
	GLuint va;
	glGenVertexArrays(1, &va);
	glBindVertexArray(va);
	glViewport(0, 0, W, W);
	return glGetError() ? "memory" : NULL;
}

static void draw(int i)
{
	static const GLuint zero[4];
	static const GLfloat black[4], far_ = 1;
	GLuint p = i & 1 ? p_blend : p_shade;

	glBindFramebuffer(GL_FRAMEBUFFER, fbo[i & 1]);
	if (i & 1)
		glClearBufferfv(GL_COLOR, 0, black);
	else
		glClearBufferuiv(GL_COLOR, 0, zero);
	glEnable(GL_DEPTH_TEST);
	glDepthMask(GL_TRUE);
	glClearBufferfv(GL_DEPTH, 0, &far_);
	glActiveTexture(GL_TEXTURE0);
	glBindTexture(GL_TEXTURE_2D, tex);
	glUseProgram(p);
	if (i & 1) {
		glDisable(GL_DEPTH_TEST);
		glEnable(GL_BLEND);
		glBlendFunc(GL_SRC_ALPHA, GL_ONE_MINUS_SRC_ALPHA);
	} else {
		glDepthFunc(GL_LEQUAL);
		glDisable(GL_BLEND);
	}
	for (int k = 0; k < (i & 1 ? 4 : 1); k++) {
		glProgramUniform1ui(p, 0, i * 977 + k * 31 + 5);
		glDrawArraysInstanced(GL_TRIANGLES, 0, GRID * GRID * 6, 2);
	}
}

static void check(int i)
{
	glBindFramebuffer(GL_FRAMEBUFFER, 0);
	glMemoryBarrier(GL_ALL_BARRIER_BITS);
	glUseProgram(i & 1 ? p_cmpf : p_cmpu);
	glActiveTexture(GL_TEXTURE0);
	glBindTexture(GL_TEXTURE_2D, ref[i]);
	glActiveTexture(GL_TEXTURE1);
	glBindTexture(GL_TEXTURE_2D, pic[i & 1]);
	glDispatchCompute(W / 8, W / 8, 1);
	glBindTexture(GL_TEXTURE_2D, 0);
	glMemoryBarrier(GL_ALL_BARRIER_BITS);
}

static void begin(void)
{
	struct res z = { 0 };
	glBindBufferBase(GL_SHADER_STORAGE_BUFFER, 2, res_buf);
	glBufferSubData(GL_SHADER_STORAGE_BUFFER, 0, sizeof z, &z);
	beat = now();
	busy = 1;
}

/* waits for the GPU, -1 if it didn't do all of the work */
static int end(uint32_t done, struct res *r)
{
	glMemoryBarrier(GL_ALL_BARRIER_BITS);
	glFinish();
	busy = 0;
	glBindBuffer(GL_SHADER_STORAGE_BUFFER, res_buf);
	void *m = glMapBufferRange(GL_SHADER_STORAGE_BUFFER, 0, sizeof *r, GL_MAP_READ_BIT);
	if (!m)
		return -1;
	memcpy(r, m, sizeof *r);
	glUnmapBuffer(GL_SHADER_STORAGE_BUFFER);
	return glGetError() || r->done != done ? -1 : 0;
}

/* arithmetic per second, -1 on a GPU fault, -2 if a result was wrong */
static double speed(void)
{
	double best = 0;
	for (int k = 0; k < 6; k++) {
		struct res r;
		begin();
		glUseProgram(p_alu);
		for (int i = 0; i < 2; i++)		/* wakes it up, not timed */
			glDispatchCompute(ALU, 1, 1);
		glFinish();
		busy = 2;
		double t = now();
		for (int i = 0; i < 8; i++)
			glDispatchCompute(ALU, 1, 1);
		glFinish();
		t = now() - t;
		if (end(10 * ALU, &r))
			return -1;
		if (!alu_known) {
			alu_sum = r.x;
			alu_known = 1;
		}
		if (r.x != alu_sum)
			return -2;
		if (8 / t > best)
			best = 8 / t;
	}
	return fake_rate(best);
}

static unsigned long pictures;
static int quiet;

/* draws and checks all pictures; the number of wrong pixels, -1 on a GPU fault */
static int round_(int pause)
{
	struct res r;
	begin();
	busy = 2;
	for (int i = 0; i < NPIC; i++) {
		draw(i);
		fake_error(i);
		check(i);
		if (pause) {			/* from full load to nothing and back */
			glFinish();
			busy = 1;
			usleep(rand() % 9000);
			busy = 2;
		}
	}
	if (end(NPIC * (W / 8) * (W / 8), &r))
		return -1;
	pictures += NPIC;
	if (r.bad && !quiet)
		say("  WRONG PICTURE: %u pixels, the first at %u,%u: %08x %08x %08x %08x instead of %08x %08x %08x %08x\n", r.bad, r.x, r.y,
		    r.got[0], r.got[1], r.got[2], r.got[3], r.want[0], r.want[1], r.want[2], r.want[3]);
	return r.bad;
}

/* the pictures as the GPU draws them now */
static int reference(void)
{
	for (int i = 0; i < NPIC; i++) {
		beat = now();
		busy = 1;
		draw(i);
		glActiveTexture(GL_TEXTURE0);
		glBindTexture(GL_TEXTURE_2D, ref[i]);
		glCopyTexSubImage2D(GL_TEXTURE_2D, 0, 0, 0, 0, 0, W, W);
		glFinish();
		busy = 0;
	}
	if (glGetError())
		return -1;
	for (int k = 0; k < 8; k++)
		if (round_(k & 1))
			return -1;
	return 0;
}

/* ---- the tests ----------------------------------------------------------- */
static double base_rate;

static void state(const char *f, ...)
{
	char b[64];
	va_list a;
	va_start(a, f);
	int n = vsnprintf(b, sizeof b, f, a);
	va_end(a);
	int fd = open(DIR_ "gpulab.state", O_WRONLY | O_CREAT | O_APPEND, 0644);
	if (fd >= 0) {
		(void)!write(fd, b, n);
		fsync(fd);
		close(fd);
	}
}

/* what earlier runs say about a voltage, also one that never ended: 1 failed, 0 clean, -1 unknown */
static int known(int mhz, int uv)
{
	FILE *f = fopen(DIR_ "gpulab.state", "r");
	char what[16];
	int m, v, r = -1;
	while (f && fscanf(f, "%15s %d %d", what, &m, &v) == 3)
		if (m == mhz && v == uv)
			r = strcmp(what, "clean") != 0;
	if (f)
		fclose(f);
	return r;
}

/* sets a speed and waits until the kernel has switched, which takes work for the GPU */
static int settle(int mhz)
{
	struct res r;
	fix(mhz);
	for (double t0 = now(); now() - t0 < 2;) {
		begin();
		glUseProgram(p_alu);
		glDispatchCompute(ALU, 1, 1);
		glFlush();
		int c = gpu_get("clock");
		if (end(ALU, &r))
			return -1;
		if (c == mhz)
			break;
	}
	return 0;
}

/* 0 clean, 1 failed, -1 the speed or voltage could not be set */
static int test(int mhz, int uv, int secs)
{
	const char *why = NULL;
	double rate = 0, t0, want = (double)mhz / BASE;

	cool_down(HOT);
	if (set_volt(mhz, uv)) {
		say("The kernel refuses %d MHz at %g mV.\n", mhz, uv / 1000.);
		return -1;
	}
	say("%4d MHz %7.2f mV: ", mhz, uv / 1000.);
	state("start %d %d\n", mhz, uv);
	pictures = 0;
	if (settle(mhz))
		why = "the GPU gave up";
	watch_reset();
	if (!why)
		rate = speed();
	if (rate < 0)
		why = rate < -1 ? "wrong arithmetic" : "the GPU gave up";
	t0 = now();
	for (int k = 0; !why && now() - t0 < secs; k++) {
		int r = round_(k % 4 == 3);
		if (r)
			why = r < 0 ? "the GPU gave up" : "wrong pictures";
		else
			t0 += cool_down(HOT + 6);	/* the kernel's own limit is 95 */
	}
	double last = why ? 0 : speed();
	if (!why && last < 0)
		why = "wrong arithmetic";
	int lo = seen_lo, hi = seen_hi, ulo = seen_uv_lo, uhi = seen_uv_hi;
	fix(BASE);
	state("%s %d %d\n", why ? "bad" : "clean", mhz, uv);
	if (why) {
		say("(ran at %d to %d MHz, %g to %g mV, arithmetic %+.1f %%, %+.1f %% expected)\n", lo, hi, ulo / 1000., uhi / 1000., rate * 100 / base_rate - 100, want * 100 - 100);
		say("FAILED after %.0f s: %s (%d C)\n", now() - t0, why, seen_hot);
		if (settle(BASE) || reference()) {
			say("The GPU isn't right at %d MHz now either. Restart the phone and run the same command again, it goes on from here.\n", BASE);
			leave();
			_exit(3);
		}
		return 1;
	}
	if (last > rate)
		rate = last;
	double got = rate / base_rate;
	say("clean, %lu pictures, arithmetic %+.1f %% (%+.1f %% expected), %d C, battery %.2f V\n", pictures, got * 100 - 100, want * 100 - 100, seen_hot, seen_mv / 1000.);
	if (seen_mv < 3500)
		say("  [the battery is low, charge it before going on]\n");
	if (lo != mhz || hi != mhz || ulo != uhi || ulo > uv + 6250 || ulo < uv - 6250)
		say("  note: the kernel reported %d to %d MHz and %g to %g mV\n", lo, hi, ulo / 1000., uhi / 1000.);
	if (got < want * 0.985 || got > want * 1.015) {
		say("  NOT PROVEN: the GPU's arithmetic doesn't match %d MHz\n", mhz);
		return -1;
	}
	return 0;
}

static int prepare(int hold_ram)
{
	const char *e;
	char b[24];
	int i = row(BASE);

	if (i < 0 || mhz_of[0] <= 852) {
		say("This kernel has no GPU step above 852 MHz.\n");
		return -1;
	}
	old_cap = gpu_get("max_clock");
	old_min = gpu_get("dvfs_min_lock");
	old_max = gpu_get("dvfs_max_lock");
	put("/sys/power/wake_lock", "gpulab");
	if (hold_ram && (old_ram = get_num(RAM "max_freq")) > 1552000) {
		ram_held = 1;			/* so an error can only be the GPU's */
		snprintf(b, sizeof b, "%d", 1552000);
		put(RAM "max_freq", b);
	}
	pthread_t t;
	watch_reset();
	pthread_create(&t, NULL, watcher, NULL);
	if ((e = gl_open())) {
		say("The GPU driver didn't start (%s).\n", e);
		return -1;
	}
	settle(BASE);
	cool_down(HOT);
	if (reference()) {
		say("The GPU doesn't draw the same picture twice at %d MHz and %g mV. An undervolt? Set it back to the kernel's voltage.\n", BASE, uv_of[i] / 1000.);
		return -1;
	}
	watch_reset();
	base_rate = speed();
	if (base_rate <= 0 || seen_lo != BASE || seen_hi != BASE) {
		say("The GPU doesn't stay at %d MHz (%d to %d).\n", BASE, seen_lo, seen_hi);
		return -1;
	}
	say("%4d MHz %7.2f mV: the reference, %d C, RAM at %ld MHz\n", BASE, uv_of[i] / 1000., hottest(), get_num(RAM "cur_freq") / 1000);
	return 0;
}

/* a fair first guess */
static int first_uv(int mhz)
{
	return uv_of[row(852)] + (mhz > 972 ? 75000 : mhz > 940 ? 50000 : mhz > 852 ? 25000 : 0);
}

/* a voltage that failed before isn't tried again */
static int try_once(int mhz, int uv, int secs)
{
	if (known(mhz, uv) != 1)
		return test(mhz, uv, secs);
	say("%4d MHz %7.2f mV: failed in an earlier run\n", mhz, uv / 1000.);
	return 1;
}

/*
 * A voltage for a speed: the lowest clean one plus a margin, 0 if there is none up to `top`.
 * More voltage can be worse too, so it starts low and the margin is tested as well.
 */
static int find(int mhz, int top)
{
	int v, r = 1, low, most = 0;

	if (row(mhz) < 0) {
		say("No such speed.\n");
		return 0;
	}
	v = first_uv(mhz);
	low = uv_of[row(852)] - 50000;
	if (v > top)
		v = top;
	for (; v <= top && (r = try_once(mhz, v, SECS)) == 1; v += STEP)
		;
	if (r)
		return 0;
	while (v - STEP >= low && !(r = try_once(mhz, v - STEP, SECS)))
		v -= STEP;
	if (r < 0)
		return 0;
	for (; v <= top && (r = test(mhz, v, SECS * 3)) == 1; v += STEP)	/* a longer look at the lowest one */
		;
	if (r || v > top)
		return 0;
	for (int u = v + STEP; u <= v + 2 * MARGIN && u <= top && !try_once(mhz, u, SECS); u += STEP)
		most = u;
	if (most < v)
		most = v;
	r = most - v >= 2 * MARGIN || most == top ? v + MARGIN : v + (most - v) / 2 / 6250 * 6250;	/* narrow: its middle */
	if (r > most)
		r = most;
	say("%4d MHz: clean from %.6g to %.6g mV%s, best %.6g mV\n\n", mhz, v / 1000., most / 1000.,
	    most - v < 2 * MARGIN && most < top ? " and not above" : "", r / 1000.);
	return r;
}

/*
 * Where a speed works: at each voltage three kinds of load, each on its own. Doesn't stop at
 * an error but counts, because more voltage isn't always better.
 */
static int map(int mhz, int from, int to)
{
	static const char *kind[] = { "steady", "pauses", "switches" };
	int uv[32], n = 0, start = first_uv(mhz), lower = 1;

	if (start < from || start > to)
		start = from;
	for (int v = start; v <= to && n < 32; v += STEP)
		uv[n++] = v;
	for (int v = start - STEP; v >= from && n < 32; v -= STEP)	/* the risky end last */
		uv[n++] = v;
	say("%d MHz, %g to %g mV, how many rounds of six pictures were wrong:\n", mhz, from / 1000., to / 1000.);
	for (int i = 0; i < n && (lower || uv[i] >= start); i++) {
		int bad = 0, gone = 0;
		cool_down(65);
		if (set_volt(mhz, uv[i]))
			return 1;
		say("%8.2f mV", uv[i] / 1000.);
		state("start %d %d\n", mhz, uv[i]);
		watch_reset();
		quiet = 1;
		for (int k = 0; k < 3 && !gone; k++) {
			double t0 = now(), first = 0;
			int wrong = 0, rounds = 0;
			unsigned pixels = 0;
			for (; now() - t0 < SECS / 3. && !gone; rounds++) {
				if (k == 2)
					fix(BASE);
				if ((k == 2 || !rounds) && settle(mhz))
					gone = 1;
				looking = 1;
				int b = gone ? -1 : round_(k == 1);
				looking = 0;
				if (!b)
					continue;
				if (!wrong++)
					first = now() - t0;
				if (b < 0)
					gone = 1;
				else
					pixels += b;
			}
			bad += wrong;
			say(" | %s %d of %d", kind[k], wrong, rounds);
			if (pixels)
				say(" (%u pixels, first after %.1f s)", pixels, first);
		}
		quiet = 0;
		fix(BASE);
		state("%s %d %d\n", bad ? "bad" : "clean", mhz, uv[i]);
		say(" | %d C, %.2f V%s", seen_hot, seen_mv / 1000., gone ? " | the GPU gave up" : "");
		if (off)
			say(" | %d of %d looks not at %d MHz, lowest %d", off, off + on, mhz, seen_lo);
		say("\n");
		if (!gone)
			continue;
		if (settle(BASE) || reference()) {
			say("The GPU isn't right at %d MHz now either. Restart the phone.\n", BASE);
			return 1;
		}
		if (uv[i] <= start)
			lower = 0;		/* less voltage won't help */
	}
	return 0;
}

static int long_test(int mhz, int uv, int minutes)
{
	int i = row(mhz), other[] = { 266, 544, 700, 772, 852 }, changes = 0;
	double t0 = now(), told = t0, rest = 0;

	if (i < 0 || test(mhz, uv, SECS / 2))
		return 1;
	say("Now %d minutes with speed changes and the RAM as the kernel sets it.\n", minutes);
	state("start %d %d\n", mhz, uv);
	watch_reset();
	unsigned long total = 0;
	while (now() - t0 - rest < minutes * 60) {
		pictures = 0;
		fix(mhz);
		int r = 0;
		for (int k = 0; k < 6 && !r; k++)
			r = round_(k & 1);
		if (!r) {
			gpu_put("dvfs_min_lock", "0");
			gpu_put("dvfs_max_lock", "%d", other[rand() % 5]);
			r = round_(1);
			changes += 2;
		}
		total += pictures;
		if (r) {
			state("bad %d %d\n", mhz, uv);
			fix(BASE);
			say("FAILED after %.0f s: %s (%d C)\n", now() - t0 - rest, r < 0 ? "the GPU gave up" : "wrong pictures", seen_hot);
			return 1;
		}
		if (now() - told > 30) {
			told = now();
			say("  %3.0f s, %lu pictures clean, %d speed changes, up to %d C, RAM %ld MHz, battery down to %.2f V\n", told - t0 - rest, total, changes, seen_hot, get_num(RAM "cur_freq") / 1000, seen_mv / 1000.);
		}
		rest += cool_down(HOT);
	}
	state("clean %d %d\n", mhz, uv);
	say("%d MHz at %g mV: CLEAN, %lu pictures, %d speed changes\n", mhz, uv / 1000., total, changes);
	return 0;
}

/* what the power chip really gives, in mV */
static double supply(const char *want)
{
	for (int i = 0; i < 80; i++) {
		char p[96], b[32];
		snprintf(p, sizeof p, "/sys/class/regulator/regulator.%d/name", i);
		int f = open(p, O_RDONLY | O_CLOEXEC), n;
		if (f < 0)
			continue;
		n = read(f, b, sizeof b - 1);
		close(f);
		b[n > 0 ? n : 0] = 0;
		b[strcspn(b, "\n")] = 0;
		if (strcmp(b, want))
			continue;
		snprintf(p, sizeof p, "/sys/class/regulator/regulator.%d/microvolts", i);
		return get_num(p) / 1000.;
	}
	return 0;
}

static void info(void)
{
	char b[256] = "";
	int f = open("/proc/version", O_RDONLY);
	if (f >= 0) {
		int n = read(f, b, sizeof b - 1);
		b[n > 0 ? strcspn(b, "(") : 0] = 0;
		close(f);
	}
	say("%s\nGPU %ld MHz at %g mV, highest allowed %ld MHz. RAM %ld MHz at %g mV, highest allowed %ld MHz. Hottest sensor %d C\nGPU voltages:", b,
	    gpu_get("clock"), supply("vdd_g3d"), gpu_get("max_clock"), get_num(RAM "cur_freq") / 1000, supply("vdd_mif"), get_num(RAM "max_freq") / 1000, hottest());
	for (int i = 0; i < nrow; i++)
		say(" %d:%g", mhz_of[i], uv_of[i] / 1000.);
	say("\n");
}

int main(int n, char **a)
{
	const char *cmd = n > 1 ? a[1] : "info";
	int mhz = n > 2 ? atoi(a[2]) : 0, uv = n > 3 ? (int)(atof(a[3]) * 1000 + 0.5) : 0, len = n > 4 ? atoi(a[4]) : 0, r = 0;

	logfd = open(DIR_ "gpulab.txt", O_WRONLY | O_CREAT | O_APPEND | O_CLOEXEC, 0644);
	if (!find_gpu()) {
		say("This isn't Insomniac Kernel Zero, or it isn't run as root.\n");
		return 1;
	}
	if (uv && (uv < 500000 || uv > MOST || uv % 6250)) {
		say("Voltages are 500 to %d mV in steps of 6.25 mV.\n", MOST / 1000);
		return 1;
	}
	for (int s, i = 0; (s = (int[]){ SIGINT, SIGTERM, SIGHUP, SIGPIPE, SIGSEGV, SIGABRT, 0 }[i]); i++)
		signal(s, on_signal);
	srand(time(NULL));
	info();
	if (!strcmp(cmd, "find") && (!mhz || row(mhz) >= 0)) {
		if (!prepare(1)) {
			int from = mhz ? row(mhz) : row(852) - 1, to = mhz ? from : 0, got[16] = { 0 }, i;
			for (i = from; i >= to && (got[i] = find(mhz_of[i], uv ? uv : KERNEL)); i--)
				;			/* slowest first, up to the first that fails */
			for (int k = from; k >= to && k >= i; k--) {
				if (got[k])
					say("RESULT %d MHz: %.6g mV\n", mhz_of[k], got[k] / 1000.);
				else
					say("RESULT %d MHz: not clean up to %g mV\n", mhz_of[k], (uv ? uv : KERNEL) / 1000.);
			}
		}
	} else if ((!strcmp(cmd, "try") || !strcmp(cmd, "long")) && row(mhz) >= 0) {
		if (!uv)
			uv = uv_of[row(mhz)];
		if (!(r = prepare(cmd[0] == 't')))
			r = cmd[0] == 't' ? test(mhz, uv, len > 0 ? len : SECS) : long_test(mhz, uv, len > 0 ? len : 5);
	} else if (!strcmp(cmd, "map") && row(mhz) >= 0) {
		int from = uv ? uv : uv_of[row(852)], to = n > 4 ? (int)(atof(a[4]) * 1000 + 0.5) : KERNEL;
		if (to < from || to > MOST || to % 6250) {
			say("The second voltage must be higher, at most %d mV, in steps of 6.25 mV.\n", MOST / 1000);
			r = 1;
		} else if (!(r = prepare(1))) {
			r = map(mhz, from, to);
		}
	} else if (strcmp(cmd, "info")) {
		say("gpulab | map MHZ [FROM [TO]] | find [MHZ [mV]] | try MHZ [mV] [S] | long MHZ [mV] [MIN]\n");
		r = 1;
	}
	leave();
	return r != 0;
}
