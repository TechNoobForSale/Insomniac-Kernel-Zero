/* SPDX-License-Identifier: GPL-2.0
 *
 * Gradual throttling for the GPU772 kernel, after the heat guard of the InsomniacQ63
 * kernel. bake_heat.py compiles this and puts it in the place of Samsung's "step_wise"
 * code, which knew only full stops here: from 2100 to 1704 MHz at the first limit.
 *
 * Near the limit it looks 50 times a second. While the temperature is at the limit, or
 * will be there in a tenth of a second at the present climb, it takes one more speed step
 * away. Two degrees below the limit it gives one back every 0.2 s. CPU and GPU have a
 * limit each. The table in the device tree still sets everything for the CPU:
 *	stage 0		the limit, and the slowest speeds this code may go down to
 *	stages 1 to 4	full stops at once, in case the steps don't help
 * For the GPU, Samsung's full stops from 98 degrees up stay as they are.
 */
#define AT(type, p, offset)	(*(__typeof__(type) *)((char *)(p) + (offset)))
#define NULL			((void *)0)

/* struct thermal_zone_device */
#define TZ_POLLING(p)		AT(int, p, 0x2b8)
#define TZ_TEMP(p)		AT(int, p, 0x2bc)
#define TZ_OPS(p)		AT(char *, p, 0x2d8)
#define TZ_LIST			0x2f0
#define TZ_LOCK			0x328
#define OPS_TRIP_TEMP(p)	AT(int (*)(void *, int, unsigned long *), p, 0x30)
#define OPS_HOTPLUG(p)		AT(int (*)(void *), p, 0x70)
/* struct thermal_instance, from its place in the list */
#define IN_CDEV(p)		AT(char *, p, 0x20 - 0x80)
#define IN_TRIP(p)		AT(int, p, 0x28 - 0x80)
#define IN_UPPER(p)		AT(unsigned long, p, 0x30 - 0x80)
/* struct thermal_cooling_device, struct cpufreq_cooling_device */
#define CD_DATA(p)		AT(char *, p, 0x298)
#define CD_SET(p)		AT(int (*)(void *, unsigned long), AT(char *, p, 0x2a0), 0x10)
#define CC_STATE(p)		AT(unsigned int, p, 0x10)
#define CC_KHZ(p)		AT(unsigned int, p, 0x14)
#define CC_CPUS(p)		AT(unsigned long, p, 0x18)
/* struct exynos_context, struct kbase_device */
#define KB_PLATFORM(p)		AT(char *, p, 0x1d50)
#define PF_TABLE(p)		AT(char *, p, 0x60)
#define PF_ROWS(p)		AT(int, p, 0x68)
#define PF_TMU_ON(p)		AT(unsigned char, p, 0x135)
#define ROW_MHZ(p, i)		AT(int, p, 0x30 * (i))

#define FAST_LOOK	20		/* ms between two looks near a limit, the kernel's clock ticks every 10 */
#define SLOW_LOOK	500		/* Samsung's */
#define NEAR		8000		/* thousandths of a degree below the limit */
#define GPU_LIMIT	95000
#define GPU_STOP	98		/* from here Samsung's own stops hold the GPU at 350 MHz and less */
#define GPU_FLOOR	2		/* 350 MHz, the second slowest row */

struct guard {
	int fast, slow;			/* smoothed temperature, over about 2 and 10 looks */
	short steps, calm;
};
extern struct {
	unsigned long looked;		/* jiffies */
	struct guard cpu, gpu;
	int gpu_temp;			/* degrees, left here by gpu_heat below */
	int gpu_lock;			/* MHz, 0 = none, -1 = Samsung's stop was on */
	int base[2];			/* where the owner's own maximum is in the speed table */
} heat;
_Static_assert(sizeof(heat) == 48, "bake_heat.py keeps 48 bytes for it");
extern volatile unsigned long jiffies;
extern int gpu_cap;			/* the owner's maximum, Zero's max_clock file */
extern char *pkbdev;

void mutex_lock(void *);
void mutex_unlock(void *);
unsigned int cpufreq_quick_get_max(unsigned int cpu);
unsigned long cpufreq_cooling_get_level(unsigned int cpu, unsigned int khz);
int gpu_dvfs_clock_lock(int command, int who, int mhz);

static __attribute__((noinline)) int look(struct guard *g, int t, int limit, int most, int fresh)
{
	int ahead;

	if (fresh)
		g->fast = g->slow = t;
	g->fast += (t - g->fast) / 2;
	g->slow += (g->fast - g->slow) / 8;
	ahead = g->fast;
	if (g->fast > g->slow)
		ahead += g->fast - g->slow;

	if (ahead > limit - 100) {		/* the halving above never quite gets there */
		g->steps += ahead > limit + 2900 ? 3 : 1;
		g->calm = 0;
	} else if (ahead > limit - 1900) {
		g->calm = 0;
	} else if (++g->calm >= 10) {
		g->calm = 0;
		if (g->steps)
			g->steps--;
	}
	if (g->steps > most)
		g->steps = most;
	return g->steps;
}

static __attribute__((noinline)) void guard_gpu(int fresh)
{
	char *gpu = KB_PLATFORM(pkbdev), *row;
	int first, most, n, mhz;

	if (!gpu || !PF_TMU_ON(gpu))
		return;
	row = PF_TABLE(gpu);
	most = PF_ROWS(gpu) - GPU_FLOOR;
	for (first = 0; first < most && ROW_MHZ(row, first) > gpu_cap; first++)
		;
	n = look(&heat.gpu, heat.gpu_temp * 1000, GPU_LIMIT, most - first, fresh);
	mhz = n ? ROW_MHZ(row, first + n) : 0;
	if (heat.gpu_temp >= GPU_STOP) {
		heat.gpu_lock = -1;		/* cleared by Samsung's code when it ends its stop */
	} else if (mhz != heat.gpu_lock) {
		heat.gpu_lock = mhz;
		gpu_dvfs_clock_lock(mhz ? 0 : 2, 0, mhz);
	}
}

/* Called for every stage each time the kernel has read the sensors. One call does it all. */
int heat_guard(char *tz, int trip)
{
	unsigned long now = jiffies, limit, stop, stage[2] = { 0, 0 }, level[2];
	char *cdev[2] = { NULL, NULL }, *in;
	int temp = TZ_TEMP(tz), fresh, i, n, big, little, lead;

	if (trip)
		return 0;
	mutex_lock(tz + TZ_LOCK);
	if (now == heat.looked)
		goto out;
	fresh = now - heat.looked > 10;
	heat.looked = now;

	OPS_TRIP_TEMP(TZ_OPS(tz))(tz, 0, &limit);
	for (in = AT(char *, tz, TZ_LIST); in != tz + TZ_LIST; in = AT(char *, in, 0)) {
		i = !(CC_CPUS(CD_DATA(IN_CDEV(in))) & 1);	/* 0 = little cores, 1 = big cores */
		if (!IN_TRIP(in)) {
			cdev[i] = IN_CDEV(in);
			level[i] = IN_UPPER(in);
		} else if (!OPS_TRIP_TEMP(TZ_OPS(tz))(tz, IN_TRIP(in), &stop) && temp >= (long)stop && IN_UPPER(in) > stage[i]) {
			stage[i] = IN_UPPER(in);
		}
	}
	if (cdev[0] && cdev[1]) {
		if (!heat.cpu.steps)
			for (i = 0; i < 2; i++) {
				unsigned long own = cpufreq_cooling_get_level(4 * i, cpufreq_quick_get_max(4 * i));

				heat.base[i] = own > level[i] ? 0 : own;
			}
		/* One step for the big cores each time, the little ones follow at a quarter of that until the big ones are down. */
		big = level[1] - heat.base[1];
		little = level[0] - heat.base[0];
		lead = big - big / 4;
		n = look(&heat.cpu, temp, limit, lead + little, fresh);
		if (big > n)
			big = n;
		if (little > n / 4 && little > n - lead)
			little = n / 4 > n - lead ? n / 4 : n - lead;
		level[0] = n ? heat.base[0] + little : 0;
		level[1] = n ? heat.base[1] + big : 0;
		for (i = 0; i < 2; i++) {
			char *cc = CD_DATA(cdev[i]);

			if (stage[i] > level[i])
				level[i] = stage[i];
			/* any other change of the limits throws ours away: put it back */
			if (level[i] && cpufreq_quick_get_max(4 * i) > CC_KHZ(cc))
				CC_STATE(cc) = -1;
			CD_SET(cdev[i])(cdev[i], level[i]);
		}
	}

	guard_gpu(fresh);

	TZ_POLLING(tz) = heat.cpu.steps || heat.gpu.steps || temp >= (long)limit - NEAR ||
			 heat.gpu_temp * 1000 >= GPU_LIMIT - NEAR ? FAST_LOOK : SLOW_LOOK;
	if (OPS_HOTPLUG(TZ_OPS(tz)))
		OPS_HOTPLUG(TZ_OPS(tz))(tz);
out:
	mutex_unlock(tz + TZ_LOCK);
	return 0;
}

/*
 * In exynos_tmu_read(), on the way to the GPU driver: w0 = Samsung's stage, w20 = the
 * temperature, already lowered by 20 for the two cool stages. The first hot stage is the
 * guard's job now and goes on as "normal".
 */
__asm__(
"	.section .text.gpu_heat, \"ax\"\n"
"	.globl	gpu_heat\n"
"gpu_heat:\n"
"	cmp	w0, #2\n"
"	add	w1, w20, #20\n"
"	csel	w1, w1, w20, lo\n"
"	csel	w0, wzr, w0, eq\n"
"	adrp	x2, heat + 32\n"
"	str	w1, [x2, #:lo12:heat + 32]\n"
"	b	exynos_gpu_call_notifier\n"
"	.previous\n");
