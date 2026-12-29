// SPDX-License-Identifier: GPL-2.0
/*
 * crossbar - 600 instead of 532 MHz for the junction between CPU, GPU and RAM of the Exynos 7420 (Insomniac Kernel Zero 2)
 *
 * All traffic to the RAM goes through the block CCORE. Samsung's RAM driver gives it 532 MHz (CCI_PLL) at the two highest RAM
 * levels. It can also run from MFC_PLL, the clock source of the video decoder (468 MHz), which is switched off most of the time.
 * This module runs MFC_PLL at 600 MHz for the crossbar, only while the RAM is at its highest level and nobody else uses that PLL.
 *
 * Nobody else ever gets 600 MHz: the kernel has to switch the PLL on for its first user (clk_enable), and there the crossbar goes back
 * to 532 and the PLL to 468 MHz before that user has it. When the last user leaves (clk_disable), the crossbar takes the PLL again.
 * The storage does that a few times per second, its 26 MHz clock is made from this PLL (468 / 18). In the kernel's own books the
 * crossbar stays at 532 MHz and the PLL is off.
 *
 * The display's scalers (VPP) use MFC_PLL too, while INT is at 266, 200 or 100 MHz. At these levels they get CCI_PLL with the same
 * divider instead: 266, 177 and 133 MHz, never less than Samsung's 234, 156 and 117. Samsung allows 266 MHz with the voltage of INT 334, so
 * INT 266, 200 and 100 get the voltage of the next higher level. BUS1_PLL, which display and storage use, isn't touched.
 *
 *   echo 600 > /proc/crossbar   600 MHz from now on, whenever the RAM is at its highest speed. Starts the measurement at zero.
 *                               For tests also 608 to 656, 8 MHz apart. 668 MHz froze in 3DMark
 *   cat /proc/crossbar          what runs now, how long the crossbar really had its new speed, and who else used the PLL
 *   echo 532 > /proc/crossbar   everything as Samsung made it. So does rmmod or a restart
 *
 * On a kernel that does all of this by itself (kernel/mif/bake_crossbar.py) the module changes nothing, "echo 600" only starts the measurement.
 */
#include <linux/module.h>
#include <linux/clk-private.h>
#include <linux/clk-provider.h>
#include <linux/delay.h>
#include <linux/hrtimer.h>
#include <linux/io.h>
#include <linux/kallsyms.h>
#include <linux/kernel.h>
#include <linux/kthread.h>
#include <linux/mutex.h>
#include <linux/opp.h>
#include <linux/pm_qos.h>
#include <linux/proc_fs.h>
#include <linux/regulator/consumer.h>
#include <linux/seq_file.h>
#include <linux/slab.h>
#include <linux/suspend.h>
#include <linux/uaccess.h>

/* addresses in GPU772 and the kernels made from it, checked at load */
#define VA_RAM		0xffffffc001a36648UL	/* pointer to struct devfreq_data_mif */
#define R_VDD		0x10
#define R_LOCK		0x28
#define R_CUR		0x120
#define R_SET		0x148			/* mif_set_freq(data, new level, old level) */
#define VA_RAM_OPP	0xffffffc001543800UL	/* devfreq_mif_opp_list[] */
#define VA_CCORE_ROW	0xffffffc001543c38UL	/* aclk_ccore_532[0] */
#define VA_CCORE_FROM	0xffffffc001543f10UL	/* its source, CCI_PLL */
#define VA_INT		0xffffffc001a36660UL	/* pointer to struct devfreq_data_int */
#define I_DEV		0
#define I_VDD		0x10
#define I_LOCK		0x28
#define I_CUR		0x68
#define VA_INT_LIST	0xffffffc0015428c8UL	/* devfreq_clk_int_info_list[], one table per clock */
#define VA_MUX_LOCK	0xffffffc001a36030UL	/* samsung_composite_mux_set_parent() */
#define VA_SAME_LEVEL	0xffffffc00084472cUL	/* kernel/mif/bake_crossbar.py changes this instruction, */
#define VA_NEW_CODE	0xffffffc00020f740UL	/* and lets it jump here */

