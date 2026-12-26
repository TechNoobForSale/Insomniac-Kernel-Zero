/* SPDX-License-Identifier: GPL-2.0
 *
 * Code added to the GPU772 kernel for the GPU steps above 852 MHz. It sits in the
 * same unused padding as the RAM code (kernel/mif/cave.S), behind it. bake_gpu.py
 * links it, defines the symbols and points the calls listed there to it.
 *
 * Levels: the first NEW ones are new, then comes 852 MHz, which was level 0 before.
 */
#define PF_TABLE	0x60	/* struct exynos_context */
#define PF_CUR_CLOCK	0x10c
#define PF_MAX_CLOCK	0x118
#define PF_MAX_LIMIT	0x11c
#define ROW		0x30	/* gpu_dvfs_info: clock, voltage, ... */
#define PLL_LOCK_REG	0x28	/* struct samsung_clk_pll */
#define PLL_CON_REG	0x30
#define SAMSUNG_UV	1000000	/* vdd_g3d in Samsung's device tree */

	.text
/*
 * Runs once, after the driver has filled in the voltages of this chip. The new
 * speeds aren't in Samsung's voltage table: get_match_volt() gives them the highest
 * voltage of the domain, so each gets its own one here. 852 MHz and everything
 * above it only for chips whose table has a sane 852 MHz voltage, as before.
 */
	.globl	new_gpu_configure
new_gpu_configure:
	stp	x29, x30, [sp, #-32]!
	mov	x29, sp
	stp	x19, x20, [sp, #16]
	mov	x19, x0
	bl	gpu_dvfs_decide_max_clock	/* 700 MHz for voltage table 12 */
	mov	w20, w0
	bl	cal_get_table_ver
	ldr	w8, [x19, #PF_MAX_CLOCK]
	cmp	w8, #852
	b.lo	3f
	cmp	w0, #15
	b.eq	1f
	sub	w1, w0, #7
	cmp	w1, #4
	b.hi	2f
1:	ldr	x9, [x19, #PF_TABLE]
	ldr	w10, [x9, #NEW * ROW + 4]
	ldr	w11, [x9, #(NEW + 1) * ROW + 4]
	cmp	w10, w11
	b.lo	2f
	ldr	w11, =831250
	cmp	w10, w11
	b.lo	2f
	ldr	w11, =SAMSUNG_UV
	cmp	w10, w11
	b.hi	2f
	adr	x13, adds
	mov	w14, #NEW
0:	ldr	w12, [x13], #4
	add	w12, w10, w12
	cmp	w12, w11
	csel	w12, w12, w11, ls
	str	w12, [x9, #4]
	add	x9, x9, #ROW
	subs	w14, w14, #1
	b.ne	0b
	b	3f
2:	mov	w8, #772
3:	str	w8, [x19, #PF_MAX_CLOCK]
	str	w8, [x19, #PF_MAX_LIMIT]
	ldr	x9, =GPU_CAP			/* owner's limit, this chip's limit, limit at start */
	str	w8, [x9, #4]
	ldr	w10, [x9, #8]
	cmp	w8, w10
	csel	w10, w8, w10, lo
	str	w10, [x9]
	mov	w0, w20
	ldp	x19, x20, [sp, #16]
	ldp	x29, x30, [sp], #32
	ret

/* the cold phone's extra voltage: w20 = w20 + w0, never above Samsung's limit unless w0 is already */
	.globl	new_gpu_margin
new_gpu_margin:
	add	w20, w0, w20
	ldr	w16, =SAMSUNG_UV
	cmp	w16, w0
	csel	w16, w16, w0, hs
	cmp	w20, w16
	csel	w20, w20, w16, ls
	ret

/*
 * The automatic voltage control (CL-DVFS) runs in a small processor that knows
 * Samsung's levels only: 852 MHz stays its level 0, and it is off above that.
 */
	.globl	new_gpu_cl_stop
new_gpu_cl_stop:				/* w0 = domain, w1 = level */
	subs	w1, w1, #NEW
	csel	w1, wzr, w1, lt
	b	exynos7420_cl_dvfs_stop

	.globl	new_gpu_cl_start
new_gpu_cl_start:				/* w0 = domain, x19 = exynos_context */
	ldr	w1, [x19, #PF_CUR_CLOCK]
	cmp	w1, #852
	b.hi	4f
	b	exynos7420_cl_dvfs_start
4:	ret

/* divider of the speed monitor's clock: x1 = table for 852 to 266 MHz, w25 = level. Result in x1 */
	.globl	new_gpu_hpm
new_gpu_hpm:
	subs	w16, w25, #NEW
	b.lt	5f
	ldrsw	x1, [x1, w16, uxtw #2]
	ret
5:	mov	x1, #4
	ret

/*
 * End of samsung_pll145xx_set_rate(): Samsung waits for the lock without a limit.
 * If the PLL can't do one of the new speeds, it goes to 772 MHz after 1 ms and the
 * GPU runs, and reports, that. x19 = PLL, x20 = rate. 24 MHz timer.
 */
	.globl	new_pll_wait
new_pll_wait:
	ldr	x0, [x19, #PLL_CON_REG]
	mrs	x3, cntvct_el0
	mov	w5, #24000
6:	ldr	w1, [x0]
	dsb	ld
	tbnz	w1, #29, 8f
	mrs	x4, cntvct_el0
	sub	x4, x4, x3
	cmp	x4, x5
	b.lo	6b
	ldr	w6, =852000000
	cmp	x20, x6
	b.ls	6b
	mov	x20, xzr			/* once */
	ldr	w6, =0x7c00c0f8			/* all but P, M, S and enable */
	and	w1, w1, w6
	ldr	w6, =(193 << 16 | 6 << 8)
	orr	w1, w1, w6
	dsb	st
	str	w1, [x0]
	dsb	st
	orr	w1, w1, #0x80000000
	str	w1, [x0]
	b	6b
8:	b	pll_wait_done
adds:	.word	ADDS			/* uV over 852 MHz, highest speed first */
	.ltorg
	.globl	cave_end
cave_end:
