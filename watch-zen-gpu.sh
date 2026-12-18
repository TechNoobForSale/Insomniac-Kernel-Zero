#!/system/bin/sh
# Read-only sampler. Use in a root shell. Stop with Ctrl+C.
G=/sys/devices/14ac0000.mali
[ -r "$G/max_clock" ] && [ -r "$G/volt_table" ] || { echo "Missing ZEN GPU controls"; exit 1; }
R=
for p in /sys/class/regulator/regulator.*; do
    if [ "$(cat "$p/name" 2>/dev/null)" = vdd_g3d ]; then R=$p; break; fi
done
[ -n "$R" ] || { echo "Cannot identify vdd_g3d"; exit 1; }
echo "All samples. Clock or power can change between reads."
echo "Before_MHz After_MHz Max_MHz Power Load_pct Mali_uV Regulator_uV SoC_mC"
while true; do
    a=$(cat "$G/clock") || exit 1
    v=$(cat "$G/vol")
    r=$(cat "$R/microvolts")
    p=$(cat "$G/power_state")
    u=$(cat "$G/utilization")
    f=$(cat "$G/clock") || exit 1
    m=$(cat "$G/max_clock") || exit 1
    t=$(cat /sys/class/thermal/thermal_zone0/temp)
    echo "$a $f $m $p $u $v $r $t"
    sleep 0.25
done