#define CMU_TOPC	0x10570000
#define CON_CCI		0x100
#define CON_BUS1	0x120
#define CON_MFC		0x130
#define SEL		0x208			/* bits 0-3: the crossbar's source */
#define FROM_CCI	2
#define FROM_MFC	3
#define LOCK_MFC	0x00c			/* how long the PLL waits until it calls itself steady, depends on p */
#define LOCKED		BIT(29)
#define PLL(m, p, s)	((m) << 16 | (p) << 8 | (s))	/* 24 MHz * m / p / 2^s */
#define PLL_MASK	PLL(0x3ff, 0x3f, 7)

#define INT_HOLD	400000			/* from here on up the scalers don't use MFC_PLL */
#define INT_LEVELS	12
#define VPP_FIRST	9			/* INT 266, then 200 and 100 */

struct table { u64 level, hz, pll, from; };	/* struct devfreq_clk_info */
struct opp_row { u64 level, khz, uv; };		/* struct devfreq_opp_table */

static const u32 int_khz[INT_LEVELS] = { 560000, 550000, 540000, 530000, 520000, 510000, 500000, 400000, 334000, 266000, 200000, 100000 };
static const struct { unsigned long at; int place; } vpp[] = { { 0xffffffc001545ca8UL, 8 }, { 0xffffffc0015434e8UL, 9 } };
static const u64 stock_hz[] = { 234000000, 156000000, 117000000 }, new_hz[] = { 266000000, 178000000, 133000000 };

static const struct opp_row *ram_opp = (void *)VA_RAM_OPP;
static struct table **int_list = (void *)VA_INT_LIST;
static spinlock_t *mux_lock = (void *)VA_MUX_LOCK;
static char *ram, *ints;
static void __iomem *topc;
static struct clk *mfc;
static const struct clk_ops *samsung;		/* the PLL's own functions */
static struct clk_ops *mine;			/* a copy with pll_enable() and pll_disable() in it */
static int (*samsung_set)(char *data, int level, int old);
static unsigned long (*enable_lock)(void);	/* the lock of clk_enable() and clk_disable() */
static void (*enable_unlock)(unsigned long flags);
static void (*prepare_lock)(void);		/* the lock of clk_set_parent() */
static void (*prepare_unlock)(void);
static struct table *copy[2];
static unsigned long *uv[4], stock_uv[4];	/* INT 334, 266, 200 and 100 */
static struct pm_qos_request hold;
static struct task_struct *task;
static bool on, moved, asleep;
static bool wanted;				/* the RAM is at its highest level. Under the lock of clk_enable() */
static u32 slow, fast;				/* m, p and s of MFC_PLL for 468 MHz, as the bootloader left them, and for the new speed */
static unsigned int fast_mhz = 600;
static bool builtin;				/* the kernel does it by itself, so only measure */
static DEFINE_MUTEX(turn);

#define MAX_NAMES 24
static struct {
	u64 all, top, fast, by_int[INT_LEVELS + 1], used;	/* microseconds */
	unsigned int visits, returned, unsteady;
	struct { const char *name; u64 us; } user[MAX_NAMES];
} s;

/* ---- the clock ------------------------------------------------------------------------------------------------------- */

static u32 pll_khz(u32 con)
{
	u32 v = readl(topc + con), p = v >> 8 & 0x3f;

	return p ? (u32)((u64)24000 * (v >> 16 & 0x3ff) / p) >> (v & 7) : 0;
}

/* m, p and s come from the bootloader, so only the speeds have to be right. p stays as it is because of LOCK_MFC */
static bool ready(unsigned int mhz)
{
	u32 v = readl(topc + CON_MFC) & PLL_MASK, p = v >> 8 & 0x3f;

	if (pll_khz(CON_MFC) != 468000 || pll_khz(CON_BUS1) != 668000 || pll_khz(CON_CCI) != 532000 || (p != 3 && p != 6))
		return false;
	slow = v;
	fast = PLL(mhz * p / 24, p, 0);
	fast_mhz = mhz;
	return true;
}

