/*
 * Runs gpulab on a PC (Mesa's software GPU) with a pretend phone: 940 MHz needs 906.25 mV,
 * 972 943.75, 1004 968.75 and 1052 MHz 1031.25 mV. Below that one pixel comes out wrong. Then checks what the tool found and that every setting is back.
 *
 * SPDX-License-Identifier: GPL-2.0
 */
#define FAKE
#define W	128
#ifndef DIR_
#define DIR_	"/tmp/gpulab-test/"
#endif
#define FIND_DIR	DIR_ "devices"
#define OPEN(p)	fake_volts()
#include <stdio.h>
#include <string.h>
#include <stdlib.h>
static int put(const char *path, const char *s);
static long get_num(const char *path);
static FILE *fake_volts(void);
static void fake_error(int i);
static double fake_rate(double r);
#define main gpulab_main
#include "gpulab.c"
#undef main

#define NROWS 12
static int fmhz[] = { 1052, 1004, 972, 940, 852, 772, 700, 600, 544, 420, 350, 266 };
static int fuv[] = { 1000000, 1000000, 975000, 950000, 925000, 862500, 825000, 781250, 750000, 700000, 700000, 700000 };
static long fcap = 772, fmin_, fmax_, framx = 1812000, fake_slow = 1;
static int need[] = { 1031250, 968750, 943750, 906250 }, crash_at;

static int fclock(void)
{
	int c = fmin_ > 0 ? fmin_ : 772;
	if (fmax_ > 0 && c > fmax_) c = fmax_;
	return c > fcap ? fcap : c;
}
static int frow(int m) { for (int i = 0; i < NROWS; i++) if (fmhz[i] == m) return i; return -1; }
static int put(const char *path, const char *s)
{
	const char *f = strrchr(path, '/') + 1;
	int m, v;
	if (!strcmp(f, "volt_table")) {
		if (sscanf(s, "%d %d", &m, &v) != 2 || frow(m) < 0 || v > MOST || v < 500000)
			return -1;
		fuv[frow(m)] = v;
	} else if (!strcmp(f, "max_clock")) fcap = atoi(s);
	else if (!strcmp(f, "dvfs_min_lock")) fmin_ = atoi(s);
	else if (!strcmp(f, "dvfs_max_lock")) fmax_ = atoi(s) == 1052 ? 0 : atoi(s);
	else if (!strcmp(f, "max_freq")) framx = atol(s);
	return 0;
}
static long get_num(const char *path)
{
	const char *f = strrchr(path, '/') + 1;
	if (!strcmp(f, "clock")) return fclock();
	if (!strcmp(f, "vol")) return fuv[frow(fclock())];
	if (!strcmp(f, "max_clock")) return fcap;
	if (!strcmp(f, "dvfs_min_lock")) return fmin_;
	if (!strcmp(f, "dvfs_max_lock")) return fmax_;
	if (!strcmp(f, "max_freq") || !strcmp(f, "cur_freq")) return framx;
	if (!strcmp(f, "temp")) return 45000;
	if (!strcmp(f, "voltage_now")) return 3900000;
	return -1;
}
static FILE *fake_volts(void)
{
	FILE *f = tmpfile();
	for (int i = 0; i < NROWS; i++) fprintf(f, "%d %d\n", fmhz[i], fuv[i]);
	rewind(f);
	return f;
}
static void fake_error(int i)
{
	int c = fclock(), k = c > 852 ? frow(c) : -1;
	if (getenv("TOOMUCH") && c == 940 && fuv[k] >= atoi(getenv("TOOMUCH")))	/* too much voltage */
		goto wrong;
	if (k < 0 || fuv[k] >= need[k] || !(i & 1) || (getenv("RARE") && rand() % 9))
		return;
	if (crash_at && fuv[k] <= crash_at) {
		(void)!write(1, "\n(the phone freezes)\n", 21);
		_exit(9);
	}
wrong:;
	static const GLfloat c1[] = { 0.2f, 0.4f, 0.6f, 1 };
	glEnable(GL_SCISSOR_TEST);
	glScissor(77, 33, 1, 1);
	glClearBufferfv(GL_COLOR, 0, c1);
	glDisable(GL_SCISSOR_TEST);
}
static double fake_rate(double r) { return r < 0 ? r : 1000.0 * (fake_slow ? fclock() : 772); }

int main(int n, char **a)
{
	if (getenv("CRASH")) crash_at = atoi(getenv("CRASH"));
	if (getenv("LIE")) fake_slow = 0;
	int before[NROWS], r;
	memcpy(before, fuv, sizeof before);
	r = gpulab_main(n, a);
	if (memcmp(before, fuv, sizeof before) || fcap != 772 || fmin_ || fmax_ || framx != 1812000) {
		puts("TEST: settings not restored");
		return 99;
	}
	puts("TEST: settings restored");
	return r;
}
