#!/system/bin/sh
# Read-only. Run from a root Android shell after the first boot, before opening hKtweaks.
P=/sys/devices/system/cpu/cpufreq/mp-cpufreq
G=/sys/devices/14ac0000.mali
M=/sys/class/devfreq/17000010.devfreq_mif
N=/sys/class/devfreq/exynos7-devfreq-mif
errors=0
expected=${1:-772}
case "$expected" in 772|852) ;; *) echo "Use check-zero.sh 772 or check-zero.sh 852"; exit 2;; esac

warn() {
    echo "CHECK FAILED: $*"
    errors=$((errors+1))
}
read_node() {
    if [ -r "$1" ]; then
        echo "---- $1"
        cat "$1" || warn "cannot read $1"
        echo
    else
        warn "missing $1"
    fi
}
verify_table() {
    read_node "$1"
    [ -r "$1" ] || return
    count=0
    while read -r f v rest; do
        case "$f$v" in *[!0-9]*) warn "non-numeric row in $1";; esac
        [ -n "$f" ] && [ -n "$v" ] && [ -z "$rest" ] || warn "unexpected row in $1"
        count=$((count+1))
    done < "$1"
    [ "$count" = "$2" ] || warn "expected $2 voltage rows in $1, got $count"
}
[ "$(id -u)" = 0 ] || { echo "Run with su from your Android shell"; exit 1; }
uname -a
[ "$(uname -r)" = "3.10.61-Insomniac Kernel Zero" ] || warn "unexpected kernel name"
T=/sys/class/thermal/thermal_zone0
[ "$(cat "$T/type")" = exynos-therm ] || warn "unexpected thermal zone"
for i in 0 1 2 3 4; do
    trip=$(cat "$T/trip_point_${i}_temp")
    echo "CPU thermal trip $i = $trip"
    [ "$trip" = "$((95000+1000*i))" ] || warn "unexpected trip $i"
done
for f in tdp control_temp enabled; do read_node "/sys/kernel/debug/ipa/$f"; done
getprop ro.bootloader
getprop ro.hardware
getprop sys.boot_completed
cat /proc/device-tree/model; echo
[ "$(getprop sys.boot_completed)" = 1 ] || warn "Android has not finished starting"
[ "$(getprop ro.hardware)" = samsungexynos7420 ] || warn "unexpected SoC"
if [ -x /sbin/magisk ]; then /sbin/magisk -v; else warn "Magisk binary missing"; fi
for c in 0 1; do
    if [ "$c" = 0 ]; then
        cpu=0; stock=1500000; top=2000000; n=17
    else
        cpu=4; stock=2100000; top=2496000; n=20
    fi
    F=/sys/devices/system/cpu/cpu$cpu/cpufreq
    read_node "$P/cluster${c}_freq_table"
    read_node "$P/cluster${c}_oc_limit"
    [ "$(cat "$P/cluster${c}_oc_limit" 2>/dev/null)" = "$stock" ] || warn "unexpected cluster $c ceiling"
    for name in cpuinfo_max_freq scaling_min_freq scaling_max_freq scaling_cur_freq scaling_governor; do
        read_node "$F/$name"
    done
    [ "$(cat "$F/cpuinfo_max_freq" 2>/dev/null)" = "$top" ] || warn "unexpected hardware maximum for cluster $c"
    for name in scaling_max_freq scaling_cur_freq; do
        v=$(cat "$F/$name" 2>/dev/null)
        [ "$v" -le "$stock" ] 2>/dev/null || warn "cluster $c $name unavailable or above stock. Check old profiles and clock readings."
    done
    verify_table "$P/cluster${c}_volt_table" "$n"
done
read_node "$G/max_clock"
read_node "$G/dvfs_table"
read_node "$G/clock"
read_node "$G/asv_table"
read_node "$G/time_in_state"
read_node "$G/dvfs_governor"
read_node "$G/dvfs_max_lock"
read_node "$G/dvfs_max_lock_status"
ceiling=$(cat "$G/max_clock" 2>/dev/null)
[ "$ceiling" = "$expected" ] || warn "expected initial maximum $expected MHz. Check ASV restrictions or old profiles."
gpurows=0
gpulist=
while read -r f v rest; do
    gpurows=$((gpurows+1))
    gpulist="$gpulist $f"
    [ "$v" -ge 500000 ] && [ "$v" -le 1000000 ] || warn "GPU row $f outside regulator range"
done < "$G/volt_table"
case "$gpulist" in
    " 852 772 700 600 544 420 350 266") ;;
    " 772 700 600 544 420 350 266"|" 700 600 544 420 350 266") echo "852 MHz unavailable. Keep the hardware restriction." ;;
    *) warn "unexpected GPU clock list $gpulist" ;;
esac
verify_table "$G/volt_table" "$gpurows"
verify_table "$M/volt_table" 12
[ -r "$N/volt_table" ] && [ "$(cat "$N/volt_table")" = "$(cat "$M/volt_table")" ] || warn "MIF alias differs"
for path in "$P/cluster0_volt_table" "$P/cluster1_volt_table" "$G/volt_table" "$M/volt_table"; do
    case "$path" in
        */cluster0_volt_table) label=cpuCl0 ;;
        */cluster1_volt_table) label=cpuCl1 ;;
        "$G/volt_table") label=gpu ;;
        *) label=busMif ;;
    esac
    cache=/data/.hKtweaks/${label}_stock_voltage
    if [ -f "$cache" ]; then
        [ "$(cat "$cache")" = "$(cat "$path")" ] || warn "$cache differs from the current table. Do not apply a profile."
    fi
done
read_node /sys/kernel/debug/asv_summary
read_node /sys/class/thermal/thermal_zone0/temp
echo "Check count with warnings: $errors. This snapshot cannot prove stability or measure a physical clock."
[ "$errors" = 0 ]
