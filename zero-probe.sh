#!/system/bin/sh
# Read-only. Run one domain per capture. No persistent phone settings or log files.
P=/sys/devices/system/cpu/cpufreq/mp-cpufreq
G=/sys/devices/14ac0000.mali
D=/sys/class/devfreq/exynos7-devfreq-mif
M=/sys/kernel/debug/mailbox
case "$1" in
 gpu) rail=g3d; table=$G/volt_table; clock=$G/clock; unit=MHz;;
 big) rail=atlas; table=$P/cluster1_volt_table; clock=/sys/devices/system/cpu/cpu4/cpufreq/scaling_cur_freq; unit=kHz;;
 little) rail=apollo; table=$P/cluster0_volt_table; clock=/sys/devices/system/cpu/cpu0/cpufreq/scaling_cur_freq; unit=kHz;;
 mif) rail=mif; table=$D/volt_table; clock=$D/cur_freq; unit=kHz;;
 *) echo "Usage: sh zero-probe.sh gpu|big|little|mif [sample_count]"; exit 1;;
esac
count=${2:-120}
case "$count" in *[!0-9]*|0) exit 2;; esac
R=
for path in /sys/class/regulator/regulator.*; do
 read -r name < "$path/name" || continue
 if [ "$name" = "vdd_$rail" ]; then R=$path/microvolts; break; fi
done
for node in "$R" "$clock" "$table" "$M/cl_voltage"; do
 [ -r "$node" ] || { echo "Missing node $node for $rail. Check root and online CPUs."; exit 1; }
done
echo "# $(uname -r) $1 $unit $R"
cat "$M/cl_dvs_margin"
if [ "$1" = gpu ]; then echo "# max MHz $(cat "$G/max_clock")"; fi
echo "# table before"
cat "$table" || exit 1
echo "uptime_s freq1_$unit freq2_$unit reg_uV input_uV cl_uV mali_uV load_pct power1 power2 soc_mC status"
i=0
while [ "$i" -lt "$count" ]; do
 i=$((i+1))
 read -r ts rest < /proc/uptime
 p=-; q=-; v=-; u=-; vin=-; cl=-; t=-
 if [ "$1" = gpu ]; then read -r p < "$G/power_state" || [ -n "$p" ] || p=-; fi
 read -r a rest < "$clock" || [ -n "$a" ] || a=-
 read -r r rest < "$R" || [ -n "$r" ] || r=-
 while read -r key sep x y rest; do
   case "$1/$key" in
    gpu/g3d_voltage|mif/mif_voltage|big/atl_voltage|little/apo_voltage) vin=$x; cl=$y;;
   esac
 done < "$M/cl_voltage"
 if [ "$1" = gpu ]; then
  read -r v rest < "$G/vol" || [ -n "$v" ] || v=-
  read -r u rest < "$G/utilization" || [ -n "$u" ] || u=-
 fi
 read -r b rest < "$clock" || [ -n "$b" ] || b=-
 if [ "$1" = gpu ]; then read -r q < "$G/power_state" || [ -n "$q" ] || q=-; fi
 read -r t rest < /sys/class/thermal/thermal_zone0/temp || t=-
 status=matched
 [ "$a" = "$b" ] || status=transition
 if [ "$1" = gpu ] && [ "$p/$q" != 1/1 ]; then status=off_or_switching; fi
 case "$a$b$r" in *[!0-9]*) status=invalid;; esac
 [ "$a" != 0 ] || status=idle
 echo "$ts $a $b $r $vin $cl $v $u $p $q $t $status"
 sleep 0.25
done
echo "# table after"
cat "$table"
