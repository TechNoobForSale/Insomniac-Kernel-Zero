// SPDX-License-Identifier: GPL-2.0
/*
 * crosswatch - who uses the crossbar's clock source, and what the crossbar runs at, while a game runs (Exynos 7420)
 *
 * The crossbar gets 600 MHz only if BUS1_PLL is slowed down from 668, and other blocks use that PLL at some of their levels.
 * This module looks every 2 ms and counts. It only reads, it changes no clock.
 *
 *   echo 1 > /proc/crosswatch     start from zero (stops by itself after 15 minutes)
 *   echo 0 > /proc/crosswatch     stop
 *   cat /proc/crosswatch          the result so far
 */
#include <linux/module.h>
#include <linux/clk-private.h>
#include <linux/delay.h>
#include <linux/hrtimer.h>
#include <linux/io.h>
#include <linux/kallsyms.h>
#include <linux/kernel.h>
#include <linux/kthread.h>
#include <linux/mutex.h>
#include <linux/proc_fs.h>
#include <linux/seq_file.h>
#include <linux/uaccess.h>

#define VA_DATA		0xffffffc001a36648UL	/* pointer to struct devfreq_data_mif */
#define VA_OPP		0xffffffc001543800UL	/* devfreq_mif_opp_list[] */
#define D_CUR_FREQ	0x120
#define D_SET_FREQ	0x148
#define CMU_TOPC	0x10570000
#define MAX_S		900

/* the switches of every block that can choose BUS1_PLL, from Samsung's clk-exynos7420.c. The crossbar itself comes first */
static const char * const name[] = {
	"mout_aclk_ccore_532",
	"mout_aclk_bus0_532", "mout_aclk_bus1_532", "mout_aclk_bus1_200", "mout_aclk_ccore_133", "mout_pclk_bus01_133", "mout_aclk_peris_66",
	"mout_aclk_imem_266", "mout_aclk_imem_200", "mout_aclk_imem_100", "mout_aclk_mfc_532", "mout_aclk_mscl_532",
	"mout_aclk_vpp0_400", "mout_aclk_vpp1_400", "mout_aclk_disp_400", "mout_sclk_decon_int_eclk", "mout_sclk_decon_ext_eclk", "mout_sclk_decon_vclk",
	"mout_aclk_peric0_66", "mout_aclk_peric1_66", "mout_aclk_fsys0_200", "mout_aclk_fsys1_200", "mout_sclk_ufsunipro20", "mout_sclk_mmc0", "mout_sclk_mmc2",
	"mout_aclk_isp0_isp0_590", "mout_aclk_isp0_tpu_590", "mout_aclk_isp0_trex_532", "mout_aclk_isp1_isp1_468", "mout_aclk_isp1_ahb_117",
	"mout_aclk_cam0_csis0_690", "mout_aclk_cam0_bnsa_690", "mout_aclk_cam0_bnsb_690", "mout_aclk_cam0_bnsd_690", "mout_aclk_cam0_3aa0_690",
	"mout_aclk_cam0_3aa1_468", "mout_aclk_cam0_trex_532", "mout_aclk_cam0_nocp_133", "mout_aclk_cam1_trex_532", "mout_aclk_cam1_nocp_133",
	"mout_aclk_cam1_bnscsis_133", "mout_aclk_cam1_busperi_334", "mout_aclk_cam1_arm_668", "mout_aclk_cam1_sclvra_491",
	"mout_sclk_isp_sensor0", "mout_sclk_isp_sensor1", "mout_sclk_isp_sensor2",
};
#define N ARRAY_SIZE(name)
#define SPEEDS 24

static struct clk *mux[N], *bus1;
static void __iomem *topc;
static char *data;
static struct task_struct *task;
static DEFINE_MUTEX(turn);

/* all counted in microseconds */
static struct {
	u64 all, top, wanted, wanted_top, longest, now, by[N], by_top[N];
	unsigned int looks, changes, changes_top, missed;
	struct { u32 khz; u64 us, top; } speed[SPEEDS];
} s;

static bool from_bus1(struct clk *c)
{
	int i;

	for (i = 0; c && i < 12; i++, c = c->parent)
		if (c == bus1)
			return true;
	return false;
}

static u32 crossbar_khz(void)
{
	static const u32 con[] = { 0x110, 0x120, 0x100, 0x130 };
	u32 sel = readl(topc + 0x208) & 15, mux0 = readl(topc + 0x200), v = readl(topc + con[sel & 3]), p = v >> 8 & 0x3f, khz;

	if (sel > 11 || !p)
		return 0;
	khz = (u32)((u64)24000 * (v >> 16 & 0x3ff) / p) >> (v & 7);
	if (!(mux0 >> (sel & 3) * 4 & 1))
		khz = 24000;
	if (!(sel & 3))
		khz >>= mux0 >> 16 & 3;
	return (khz >> (sel >> 2)) / ((readl(topc + 0x600) & 15) + 1);
}

static int look(void *unused)
{
	ktime_t t = ktime_get(), begin = t;
	bool before = false;

	while (!kthread_should_stop()) {
		ktime_t n;
		bool top, any = false;
		s64 us;
		u32 khz;
		int i;

		usleep_range(1900, 2100);
		n = ktime_get();
		us = ktime_us_delta(n, t);
		t = n;
		if (us > 50000)
			s.missed++;		/* counted all the same */
		top = *(unsigned long *)(data + D_CUR_FREQ) == ((u64 *)VA_OPP)[1];
		s.looks++;
		s.all += us;
		s.top += top ? us : 0;
		for (i = 0; i < N; i++) {
			if (!mux[i] || !mux[i]->enable_count || !from_bus1(mux[i]))
				continue;
			s.by[i] += us;
			s.by_top[i] += top ? us : 0;
			any |= i > 0;
		}
		if (any) {
			s.wanted += us;
			s.wanted_top += top ? us : 0;
			s.now += us;
			s.longest = max(s.longest, s.now);
		} else {
			s.now = 0;
		}
		if (any != before) {
			s.changes++;
			s.changes_top += top;
		}
		before = any;
		khz = crossbar_khz();
		for (i = 0; i < SPEEDS - 1 && s.speed[i].khz && s.speed[i].khz != khz; i++)
			;
		s.speed[i].khz = khz;
		s.speed[i].us += us;
		s.speed[i].top += top ? us : 0;
		if (ktime_us_delta(n, begin) > MAX_S * 1000000LL) {
			while (!kthread_should_stop())
				msleep_interruptible(500);
			break;
		}
	}
	return 0;
}

static void halt(void)
{
	if (task)
		kthread_stop(task);
	task = NULL;
}

static u32 per_mille(u64 part, u64 all)
{
	return all ? (u32)div64_u64(part * 1000, all) : 0;
}

#define PCT(a, b) per_mille(a, b) / 10, per_mille(a, b) % 10

static int show(struct seq_file *m, void *v)
{
	int i;

	mutex_lock(&turn);
	seq_printf(m, "%s, %llu s, %u looks, %u late\n", task ? "running" : "stopped", div_u64(s.all, 1000000), s.looks, s.missed);
	seq_printf(m, "RAM at %llu MHz: %u.%u %% of the time\n", ((u64 *)VA_OPP)[1] / 1000, PCT(s.top, s.all));
	seq_printf(m, "source wanted by others: %u.%u %% of the time\n", PCT(s.wanted, s.all));
	seq_printf(m, "the same with the RAM at the top: %u.%u %%\n", PCT(s.wanted_top, s.top));
	seq_printf(m, "came and went %u times (RAM at the top: %u)\n", s.changes, s.changes_top);
	seq_printf(m, "longest in one piece %llu ms\n", div_u64(s.longest, 1000));
	seq_puts(m, "crossbar MHz: % of all, % with the RAM at the top\n");
	for (i = 0; i < SPEEDS && s.speed[i].us; i++)
		seq_printf(m, " %u: %u.%u, %u.%u\n", s.speed[i].khz / 1000, PCT(s.speed[i].us, s.all), PCT(s.speed[i].top, s.top));
	seq_puts(m, "who used the source: % of all, % with the RAM at the top\n");
	for (i = 0; i < N; i++)
		if (s.by[i])
			seq_printf(m, " %s: %u.%u, %u.%u\n", name[i] + 5, PCT(s.by[i], s.all), PCT(s.by_top[i], s.top));
	mutex_unlock(&turn);
	return 0;
}

static ssize_t store(struct file *f, const char __user *from, size_t n, loff_t *pos)
{
	ssize_t ret = n;
	char b[8];

	if (!n || n >= sizeof(b) || copy_from_user(b, from, n) || (b[0] != '0' && b[0] != '1'))
		return -EINVAL;
	mutex_lock(&turn);
	halt();
	if (b[0] == '1') {
		memset(&s, 0, sizeof(s));
		task = kthread_run(look, NULL, "crosswatch");
		if (IS_ERR(task)) {
			ret = PTR_ERR(task);
			task = NULL;
		}
	}
	mutex_unlock(&turn);
	return ret;
}

static int open(struct inode *i, struct file *f)
{
	return single_open(f, show, NULL);
}

static const struct file_operations ops = {
	.owner = THIS_MODULE, .open = open, .read = seq_read, .write = store, .llseek = seq_lseek, .release = single_release,
};

static int __init start(void)
{
	struct clk *(*lookup)(const char *) = (void *)kallsyms_lookup_name("__clk_lookup");
	int i, missing = 0;

	data = *(char **)VA_DATA;
	if (!lookup || !data || *(unsigned long *)(data + D_SET_FREQ) != kallsyms_lookup_name("exynos7_devfreq_mif_set_freq"))
		return -ENODEV;
	bus1 = lookup("bus1_pll");
	/* the same structure as in this kernel? The PLL's parent is the crystal, and the crossbar's switch knows the PLL */
	if (!bus1 || strcmp(bus1->name, "bus1_pll") || !bus1->parent || strcmp(bus1->parent->name, "fin_pll"))
		return -ENODEV;
	for (i = 0; i < N; i++) {
		mux[i] = lookup(name[i]);
		if (!mux[i])
			missing++;
	}
	if (!mux[0] || mux[0]->num_parents != 12 || strcmp(mux[0]->parent_names[1], "bus1_pll"))
		return -ENODEV;
	if (missing)
		pr_info("crosswatch: %d names are not in this kernel\n", missing);
	topc = ioremap(CMU_TOPC, 0x1000);
	if (!topc)
		return -ENOMEM;
	if (!proc_create("crosswatch", 0600, NULL, &ops)) {
		iounmap(topc);
		return -ENOMEM;
	}
	return 0;
}

static void __exit stop(void)
{
	remove_proc_entry("crosswatch", NULL);
	halt();
	iounmap(topc);
}

module_init(start);
module_exit(stop);
MODULE_LICENSE("GPL");
MODULE_DESCRIPTION("Exynos 7420: who shares the crossbar's clock source");
