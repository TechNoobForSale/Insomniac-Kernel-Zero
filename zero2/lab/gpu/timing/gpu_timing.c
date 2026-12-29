// SPDX-License-Identifier: GPL-2.0
/*
 * gpu_timing - the timing of the GPU's own memories on the Exynos 7420 (GPU772 and Insomniac Kernel Zero 2)
 *
 * With every speed change the GPU driver writes this timing into SYSREG + 0x1224, bits 5:4. The value comes from the
 * chip's fuses, which the kernel keeps in gasv_table_info, one for each voltage range. This module changes that copy.
 * The driver then uses the new value from the next speed change on, always before a higher speed and after a lower one.
 * The fuses themselves can't be changed. rmmod or a restart brings the old values back.
 *
 *   cat /proc/gpu_timing                 the fused values, the present ones and the register. Changes nothing
 *   echo 2 > /proc/gpu_timing            2 for all speeds with 900 mV or more (872, 904 and 940 MHz)
 *   echo 2 800 > /proc/gpu_timing        the same from 800 mV up, so also 852, 772 and mostly 700 MHz
 *   echo 0 > /proc/gpu_timing            back to the fuses
 */
#include <linux/module.h>
#include <linux/kernel.h>
#include <linux/kallsyms.h>
#include <linux/io.h>
#include <linux/proc_fs.h>
#include <linux/seq_file.h>
#include <linux/uaccess.h>

#define SYSREG_G3D_EMA	0x10051224
#define FUSES		0xf54			/* gasv_table_info + 0x14, offset in its page */
#define F09		21			/* 900 mV and more */
#define F08		23			/* 800 to 900 mV */
#define F07		25
#define F059		27

static u32 *word, fused;
static void __iomem *reg;

static u32 used(u32 w, int bit)			/* a fuse of 0 means: Samsung's default */
{
	u32 v = w >> bit & 3;

	return v ? v : bit == F059 ? 3 : 1;
}

static int show(struct seq_file *m, void *v)
{
	u32 w = ACCESS_ONCE(*word), r = readl(reg);

	seq_printf(m, "from    fused  now\n");
	seq_printf(m, "900 mV    %u     %u\n", used(fused, F09), used(w, F09));
	seq_printf(m, "800 mV    %u     %u\n", used(fused, F08), used(w, F08));
	seq_printf(m, "700 mV    %u     %u\n", used(fused, F07), used(w, F07));
	seq_printf(m, "lower     %u     %u\n", used(fused, F059), used(w, F059));
	seq_printf(m, "in the GPU at its present speed: %u (register %08x)\n", r >> 4 & 3, r);
	return 0;
}

static ssize_t store(struct file *f, const char __user *from, size_t n, loff_t *pos)
{
	unsigned int value, mv = 900;
	u32 w = fused;
	char b[16];

	if (n >= sizeof(b) || copy_from_user(b, from, n))
		return -EINVAL;
	b[n] = 0;
	if (sscanf(b, "%u %u", &value, &mv) < 1 || value > 3 || (mv != 900 && mv != 800))
		return -EINVAL;
	if (value) {
		w = (w & ~(3 << F09)) | value << F09;
		if (mv == 800)
			w = (w & ~(3 << F08)) | value << F08;
	}
	ACCESS_ONCE(*word) = w;			/* one word, so the driver sees the old or the new one */
	return n;
}

static int open(struct inode *i, struct file *f)
{
	return single_open(f, show, NULL);
}

static const struct file_operations ops = {
	.owner = THIS_MODULE, .open = open, .read = seq_read, .write = store, .llseek = seq_lseek, .release = single_release,
};

/* the part of cal_set_ema() that reads the four fuses for the GPU, from offset 0x208 on. The page is left out */
static const u32 code[] = {
	0x529773e0, 0x72a001a0, 0x6b00003f, 0x90000000, 0x54000109, 0x913d0000, 0x39405801, 0x52800020, 0x721b043f,
};

static int __init start(void)
{
	u32 *p = (u32 *)kallsyms_lookup_name("cal_set_ema"), adrp;
	unsigned long page;
	int i;

	if (!p)
		return -ENOENT;
	p += 0x208 / 4;
	for (i = 0; i < ARRAY_SIZE(code); i++)
		if ((i == 3 ? p[i] & 0x9f00001f : p[i]) != code[i]) {
			pr_err("gpu_timing: another kernel, nothing changed\n");
			return -ENODEV;
		}
	adrp = p[3];
	page = ((unsigned long)&p[3] & ~0xfffUL) + ((s64)((u64)(adrp >> 5 & 0x7ffff) << 45) >> 31) + ((adrp >> 29 & 3) << 12);
	word = (u32 *)(page + FUSES);
	fused = *word;
	reg = ioremap(SYSREG_G3D_EMA, 4);
	if (!reg)
		return -ENOMEM;
	if (!proc_create("gpu_timing", 0600, NULL, &ops)) {
		iounmap(reg);
		return -ENOMEM;
	}
	return 0;
}

static void __exit stop(void)
{
	remove_proc_entry("gpu_timing", NULL);
	*word = fused;
	iounmap(reg);
}

module_init(start);
module_exit(stop);
MODULE_LICENSE("GPL");
MODULE_DESCRIPTION("Timing of the GPU's own memories, Exynos 7420");
