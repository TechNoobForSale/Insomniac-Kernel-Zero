
# Inferno: a start script of an earlier Inferno goes, this zip's own one is added if it has one.
$bin/magiskboot cpio ramdisk.cpio "extract init.rc init.rc.tmp" || abort "No init.rc in the ramdisk. Nothing was flashed.";
grep -v '^import /init.inferno.rc' init.rc.tmp > init.rc.new;
if [ -f $home/init.inferno.rc ]; then
  ui_print "Adding the RAM start script (1552 MHz while booting, @MHZ@ MHz 30 s later)...";
  (echo "import /init.inferno.rc"; cat init.rc.new) > init.rc.add; mv -f init.rc.add init.rc.new;
  $bin/magiskboot cpio ramdisk.cpio "add 0750 init.inferno.rc $home/init.inferno.rc" || abort "Patching the ramdisk failed. Nothing was flashed.";
elif $bin/magiskboot cpio ramdisk.cpio "exists init.inferno.rc"; then
  ui_print "Removing the RAM start script of an earlier Inferno...";
  $bin/magiskboot cpio ramdisk.cpio "rm init.inferno.rc" || abort "Patching the ramdisk failed. Nothing was flashed.";
fi;
if ! cmp -s init.rc.tmp init.rc.new; then
  $bin/magiskboot cpio ramdisk.cpio "add 0750 init.rc init.rc.new" || abort "Patching the ramdisk failed. Nothing was flashed.";
fi;
rm -f init.rc.tmp init.rc.new;