static bool is_fast(void)
{
	return (readl(topc + CON_MFC) & PLL_MASK) == fast;
}

static bool has_fast(void)
{
	return (readl(topc + SEL) & 15) == FROM_MFC && pll_khz(CON_MFC) > 468000;
}

/* the switch in front of the crossbar. Other switches are in the same register, so with the lock of Samsung's driver */
static void select(u32 source)
{
	unsigned long flags;

	spin_lock_irqsave(mux_lock, flags);
	writel((readl(topc + SEL) & ~15) | source, topc + SEL);
	spin_unlock_irqrestore(mux_lock, flags);
	udelay(2);
}

/* PLL off, and another speed. With the lock of clk_enable(). Nobody uses the PLL */
static void tune(u32 to)
{
	samsung->disable(mfc->hw);
	udelay(2);
	writel((readl(topc + CON_MFC) & ~PLL_MASK) | to, topc + CON_MFC);
}

/* The crossbar back to 532 MHz, the PLL off and back to 468. Nothing to do if it isn't at 600. With the lock of clk_enable() */
static void give_back(void)
{
	if (is_fast()) {
		select(FROM_CCI);
		tune(slow);
	}
}

/* 600 MHz, if the RAM is fast and nobody uses the PLL. With the lock of clk_enable(). The PLL needs about 20 us */
static void take(void)
{
	int t;

	if (!wanted || mfc->enable_count || (readl(topc + SEL) & 15) != FROM_CCI || (readl(topc + CON_MFC) & PLL_MASK) != slow)
		return;
	tune(fast);
	samsung->enable(mfc->hw);
	for (t = 0; t < 40 && !(readl(topc + CON_MFC) & LOCKED); t++)
		udelay(5);
	if (readl(topc + CON_MFC) & LOCKED) {
		select(FROM_MFC);
	} else {
		give_back();
		s.unsteady++;
	}
}

/* clk_enable() switches the PLL on for its first user, and holds its lock */
static int pll_enable(struct clk_hw *hw)
{
	s.visits++;
	if (is_fast())
		s.returned++;
	give_back();
	return samsung->enable(hw);
}

/* clk_disable(), the last user has left */
static void pll_disable(struct clk_hw *hw)
{
	samsung->disable(hw);
	take();
}

/* the RAM is fast now, or not any more. Its driver's lock is held */
static void want(bool yes)
{
	unsigned long flags = enable_lock();

	wanted = yes;
	if (yes)
		take();
	else
		give_back();
	enable_unlock(flags);
}

/* the RAM driver changes the level, and holds its lock */
static int ram_set(char *data, int level, int old)
{
	int ret;

	if (level)
		want(false);
	ret = samsung_set(data, level, old);
	if (!level && on && !asleep)
		want(true);
	return ret;
}

static bool at_top(void)
{
	return *(unsigned long *)(ram + R_CUR) == ram_opp[0].khz;
}

/* ---- the display's scalers --------------------------------------------------------------------------------------------- */

/* INT stays at 400 MHz or more meanwhile, there the scalers use other sources. Samsung's driver does the next change itself */
static int move_scalers(bool away)
{
	struct mutex *lock = (struct mutex *)(ints + I_LOCK);
	int i, t, ret = -EBUSY;

	if (moved == away)
		return 0;
	pm_qos_update_request(&hold, INT_HOLD);
	for (t = 0; t < 200 && ret; t++) {
		mutex_lock(lock);
		if (*(unsigned long *)(ints + I_CUR) >= INT_HOLD) {
			for (i = 0; i < 2; i++)
				int_list[vpp[i].place] = away ? copy[i] : (struct table *)vpp[i].at;
			for (i = 1; i < 4; i++)
				*uv[i] = away ? stock_uv[i - 1] : stock_uv[i];
			moved = away;
			ret = 0;
		}
		mutex_unlock(lock);
		if (ret)
			msleep(10);
	}
	pm_qos_update_request(&hold, 0);
	return ret;
}

/* ---- the measurement ---------------------------------------------------------------------------------------------------- */

static void count(const char *name, u64 us)
{
	int i;

	for (i = 0; i < MAX_NAMES - 1 && s.user[i].name && s.user[i].name != name; i++)
		;
	s.user[i].name = i < MAX_NAMES - 1 ? name : "others";
	s.user[i].us += us;
}

/* everybody who runs from the PLL now: the first block switch below it, or the last clock if there is none */
static void who(struct clk *c, u64 us, int depth)
{
	struct clk *child;
	bool last = true;

	hlist_for_each_entry(child, &c->children, child_node) {
		if (!child->enable_count)
			continue;
		last = false;
		if (!strncmp(child->name, "mout_aclk", 9) || !strncmp(child->name, "mout_sclk", 9) || !strncmp(child->name, "mout_pclk", 9))
			count(child->name + 5, us);
		else if (depth < 12)
			who(child, us, depth + 1);
	}
	if (last && c != mfc)
		count(c->name, us);
}

static int work(void *unused)
{
	struct mutex *lock = (struct mutex *)(ram + R_LOCK);
	ktime_t t = ktime_get(), n;
	unsigned int looks = 0;
	unsigned long khz;
	bool top;
	s64 us;
	int i;

	while (!kthread_should_stop()) {
		usleep_range(1900, 2100);
		n = ktime_get();
		us = ktime_us_delta(n, t);
		t = n;
		top = at_top();
		khz = *(unsigned long *)(ints + I_CUR);
		for (i = 0; i < INT_LEVELS && int_khz[i] != khz; i++)
			;
		s.all += us;
		s.by_int[i] += us;
		if (top) {
			s.top += us;
			if (has_fast()) {
				s.fast += us;
				fast_mhz = pll_khz(CON_MFC) / 1000;
			}
		}
		if (mfc->enable_count) {
			s.used += us;
			prepare_lock();
			who(mfc, us, 0);
			prepare_unlock();
		}
		if (on && ++looks % 25 == 0 && top && !has_fast() && !mfc->enable_count) {	/* every 50 ms, in case the PLL wasn't steady */
			mutex_lock(lock);
			if (on && !asleep && at_top())
				want(true);
			mutex_unlock(lock);
		}
	}
	return 0;
}

/* ---- on and off --------------------------------------------------------------------------------------------------------- */

static void hook(bool in)
{
	struct mutex *lock = (struct mutex *)(ram + R_LOCK);
	unsigned long flags;

	if (in) {
		prepare_lock();
		flags = enable_lock();
		mfc->ops = mine;
		enable_unlock(flags);
		prepare_unlock();
	}
	mutex_lock(lock);
	on = in;
	*(void **)(ram + R_SET) = in ? (void *)ram_set : (void *)samsung_set;
	want(in && !asleep && at_top());
	mutex_unlock(lock);
	if (!in) {
		prepare_lock();
		flags = enable_lock();
		mfc->ops = samsung;
		enable_unlock(flags);
		prepare_unlock();
		synchronize_sched();
	}
}

static int choose(unsigned int mhz)
{
	int ret;

	if (task)
		kthread_stop(task);
	task = NULL;
	if (mhz == 532) {
		if (on)
			hook(false);
		return move_scalers(false);
	}
	if (!builtin) {
		if (on && mhz != fast_mhz)
			hook(false);
		if (!on && !ready(mhz))
			return -EBUSY;
		ret = move_scalers(true);
		if (ret)
			return ret;
	}
	memset(&s, 0, sizeof(s));
	if (!on && !builtin)
		hook(true);
	task = kthread_run(work, NULL, "crossbar");
	if (IS_ERR(task)) {
		ret = PTR_ERR(task);
		task = NULL;
		if (!builtin) {
			hook(false);
			move_scalers(false);
		}
	}
	return ret;
}

/* sleep always starts from Samsung's clocks */
static int sleep_event(struct notifier_block *nb, unsigned long event, void *v)
{
	struct mutex *lock = (struct mutex *)(ram + R_LOCK);

	if (builtin || (event != PM_SUSPEND_PREPARE && event != PM_POST_SUSPEND))
		return NOTIFY_OK;
	mutex_lock(lock);
	asleep = event == PM_SUSPEND_PREPARE;
	want(!asleep && on && at_top());
	mutex_unlock(lock);
	return NOTIFY_OK;
}

static struct notifier_block sleeper = { .notifier_call = sleep_event };

/* ---- /proc/crossbar ----------------------------------------------------------------------------------------------------- */

static u32 crossbar_khz(void)
{
	static const u32 con[] = { 0x110, 0x120, 0x100, 0x130 };
	u32 sel = readl(topc + SEL) & 15, mux = readl(topc + 0x200), khz;

	if (sel > 11)
		return 0;
	khz = mux >> (sel & 3) * 4 & 1 ? pll_khz(con[sel & 3]) : 24000;
	if (!(sel & 3))
		khz >>= mux >> 16 & 3;
	return (khz >> (sel >> 2)) / ((readl(topc + 0x600) & 15) + 1);
}

static u32 per_mille(u64 part, u64 all)
{
	return all ? (u32)div64_u64(part * 1000, all) : 0;
}

#define PCT(a, b) per_mille(a, b) / 10, per_mille(a, b) % 10

static int show(struct seq_file *m, void *v)
{
	struct mutex *lock = (struct mutex *)(ram + R_LOCK);
	u32 share;
	int i;

	mutex_lock(&turn);
	mutex_lock(lock);
	seq_printf(m, "now: crossbar %u MHz, RAM %lu MHz at %d uV, INT %lu MHz at %d uV\n", crossbar_khz() / 1000, *(unsigned long *)(ram + R_CUR) / 1000,
		   regulator_get_voltage(*(struct regulator **)(ram + R_VDD)), *(unsigned long *)(ints + I_CUR) / 1000,
		   regulator_get_voltage(*(struct regulator **)(ints + I_VDD)));
	seq_printf(m, "video source: %u MHz, %s, used by others: %s. Scalers: %s\n", pll_khz(CON_MFC) / 1000,
		   readl(topc + CON_MFC) & BIT(31) ? "on" : "off", mfc->enable_count ? "yes" : "no", builtin ? "moved away by the kernel" : moved ? "moved away" : "as Samsung made them");
	mutex_unlock(lock);
	if (builtin && !task) {
		seq_puts(m, "not measuring\n");
	} else if (!on && !builtin) {
		seq_printf(m, "not switched on. Sources: %u, %u and %u kHz%s\n", pll_khz(CON_BUS1), pll_khz(CON_CCI), pll_khz(CON_MFC),
			   ready(fast_mhz) ? "" : ", NOT AS EXPECTED, 600 is refused");
	} else {
		share = per_mille(s.fast, s.top);
		seq_printf(m, "%s: %u MHz for %u.%u %% of the time with the RAM at %llu MHz\n",
			   !s.top ? "NOTHING MEASURED" : share >= 950 ? "GOOD" : share >= 900 ? "FAIR" : "BAD", fast_mhz, share / 10, share % 10, ram_opp[0].khz / 1000);
		seq_printf(m, "measured %llu s, RAM at %llu MHz for %u.%u %% of it\n", div_u64(s.all, 1000000), ram_opp[0].khz / 1000, PCT(s.top, s.all));
		seq_puts(m, "INT MHz:");
		for (i = 0; i <= INT_LEVELS; i++)
			if (s.by_int[i])
				seq_printf(m, " %u: %u.%u %%", i < INT_LEVELS ? int_khz[i] / 1000 : 0, PCT(s.by_int[i], s.all));
		seq_printf(m, "\nthe video source was used by others for %u.%u %% of the time", PCT(s.used, s.all));
		if (on)
			seq_printf(m, ", wanted %u times, crossbar stepped back %u times, not steady %u times", s.visits, s.returned, s.unsteady);
		seq_puts(m, "\n");
		for (i = 0; i < MAX_NAMES && s.user[i].name; i++)
			seq_printf(m, " by %s%s: %u.%u %%\n", !strcmp(s.user[i].name, "aclk_ccore_532") ? "the crossbar itself, RAM at 1264, " :
				   strcmp(s.user[i].name, "sclk_phy_fsys1_26m") ? "" : "the storage, ", s.user[i].name, PCT(s.user[i].us, s.all));
	}
	seq_printf(m, "raw %08x %08x %08x %08x %08x %08x %08x\n", readl(topc + 0x200), readl(topc + SEL), readl(topc + 0x600), readl(topc + CON_CCI),
		   readl(topc + CON_BUS1), readl(topc + CON_MFC), readl(topc + LOCK_MFC));
	mutex_unlock(&turn);
	return 0;
}

static ssize_t store(struct file *f, const char __user *from, size_t n, loff_t *pos)
{
	unsigned int mhz;
	char b[8];
	int ret;

	if (!n || n >= sizeof(b) || copy_from_user(b, from, n))
		return -EINVAL;
	b[n] = 0;
	if (kstrtouint(b, 10, &mhz) || (mhz != 532 && (mhz < 600 || mhz > 656 || mhz % 8)))
		return -EINVAL;
	mutex_lock(&turn);
	ret = choose(mhz);
	mutex_unlock(&turn);
	return ret ? ret : n;
}

static int open(struct inode *i, struct file *f)
{
	return single_open(f, show, NULL);
}

static const struct file_operations ops = {
	.owner = THIS_MODULE, .open = open, .read = seq_read, .write = store, .llseek = seq_lseek, .release = single_release,
};

/* ---- is it the kernel this was made for? Returns the number of the check that failed --------------------------------------- */

static int check(void)
{
	struct clk *(*lookup)(const char *) = (void *)kallsyms_lookup_name("__clk_lookup");
	const u64 *row = (const u64 *)VA_CCORE_ROW;
	const struct clk_composite *both;
	u32 word = *(u32 *)VA_SAME_LEVEL;
	unsigned long to;
	int i, k;

	enable_lock = (void *)kallsyms_lookup_name("clk_enable_lock");
	enable_unlock = (void *)kallsyms_lookup_name("clk_enable_unlock");
	prepare_lock = (void *)kallsyms_lookup_name("clk_prepare_lock");
	prepare_unlock = (void *)kallsyms_lookup_name("clk_prepare_unlock");
	if (!lookup || !enable_lock || !enable_unlock || !prepare_lock || !prepare_unlock)
		return 1;
	ram = *(char **)VA_RAM;
	ints = *(char **)VA_INT;
	if (!ram || !ints)
		return 2;
	samsung_set = *(void **)(ram + R_SET);
	if ((unsigned long)samsung_set != kallsyms_lookup_name("exynos7_devfreq_mif_set_freq") || !samsung_set)
		return 3;
	if (word != 0xeb0002ff) {
		to = VA_SAME_LEVEL + ((long)((u64)word << 38) >> 36);
		if (word >> 26 != 5 || to < VA_NEW_CODE || to >= VA_NEW_CODE + 0xc0)
			return 4;
		builtin = true;
	}
	if (ram_opp[0].khz < 1744000 || ram_opp[0].khz > 1904000 || ram_opp[1].khz != 1552000 || row[0] || row[1] != 532000000 || row[3] != VA_CCORE_FROM)
		return 5;
	mfc = lookup("mfc_pll");
	if (!mfc || strcmp(mfc->name, "mfc_pll") || !mfc->parent || strcmp(mfc->parent->name, "fin_pll") || mfc->rate != 468000000)
		return 6;
	samsung = mfc->ops;
	both = container_of(mfc->hw, struct clk_composite, hw);	/* the driver wraps its PLLs like this */
	if ((unsigned long)samsung->enable != kallsyms_lookup_name("clk_composite_enable") || samsung != &both->ops ||
	    (unsigned long)both->gate_ops->enable != kallsyms_lookup_name("samsung_composite_pll_enable") ||
	    (unsigned long)both->gate_ops->disable != kallsyms_lookup_name("samsung_composite_pll_disable"))
		return 7;
	if (builtin)
		return 0;
	for (i = 0; i < 2; i++) {
		const struct table *t = (const struct table *)vpp[i].at;

		if (int_list[vpp[i].place] != t || t[8].hz != 266000000)
			return 8;
		for (k = 0; k < 3; k++)
			if ((u32)t[VPP_FIRST + k].level != VPP_FIRST + k || t[VPP_FIRST + k].hz != stock_hz[k] || t[VPP_FIRST + k].from != t[VPP_FIRST].from)
				return 9;
	}
	rcu_read_lock();
	for (i = 0; i < 4; i++) {
		struct opp *o = opp_find_freq_exact(*(struct device **)(ints + I_DEV), int_khz[8 + i], true);

		if (IS_ERR_OR_NULL(o))
			break;
		uv[i] = (unsigned long *)((char *)o + 32);	/* struct opp: rate, u_volt */
		stock_uv[i] = opp_get_voltage(o);
		if (uv[i][-1] != int_khz[8 + i] || *uv[i] != stock_uv[i] || stock_uv[i] < 500000 || stock_uv[i] > 900000 || (i && stock_uv[i] > stock_uv[i - 1]))
			break;
	}
	rcu_read_unlock();
	return i < 4 ? 10 : 0;
}

