// Fixed-build, non-relocating AArch64 additions. KVA constants are expanded by build.py.
// All replacement BL sites have a stacked LR. Preserve each caller's live registers.
.text
policy_init:
 stp x29,x30,[sp,#-32]!
 mov x29,sp
 stp x0,x22,[sp,#16]
 bl cpufreq_frequency_table_cpuinfo
 cbnz w0,policy_out
 ldp x8,x9,[sp,#16]
 ldr x10,=STOCK
 ldr w10,[x10,x9,lsl #2]
 ldr w11,[x8,#44]
 cmp w11,w10
 csel w11,w11,w10,lo
 str w11,[x8,#44]
policy_out:
 ldp x29,x30,[sp],#32
 ret

// x27 initially points to the chosen cpufreq row, w22 is 0=LITTLE or 1=big.
// This is after governor/QoS/table selection, before tracing and voltage lookup.
cap_target:
 ldr w27,[x27,#4]
 ldr x16,=CAPS
 ldr w16,[x16,w22,uxtw #2]
 cmp w27,w16
 csel w27,w27,w16,ls
 ret

// Keep voltage requests independent from Samsung ASV and safe-switch voltages.
// Load the active ASV base on every transition, then consume one aligned signed drop.
cpu_uv:
 ldr x16,=LIT_DROP
 mov x17,#96
 madd x16,x19,x17,x16
 ldr w17,[x16,x0,lsl #2]
 ldr w0,[x26,x0,lsl #2]
 b adjusted
gpu_uv:
 ldr w0,[x5,#4]
 // GPU table lookup increments x1 before comparison, row 0 is 852 MHz.
 cmp x1,#8
 b.hi uv_ret
 ldr x16,=GPU_DROP_MINUS4
 ldr w17,[x16,x1,lsl #2]
 b adjusted
mif_uv_a:
 ldr w0,[x0,#1424]
 b mif_uv
mif_uv_b:
 ldr x0,[x22,#1424]
mif_uv:
 ldr x16,=MIF_DROP
 ldr w17,[x16,w20,uxtw #2]
adjusted:
 cbz w17,uv_ret
 // Signed drop is base - request. Shift [-100000,150000] to [0,250000].
 ldr w16,=100000
 add w16,w17,w16
 ldr w17,=250000
 cmp w16,w17
 b.hi uv_ret
 ldr w17,=100000
 sub w16,w16,w17
 sub w16,w0,w16
 ldr w17,=500000
 cmp w16,w17
 csel w0,w16,w0,hs
uv_ret:
 ret

// Samsung limits MIF to the highest available baseline even when warm.
// Pass the requested bound only for a validated positive offset on this exact
// row. Preserve all switching-only and cold handling.
mif_bound:
 cbnz w1,mif_native
 cmp w0,w2
 b.ls mif_native
 ldr x8,=MIF_DROP
 ldr w8,[x8,w20,uxtw #2]
 cmp w8,wzr
 b.ge mif_native
 ldr x9,=MIF_V
 mov w10,#24
 madd x9,x20,x10,x9
 ldr w10,[x9]
 sub w10,w10,w8
 cmp w10,w0
 b.ne mif_native
 ldr w9,=1000000
 cmp w0,w9
 csel w2,w0,w2,ls
mif_native:
 b mif_get_limit_voltage

// Other domain flags, locks, thermal limits and CAL v12's lower maximum survive.
// No 852 access for empty ASV versions, a missing match, or an invalid voltage.
gpu_configure:
 stp x29,x30,[sp,#-48]!
 mov x29,sp
 stp x19,x20,[sp,#16]
 mov x19,x0
 bl gpu_dvfs_decide_max_clock
 mov w20,w0
 bl cal_get_table_ver
 ldr w8,[x19,#280]
 cmp w8,#852
 b.lo gpu_bin_done
 cmp w0,#15
 b.eq gpu_bin_volt
 cmp w0,#7
 b.lo gpu_bin_fallback
 cmp w0,#11
 b.hi gpu_bin_fallback
gpu_bin_volt:
 ldr x9,[x19,#96]
 ldr w10,[x9,#4]
 ldr w11,[x9,#52]
 cmp w10,w11
 b.lo gpu_bin_fallback
 ldr w11,=831250
 cmp w10,w11
 b.lo gpu_bin_fallback
 ldr w11,=1000000
 cmp w10,w11
 b.ls gpu_bin_done
gpu_bin_fallback:
 mov w8,#772
gpu_bin_done:
 str w8,[x19,#280]
 str w8,[x19,#284]
 ldr x9,=GPU_CAP
 str w8,[x9,#4]
 ldr w10,[x9,#8]
 cmp w8,w10
 csel w10,w8,w10,lo
 str w10,[x9]
 mov w0,w20
 ldp x19,x20,[sp,#16]
 ldp x29,x30,[sp],#48
 ret

// The caller needs the bounded MHz in w19 and the matching level in w0.
gpu_limit:
 ldr x16,=GPU_CAP
 ldr w16,[x16]
 cmp w19,w16
 csel w19,w19,w16,ls
 mov w0,w19
 b gpu_dvfs_get_level
gpu_margin:
 add w20,w0,w20
 ldr w16,=1000000
 cmp w20,w16
 csel w20,w20,w16,ls
 ret
gpu_ema:
 mov w0,#4
 b exynos_set_ema

// Extend the final successful Mali registration. Preserve original error result.
gpu_add:
 stp x29,x30,[sp,#-32]!
 mov x29,sp
 str x0,[sp,#16]
 bl device_create_file
 cbnz w0,gpu_add_done
 ldr x0,[sp,#16]
 ldr x1,=GPU_ATTR
 bl device_create_file
 ldr x0,[sp,#16]
 ldr x1,=GPU_MAX_ATTR
 bl device_create_file
 mov w0,#0
gpu_add_done:
 ldp x29,x30,[sp],#32
 ret
gpu_del:
 stp x29,x30,[sp,#-32]!
 mov x29,sp
 stp x0,x1,[sp,#16]
 ldr x1,=GPU_MAX_ATTR
 bl device_remove_file
 ldr x0,[sp,#16]
 ldr x1,=GPU_ATTR
 bl device_remove_file
 ldp x0,x1,[sp,#16]
 ldp x29,x30,[sp],#32
 b device_remove_file

// x0 = &data->devfreq->dev.kobj, x19 = data. Debug group result returned as-is.
// kobj is at device +16. Use the same class and private offsets as device_add.
mif_add:
 stp x29,x30,[sp,#-32]!
 mov x29,sp
 str x0,[sp,#16]
 bl sysfs_create_group
 cbnz w0,mif_add_done
 add x8,x19,#40
 ldr x9,=MIF_LOCK
 str x8,[x9]
 ldr x0,[sp,#16]
 ldr x1,=MIF_ATTR
 bl sysfs_create_file
 cbnz w0,mif_add_ok
 ldr x1,[sp,#16]
 ldr x0,[x1,#584]
 cbz x0,mif_add_ok
 ldr x0,[x0,#120]
 cbz x0,mif_add_ok
 add x0,x0,#24
 ldr x2,=MIF_ALIAS
 bl sysfs_create_link
 cbnz w0,mif_add_ok
 ldr x9,=LINKED
 mov w8,#1
 str w8,[x9]
mif_add_ok:
 mov w0,#0
mif_add_done:
 ldp x29,x30,[sp],#32
 ret
mif_del:
 stp x29,x30,[sp,#-32]!
 mov x29,sp
 str x0,[sp,#16]
 ldr x9,=LINKED
 ldr w8,[x9]
 cbz w8,mif_del_file
 str wzr,[x9]
 ldr x0,[x0,#656]
 ldr x0,[x0,#120]
 add x0,x0,#24
 ldr x1,=MIF_ALIAS
 bl sysfs_remove_link
mif_del_file:
 ldr x0,[sp,#16]
 add x0,x0,#72
 ldr x1,=MIF_ATTR
 bl sysfs_remove_file
 ldr x9,=MIF_LOCK
 str xzr,[x9]
 ldr x0,[sp,#16]
 ldp x29,x30,[sp],#32
 b devfreq_remove_device
.ltorg
part1_end:
.org 30560
// sysfs callbacks have (kobj/device, attr, buf [,count]). Descriptors have
// 32-byte attribute then pointer triple, two byte strides, count, skip, floor and ceiling.
// Maximum 20 rows of 16 bytes. No untrusted strings go into a format.
show_volt:
 stp x29,x30,[sp,#-96]!
 mov x29,sp
 stp x19,x20,[sp,#16]
 stp x21,x22,[sp,#32]
 stp x23,x24,[sp,#48]
 stp x25,x26,[sp,#64]
 stp x27,x28,[sp,#80]
 mov x19,x2
 mov x20,x2
 ldp x21,x22,[x1,#32]
 ldr x23,[x1,#48]
 ldp w24,w25,[x1,#56]
 ldp w26,w27,[x1,#64]
 mov w28,#0
 mov w9,#-1
 ldr x8,=GPU_ATTR
 cmp x1,x8
 b.ne sv_ready
 ldr x8,=GPU_HW
 ldr w9,[x8]
sv_ready:
 str w9,[sp,#-16]!
sv_next:
 cmp w28,w27
 b.eq sv_skip
 ldr w2,[x21]
 cmn w2,#1
 b.eq sv_skip
 ldr w8,[sp]
 cmp w2,w8
 b.hi sv_skip
 ldr w3,[x22]
 ldr w8,[x23]
 sub w3,w3,w8
 mov x0,x20
 ldr x1,=FMT
 bl sprintf
 add x20,x20,w0,uxtw
sv_skip:
 add x21,x21,x24
 add x22,x22,x25
 add x23,x23,#4
 add w28,w28,#1
 cmp w28,w26
 b.lo sv_next
 add sp,sp,#16
 sub x0,x20,x19
 ldp x19,x20,[sp,#16]
 ldp x21,x22,[sp,#32]
 ldp x23,x24,[sp,#48]
 ldp x25,x26,[sp,#64]
 ldp x27,x28,[sp,#80]
 ldp x29,x30,[sp],#96
 ret
show_cap:
 mov x0,x2
 ldr x2,[x1,#48]
 ldr w2,[x2]
 ldr x1,=ONE
 b sprintf

// Only accept decimal kHz (CPU/MIF) or MHz (GPU), one space, decimal uV.
// Caps take one decimal kHz value. One trailing newline is optional.
// Eight digits maximum per number prevents unsigned overflow.
store_volt:
 mov w4,#0
 b parse
store_cap:
 mov w4,#1
parse:
 cbz x3,bad_input
 cmp x3,#18
 b.hi bad_input
 add x5,x2,x3
 ldurb w6,[x5,#-1]
 cmp w6,#10
 b.ne parse_first
 sub x5,x5,#1
parse_first:
 mov w7,#0
 mov w8,#0
 mov w9,#10
parse_digit:
 cmp x2,x5
 b.hs parse_end
 ldrb w6,[x2],#1
 cmp w6,#32
 b.eq space
 sub w6,w6,#48
 cmp w6,#9
 b.hi bad_input
 add w8,w8,#1
 cmp w8,#8
 b.hi bad_input
 madd w7,w7,w9,w6
 b parse_digit
space:
 cbnz w4,bad_input
 cbz w8,bad_input
 mov w10,w7
 mov w4,#2
 b parse_first
parse_end:
 cbz w8,bad_input
 cbz w4,bad_input
 cmp w4,#1
 b.ne lookup
 mov w10,w7
 ldr w6,[x1,#72]
 cmp w10,w6
 b.lo bad_input
lookup:
 cbz w10,bad_input
 ldr x11,[x1,#32]
 ldr w12,[x1,#56]
 ldp w13,w14,[x1,#64]
 mov w15,#0
scan:
 ldr w6,[x11]
 cmp w10,w6
 b.eq found
 add x11,x11,x12
 add w15,w15,#1
 cmp w15,w13
 b.lo scan
bad_input:
 mov x0,#-22
 ret
found:
 cmp w15,w14
 b.eq bad_input
 ldr x6,=GPU_ATTR
 cmp x1,x6
 b.eq gpu_row
 ldr x6,=GPU_MAX_ATTR
 cmp x1,x6
 b.ne row_ready
gpu_row:
 ldr x6,=GPU_HW
 ldr w6,[x6]
 cmp w10,w6
 b.hi bad_input
row_ready:
 ldr x11,[x1,#48]
 cmp w4,#1
 b.ne check_volt
 str w10,[x11]
 mov x0,x3
 ret
check_volt:
 ldr x12,[x1,#40]
 ldr w13,[x1,#60]
 madd x12,x13,x15,x12
 ldr w12,[x12]
 ldr w6,[x1,#72]
 cmp w7,w6
 b.lo bad_input
 ldr w6,[x1,#76]
 cmp w7,w6
 b.hi bad_input
 sub w12,w12,w7
 ldr w6,=100000
 add w8,w12,w6
 ldr w6,=250000
 cmp w8,w6
 b.hi bad_input
 mov w6,#6250
 udiv w7,w8,w6
 msub w6,w7,w6,w8
 cbnz w6,bad_input
 add x11,x11,x15,lsl #2
 ldr x6,=MIF_ATTR
 cmp x1,x6
 b.eq store_mif
 str w12,[x11]
 mov x0,x3
 ret
// MIF can sample the target at multiple points in one transition.
store_mif:
 ldr x0,=MIF_LOCK
 ldr x0,[x0]
 cbz x0,bad_input
 stp x29,x30,[sp,#-48]!
 mov x29,sp
 stp x0,x3,[sp,#16]
 stp x11,x12,[sp,#32]
 bl mutex_lock
 ldp x11,x12,[sp,#32]
 str w12,[x11]
 ldr x0,[sp,#16]
 bl mutex_unlock
 ldr x0,[sp,#24]
 ldp x29,x30,[sp],#48
 ret
.ltorg
part2_end:
