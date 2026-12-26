/* SPDX-License-Identifier: GPL-2.0
 *
 * Code added to the GPU772 kernel for the new RAM step. It sits in the
 * kernel's unused padding at 0xffffffc00020f340. bake.py links it there, defines
 * the symbols of Samsung's functions and points the calls listed there to it.
 *
 * Level 0 is the new step, level 1 is what Samsung's level 0 was (1552 MHz).
 */
#define DATA_DEVFREQ	0x08	/* struct devfreq_data_mif */
#define DATA_PHY	0xc0
#define DATA_MAKER	0x108	/* 1 = Samsung */
#define DATA_DENSITY	0x12c	/* 3 = 12 Gb dies */
#define DEVFREQ_LOCK	0x10	/* struct devfreq */
#define DEVFREQ_MAX	0x368
#define PHY_OFFSETR	0x20
#define PHY_OFFSETW	0x30
#define CL_MIF		3
#define BOOT_KHZ	1552000

	.macro	adrl reg, sym
	adrp	\reg, \sym
	add	\reg, \reg, :lo12:\sym
	.endm

	.text
/*
 * Second preset call of exynos7_devfreq_mif_set_freq(): the RAM PLL has its new
 * rate and the RAM still runs from the bus PLL, the only moment at which the PHY
 * delays may change. x0 = data, w1 = level, w2 = timing set.
 */
	.globl	new_preset
new_preset:
	dsb	sy
	adr	x9, lanes
	mov	x10, #0
1:	add	x11, x0, x10, lsl #3
	ldr	x11, [x11, #DATA_PHY]
	add	x14, x9, x10, lsl #2
	ldr	w12, [x14]
	ldr	w13, [x14, #16]
	cmp	w1, #0
	csel	w12, w12, wzr, eq
	csel	w13, w13, wzr, eq
	str	w12, [x11, #PHY_OFFSETW]
	str	w13, [x11, #PHY_OFFSETR]
	add	x10, x10, #1
	cmp	x10, #4
	b.ne	1b
	dsb	sy
	b	exynos7_devfreq_mif_preset

/*
 * The automatic voltage control (CL-DVFS) knows Samsung's levels only. It stays
 * off at the new step, and 1552 MHz is still its level 0.
 */
	.globl	new_cl_stop
new_cl_stop:				/* w0 = domain, w1 = level */
	cmp	w1, #1
	csel	w1, wzr, w1, eq
	b	exynos7420_cl_dvfs_stop

	.globl	new_cl_start_target
new_cl_start_target:			/* w22 = level in exynos7_devfreq_mif_target() */
	cbnz	w22, 2f
	ret

	.globl	new_cl_start_tmu
new_cl_start_tmu:			/* level on the frame of ..._mif_tmu_notifier() */
	ldr	w1, [x29, #0x48]
	cbnz	w1, 2f
	ret
2:	mov	w0, #CL_MIF
	b	exynos7420_cl_dvfs_start

/*
 * Sleep: the bootloader wakes the RAM at 1552 MHz, so go to sleep there. The
 * devfreq limit holds until resume, whoever asks for more in between.
 */
	.globl	new_suspend
new_suspend:				/* x0 = data */
	stp	x29, x30, [sp, #-32]!
	mov	x29, sp
	stp	x19, x20, [sp, #16]
	ldr	x19, [x0, #DATA_DEVFREQ]
	bl	exynos7_devfreq_set_tREFI_1x
	add	x0, x19, #DEVFREQ_LOCK
	bl	mutex_lock
	ldr	x1, [x19, #DEVFREQ_MAX]
	ldr	w2, =FAST_KHZ
	cmp	x1, x2
	csel	x1, x1, x2, ls
	adrl	x3, saved_max
	str	w1, [x3]
	ldr	w2, =BOOT_KHZ
	sub	x4, x1, #1		/* 0 = no limit */
	cmp	x4, x2
	csel	x1, x1, x2, lo
	b	3f

	.globl	new_resume
new_resume:				/* stands in for pm_qos_request_active(x0) */
	stp	x29, x30, [sp, #-32]!
	mov	x29, sp
	stp	x19, x20, [sp, #16]
	mov	x20, x0
	adrp	x19, mif_data
	ldr	x19, [x19, :lo12:mif_data]
	ldr	x19, [x19, #DATA_DEVFREQ]
	add	x0, x19, #DEVFREQ_LOCK
	bl	mutex_lock
	adrl	x3, saved_max
	ldr	w1, [x3]
	str	x1, [x19, #DEVFREQ_MAX]
	mov	x0, x19
	bl	update_devfreq
	add	x0, x19, #DEVFREQ_LOCK
	bl	mutex_unlock
	mov	x0, x20
	ldp	x19, x20, [sp, #16]
	ldp	x29, x30, [sp], #32
	b	pm_qos_request_active

3:	str	x1, [x19, #DEVFREQ_MAX]
	mov	x0, x19
	bl	update_devfreq
	add	x0, x19, #DEVFREQ_LOCK
	bl	mutex_unlock
	ldp	x19, x20, [sp, #16]
	ldp	x29, x30, [sp], #32
	ret

/*
 * Last opp_disable() of exynos7_init_mif_table(): the new row was made for
 * Samsung's 6 and 8 Gb dies, other memory keeps 1552 MHz.
 * x0 = x20 = device, x1 = rate, x19 = data.
 */
	.globl	new_opp_disable
new_opp_disable:
	stp	x29, x30, [sp, #-16]!
	mov	x29, sp
	bl	opp_disable
	ldr	w1, [x19, #DATA_MAKER]
	ldr	w2, [x19, #DATA_DENSITY]
	cmp	w1, #1
	b.ne	4f
	cmp	w2, #3
	b.ne	5f
4:	mov	x0, x20
	ldr	w1, =FAST_KHZ
	bl	opp_disable
5:	ldp	x29, x30, [sp], #16
	ret

	.balign	4
	.globl	lanes
lanes:	.word	LANES			/* write ch0-3, read ch0-3 */
	.ltorg
	.globl	cave_end
cave_end:
