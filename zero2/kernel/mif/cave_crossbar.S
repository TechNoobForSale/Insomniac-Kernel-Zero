/* SPDX-License-Identifier: GPL-2.0
 *
 * The crossbar (CCORE) at 600 MHz or a bit more while the RAM is at its highest level. bake_crossbar.py links this into unused padding.
 *
 * It comes from MFC_PLL, the source of the video decoder (468 MHz). It is off most of the time, and only then the crossbar
 * gets it. Linux doesn't know about it: in its books the crossbar stays at Samsung's 532 MHz from CCI_PLL, and MFC_PLL is off.
 * So CCI_PLL is always there to go back to, and the first other user of MFC_PLL has to switch it on through
 * samsung_composite_pll_enable(). There the crossbar goes back to 532 and the PLL to 468 MHz before anybody else sees it. When the
 * last user leaves through samsung_composite_pll_disable(), the crossbar takes it again. The storage does that a few times per
 * second, its 26 MHz clock is made from this PLL (468 / 18).
 *
 * clk_enable_lock() protects all of it. MFC_PLL is that fast only while the crossbar has it.
 *
 * MFC_PLL makes 24 MHz * M / P / 2^S. The bootloader has set P, and it stays (the PLL's waiting time belongs to it):
 *	468 MHz: M = 117 for P = 3 (as on the test phone) and 234 for P = 6 (as in Samsung's source), S = 1
 *	FAST * 8 MHz: M = FAST or 2 * FAST, S = 0
 */
#define CON		0x130		/* MFC_PLL, in CMU_TOPC */
#define SEL		0x208		/* bits 0-3: source of the crossbar, 2 = CCI_PLL, 3 = MFC_PLL */
#define CLK_COUNT	0x50		/* struct clk */
#define SLOW		117
#define LOCKED		29
#define WANTED		0x44		/* in the PLL's entry, 4 bytes that the compiler left empty: 1 = the RAM is at its highest level */

	.macro	mfc_pll reg		/* its entry in exynos7420_pll_clks[]. Not clk->hw, that is the clk_composite around it */
	adrp	\reg, mfc_entry
	add	\reg, \reg, :lo12:mfc_entry
	.endm

	.section .text.first, "ax"
/* Both crossbar calls of exynos7_devfreq_mif_set_freq(). w0 = old level, w1 = new level */
	.globl	new_ccore
new_ccore:
	stp	x29, x30, [sp, #-32]!
	mov	x29, sp
	stp	x19, x20, [sp, #16]
	mov	w19, w0
	mov	w20, w1
	cbnz	w0, 1f
	bl	want				/* w0 = 0: the first step away from the highest level */
1:	mov	w0, w19
	mov	w1, w20
	bl	ccore_set_freq
	cbnz	w20, 2f
	mov	w0, #1				/* the last step to the highest level */
	bl	want
2:	ldp	x19, x20, [sp, #16]
	ldp	x29, x30, [sp], #32
	ret

/* exynos7_devfreq_mif_target(), "is it the same speed as before?": x23 = before, x0 = now, w22 = level */
	.globl	same_level
same_level:
	cmp	x23, x0
	b.eq	1f
	b	target_go
1:	cbnz	w22, 2f
	mov	w0, #1				/* in case the PLL wasn't steady the last time */
	bl	want
2:	b	target_out

/* First instruction of samsung_composite_pll_enable(). x0 = the PLL's entry. The caller has clk_enable_lock() */
	.globl	new_pll_enable
new_pll_enable:
	mfc_pll	x16
	cmp	x0, x16
	b.ne	pll_enable
	stp	x29, x30, [sp, #-32]!
	mov	x29, sp
	str	x0, [sp, #16]
	bl	give_back
	ldr	x0, [sp, #16]
	ldp	x29, x30, [sp], #32
pll_enable:
	ldr	w3, [x0, #0x74]			/* the instruction that was there */
	b	samsung_composite_pll_enable + 4

/* First instruction of samsung_composite_pll_disable(), the same way */
	.globl	new_pll_disable
new_pll_disable:
	mfc_pll	x16
	cmp	x0, x16
	b.ne	pll_disable
	stp	x29, x30, [sp, #-16]!
	mov	x29, sp
	bl	pll_disable
	bl	take
	ldp	x29, x30, [sp], #16
	ret
pll_disable:
	ldr	w3, [x0, #0x74]
	b	samsung_composite_pll_disable + 4

	.text
/* The RAM is at its highest level (w0 = 1), or about to leave it (0). Its driver's lock is held */
want:
	stp	x29, x30, [sp, #-32]!
	mov	x29, sp
	stp	x19, x20, [sp, #16]
	mov	w19, w0
	bl	clk_enable_lock
	mov	x20, x0
	mfc_pll	x9
	str	w19, [x9, #WANTED]
	bl	take
	cbnz	w19, 1f
	bl	give_back
1:	mov	x0, x20
	bl	clk_enable_unlock
	ldp	x19, x20, [sp, #16]
	ldp	x29, x30, [sp], #32
	ret

/* The fast crossbar, if the RAM is fast and nobody uses MFC_PLL. With clk_enable_lock(). The PLL needs about 20 us */
take:
	stp	x29, x30, [sp, #-32]!
	mov	x29, sp
	stp	x19, x20, [sp, #16]
	mfc_pll	x0
	ldr	w0, [x0, #WANTED]
	cbz	w0, 9f
	adrp	x9, mfc_clk
	ldr	x0, [x9, :lo12:mfc_clk]		/* struct clk, the RAM driver has it since its start */
	ldr	w0, [x0, #CLK_COUNT]
	cbnz	w0, 9f
	ldr	x20, =TOPC
	ldr	w0, [x20, #SEL]
	and	w0, w0, #15
	cmp	w0, #2				/* also not equal if it is fast already */
	b.ne	9f
	mov	w1, #SLOW
	bl	speed
	b.ne	9f				/* a bootloader with another setting: 532 as before */
	mov	w1, #FAST
	bl	retune
	mfc_pll	x0
	bl	pll_enable
	mov	w19, #40			/* wait until it is steady, at most 0.2 ms */
1:	mov	x0, #5
	bl	__udelay
	ldr	w0, [x20, #CON]
	tbnz	w0, #LOCKED, 2f
	subs	w19, w19, #1
	b.ne	1b
	bl	give_back
	b	9f
2:	mov	w0, #3
	bl	select
9:	ldp	x19, x20, [sp, #16]
	ldp	x29, x30, [sp], #32
	ret

/* Is M = w1 for P = 3, or 2 * w1 for P = 6? The answer is in the flags, w10 = the PLL's register, w11 = that M */
speed:
	ldr	x9, =TOPC
	ldr	w10, [x9, #CON]
	ubfx	w11, w10, #10, #4		/* P / 4 = 0 or 1 */
	lsl	w11, w1, w11
	ubfx	w12, w10, #16, #10
	cmp	w11, w12
	ret

/* The crossbar back to 532 MHz, MFC_PLL off and back to 468. Nothing to do if it isn't fast. With clk_enable_lock() */
give_back:
	stp	x29, x30, [sp, #-16]!
	mov	x29, sp
	mov	w1, #FAST
	bl	speed
	b.ne	1f
	mov	w0, #2
	bl	select
	mov	w1, #SLOW
	bl	retune
1:	ldp	x29, x30, [sp], #16
	ret

/* MFC_PLL off, and M for w1. S is bit 5 of w1: 1 in SLOW, 0 in FAST. With clk_enable_lock(), nobody may use the PLL */
retune:
	stp	x29, x30, [sp, #-32]!
	mov	x29, sp
	str	w1, [sp, #16]
	mfc_pll	x0
	bl	pll_disable
	mov	x0, #2
	bl	__udelay
	ldr	w1, [sp, #16]
	bl	speed				/* w11 = the new M */
	bfi	w10, w11, #16, #10
	ubfx	w1, w1, #5, #1
	bfi	w10, w1, #0, #3
	str	w10, [x9, #CON]
	ldp	x29, x30, [sp], #32
	ret

/* The switch of the crossbar to source w0. Samsung's driver has other switches in the same register, so with its lock */
select:
	stp	x29, x30, [sp, #-32]!
	mov	x29, sp
	str	w0, [sp, #16]
	ldr	x0, =MUX_LOCK
	bl	_raw_spin_lock_irqsave
	mov	x1, x0
	ldr	x9, =TOPC
	ldr	w10, [x9, #SEL]
	ldr	w0, [sp, #16]
	bfi	w10, w0, #0, #4
	str	w10, [x9, #SEL]
	dsb	sy
	ldr	x0, =MUX_LOCK
	bl	_raw_spin_unlock_irqrestore
	mov	x0, #2				/* both clocks run, the switch needs a few cycles of each */
	bl	__udelay
	ldp	x29, x30, [sp], #32
	ret
	.ltorg

/* vpp_get_int_freq(), written over Samsung's. x0 = the scaler speed that the display needs, in kHz. Returns the lowest INT level
 * for it. Samsung reads the speeds from the scalers' own table, where INT 266, 200 and 100 are faster now. The display must ask
 * for the same INT levels as before, so here are Samsung's numbers */
	.section .text.vpp, "ax"
	.globl	vpp_int
vpp_int:
	adr	x4, 3f
	mov	w1, #11
1:	ldr	w5, [x4], #4
	cmp	x5, x0
	b.hs	2f
	sub	w1, w1, #1
	cmp	w1, #6
	b.ne	1b
	mov	w1, #0
2:	adrp	x2, int_levels
	add	x2, x2, :lo12:int_levels
	mov	w3, #24
	umaddl	x1, w1, w3, x2
	ldr	x0, [x1]
	ret
3:	.word	117000, 156000, 234000, 266000, 334000	/* INT 100, 200, 266, 334, 400 */
