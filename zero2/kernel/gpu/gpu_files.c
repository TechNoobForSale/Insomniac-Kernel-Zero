/* SPDX-License-Identifier: GPL-2.0
 *
 * /sys/kernel/gpu/gpu_busy and gpu_clock, in the format of Samsung's kernels for later
 * phones. Scene and other monitoring apps only look there; the S6's driver has these
 * numbers under /sys/devices/14ac0000.mali. Later kernels have limits and more in this
 * folder. They are left out here, or apps that change speeds could pick the wrong files.
 */
#define AT(type, p, offset)	(*(type *)((char *)(p) + (offset)))
#define KB_PLATFORM		0x1d50	/* struct kbase_device */
#define PF_BUSY			0x70	/* struct exynos_context */

struct attribute { const char *name; unsigned short mode; };
struct kobj_attribute {
	struct attribute attr;
	long (*show)(void *kobj, struct kobj_attribute *attr, char *buf);
	long (*store)(void *kobj, struct kobj_attribute *attr, const char *buf, unsigned long n);
};
extern char *pkbdev;
extern void *kernel_kobj;
int gpu_control_is_power_on(void *kbdev);
int snprintf(char *buf, unsigned long size, const char *format, ...);
long show_clock(void *dev, struct kobj_attribute *attr, char *buf);	/* the driver's own, uses only buf */
int gpu_create_sysfs_file(void *dev);
void *kobject_create_and_add(const char *name, void *parent);
int sysfs_create_files(void *kobj, const struct attribute *const *attrs);

static long show_busy(void *kobj, struct kobj_attribute *attr, char *buf)
{
	char *platform = AT(char *, pkbdev, KB_PLATFORM);

	(void)kobj, (void)attr;
	return snprintf(buf, 4096, "%3d%%\n", gpu_control_is_power_on(pkbdev) * AT(int, platform, PF_BUSY));
}

static const struct kobj_attribute busy = { { "gpu_busy", 0444 }, show_busy, 0 }, clock = { { "gpu_clock", 0444 }, show_clock, 0 };
static const struct attribute *const files[] = { &busy.attr, &clock.attr, 0 };

/* in the place of the call of gpu_create_sysfs_file() when the driver starts */
int new_gpu_files(void *dev)
{
	int ret = gpu_create_sysfs_file(dev);
	void *folder = kobject_create_and_add("gpu", kernel_kobj);

	if (folder)
		(void)!sysfs_create_files(folder, files);
	return ret;
}