static void forget(void)
{
	if (topc)
		iounmap(topc);
	if (!moved) {
		kfree(copy[0]);
		kfree(copy[1]);
	}
	kfree(mine);
}

static int __init start(void)
{
	int i, k, bad = check();

	if (bad) {
		pr_err("crossbar: another kernel (%d), nothing changed\n", bad);
		return -ENODEV;
	}
	topc = ioremap(CMU_TOPC, 0x1000);
	mine = kmemdup(samsung, sizeof(*samsung), GFP_KERNEL);
	for (i = 0; i < 2 && !builtin; i++) {
		copy[i] = kmemdup((void *)vpp[i].at, INT_LEVELS * sizeof(struct table), GFP_KERNEL);
		for (k = 0; copy[i] && k < 3; k++) {
			copy[i][VPP_FIRST + k].hz = new_hz[k];
			copy[i][VPP_FIRST + k].from = copy[i][8].from;
		}
	}
	if (!topc || !mine || (!builtin && (!copy[0] || !copy[1]))) {
		forget();
		return -ENOMEM;
	}
	mine->enable = pll_enable;
	mine->disable = pll_disable;
	pm_qos_add_request(&hold, PM_QOS_DEVICE_THROUGHPUT, 0);
	if (!register_pm_notifier(&sleeper)) {
		if (proc_create("crossbar", 0600, NULL, &ops))
			return 0;
		unregister_pm_notifier(&sleeper);
	}
	pm_qos_remove_request(&hold);
	forget();
	return -ENOMEM;
}

static void __exit stop(void)
{
	remove_proc_entry("crossbar", NULL);
	if (choose(532))
		pr_err("crossbar: INT didn't go up to 400 MHz, the scalers stay on the other source until a restart\n");
	unregister_pm_notifier(&sleeper);
	pm_qos_remove_request(&hold);
	forget();
}

module_init(start);
module_exit(stop);
MODULE_LICENSE("GPL");
MODULE_DESCRIPTION("Exynos 7420: crossbar at 600 MHz from a clock source that is free");
