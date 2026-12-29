#!/usr/bin/env python3
"""Runs the installer of a kernel zip on boot images in files and checks what it writes.

usage: test_zip.py kernel.zip boot.img          (needs qemu-arm-static)

boot.img is a rooted G928F Nougat boot image. From it come the cases: as it is, flashed
twice, over an older Inferno, a ROM without Magisk but with dm-verity and without the deep
sleep fix, and things the installer has to refuse.
"""
import atexit, concurrent.futures, hashlib, os, re, shutil, subprocess, sys, tempfile, time, zipfile
zipname, boot = map(os.path.abspath, sys.argv[1:3])
T = tempfile.mkdtemp(prefix='zip-test-', dir='/dev/shm')
atexit.register(shutil.rmtree, T, True)

def tools(d):                                                       # the zip's own ARM magiskboot, through qemu
    b = d + '/tools/magiskboot'; os.rename(b, b + '.arm')
    open(b, 'w').write('#!/bin/sh\nexec qemu-arm-static %s.arm "$@"\n' % b)
    for f in (b, b + '.arm'): os.chmod(f, 0o755)
def install(image, name, model='G928FXXS5CRH1', android='7.0'):
    d = T + '/' + name; os.mkdir(d); z = zipfile.ZipFile(zipname); z.extractall(d); tools(d)
    dev = d + '.dev'; shutil.copy(image, dev)
    s = open(d + '/anykernel.sh').read(); assert s.count('\nblock=/dev/block') == 1
    open(d + '/anykernel.sh', 'w').write(re.sub(r'\nblock=\S+;', '\nblock=%s;' % dev, s))
    os.makedirs(d + '.bin'); open(d + '.bin/getprop', 'w').write('#!/bin/sh\ncase $1 in ro.boot.bootloader) echo %s;; ro.build.version.release) echo %s;; esac\n' % (model, android)); os.chmod(d + '.bin/getprop', 0o755)
    # the installer fills the partition up with zeros: the size limit ends the file where the partition would
    r = subprocess.run('ulimit -f %d; cd %s && PATH=%s.bin:$PATH home=%s bash anykernel.sh 1' % (os.path.getsize(boot) // 512, d, d, d), shell=True, capture_output=True, text=True)
    return r.returncode, r.stdout + r.stderr, dev
def unpack(image, name):
    d = T + '/' + name; os.mkdir(d); z = zipfile.ZipFile(zipname); z.extract('tools/magiskboot', d); tools(d)
    subprocess.run([d + '/tools/magiskboot', 'unpack', '-h', image], cwd=d, check=True, capture_output=True)
    return d
def files(d):                                                       # what is in the ramdisk: name to content
    b, i, r = open(d + '/ramdisk.cpio', 'rb').read(), 0, {}
    while True:
        assert b[i:i + 6] == b'070701'; h = [int(b[i + 6 + 8 * k:i + 14 + 8 * k], 16) for k in range(13)]
        name = b[i + 110:i + 110 + h[11] - 1].decode(); i = i + 110 + h[11] + 3 & ~3
        if name == 'TRAILER!!!': return r
        if h[1] & 0o170000 != 0o040000: r[name] = b[i:i + h[6]]
        i = i + h[6] + 3 & ~3
z = zipfile.ZipFile(zipname); image, tree = z.read('Image'), z.read('dt'); rc = z.read('init.inferno.rc').decode()
def off_switch():                                                   # the start script's own command, with 0.1 instead of 30 and 5 seconds
    words = [a or b for a, b in re.findall(r'"([^"]*)"|(\S+)', next(l for l in rc.split('\n') if l.startswith('service inferno_ram ')))]       # as init splits a line
    assert words[:4] == ['service', 'inferno_ram', '/system/bin/sh', '-c'] and len(words) == 5
    if 'zero_stock' not in words[4]: assert words[4] == 'sleep 30'; return
    with tempfile.TemporaryDirectory() as d:
        cmd = words[4].replace('/data/local/tmp', d).replace('sleep 30', 'sleep 0.1').replace('sleep 5', 'sleep 0.1'); f = d + '/zero_stock'; assert cmd.count('0.1') == 2
        for shell in (['sh'], ['bash', '--posix']):
            assert subprocess.run([*shell, '-c', cmd], timeout=5).returncode in (0, 1)
            open(f, 'w').close(); p = subprocess.Popen([*shell, '-c', cmd]); time.sleep(.8); assert p.poll() is None, 'it goes on although the file is there'
            os.remove(f); p.wait(5)
    print('start script: waits as long as /data/local/tmp/zero_stock exists, and goes on without it')
MHZ = re.search(r'max_freq (\d+)000\n', rc).group(1)
last = rc.split('\non property:init.svc.inferno_ram=stopped\n')[1]             # all of it 30 seconds after the boot, and nothing init doesn't know
assert all(re.fullmatch(r'    (#.*|write /sys/\S+ \S+|chown root root /sys/\S+|chmod 0644 /sys/\S+)|', l) for l in last.split('\n')), last
print('start script: %s MHz, limits of Samsung\'s heat service %s' % (MHZ, 'off' if 'dvfs_max_lock 0\n' in last and 'cpufreq_max_limit -1\n' in last else 'untouched'))

def check(dev, before, name, changed):
    d = unpack(dev, name); a, b = files(before), files(d)
    k = open(d + '/kernel', 'rb').read(); same = k == image or k == image.replace(b'skip_initramfs\0', b'want_initramfs\0')
    assert same and open(d + '/extra', 'rb').read() == tree, 'kernel or device tree'
    assert os.path.getsize(dev) == os.path.getsize(boot)
    h = [open(x + '/header').read() for x in (before, d)]; assert h[0] == h[1], 'command line'
    diff = sorted(f for f in a.keys() | b.keys() if a.get(f) != b.get(f)); assert set(diff) <= set(changed), diff
    init = b['init.rc'].decode().split('\n'); assert init.count('import /init.inferno.rc') == 1
    assert b['init.inferno.rc'].decode() == rc
    return d, diff
OK = ['init.rc', 'init.inferno.rc', '.backup/.magisk']
orig = unpack(boot, 'orig')
R = lambda *a, c: subprocess.run([c + '/tools/magiskboot', *a], cwd=c, check=True, capture_output=True)

def rooted():
    r, out, dev = install(boot, 'a'); assert r == 0, out
    d, diff = check(dev, orig, 'a.out', OK); print('rooted SmokkieROM: only', ', '.join(diff), 'change')
    r, out, dev2 = install(dev, 'b'); assert r == 0, out
    check(dev2, d, 'b.out', []); print('flashed again: nothing more changes')

    # an older Inferno with another speed
    old = T + '/old'; shutil.copytree(d, old)
    open(old + '/old.rc', 'w').write(rc.replace(MHZ, '1792'))
    os.chmod(old + '/tools/magiskboot', 0o755); open(old + '/tools/magiskboot', 'w').write('#!/bin/sh\nexec qemu-arm-static %s/tools/magiskboot.arm "$@"\n' % old)
    R('cpio', 'ramdisk.cpio', 'add 0750 init.inferno.rc old.rc', c=old); R('repack', dev, 'old.img', c=old)
    pad = open(old + '/old.img', 'rb').read(); open(old + '/old.img', 'wb').write(pad.ljust(os.path.getsize(boot), b'\0')[:os.path.getsize(boot)])
    r, out, dev3 = install(old + '/old.img', 'c'); assert r == 0, out
    check(dev3, unpack(old + '/old.img', 'c.in'), 'c.out', ['init.inferno.rc']); print('over an Inferno with 1792 MHz: its start script is replaced')
def other_rom():                                                    # no root, dm-verity on, no deep sleep fix
    rom = T + '/rom'; shutil.copytree(orig, rom); open(rom + '/tools/magiskboot', 'w').write('#!/bin/sh\nexec qemu-arm-static %s/tools/magiskboot.arm "$@"\n' % rom)
    R('cpio', 'ramdisk.cpio', 'restore', c=rom)
    was = files(orig); fixes = [f for f, c in was.items() if b'temporary none' in c and not f.startswith('.backup')]
    for f in fixes:
        open(rom + '/x', 'wb').write(was[f].replace(b'temporary none', b'write back')); R('cpio', 'ramdisk.cpio', 'add 0750 %s x' % f, c=rom)
    tab = was['fstab.samsungexynos7420'].decode()
    new = re.sub(r'(?m)^(/dev/block/platform/\S*SYSTEM\s.*?)wait\S*', r'\1wait,verify', tab); assert new.count('verify') >= 1, tab
    open(rom + '/x', 'w').write(new); R('cpio', 'ramdisk.cpio', 'add 0640 fstab.samsungexynos7420 x', c=rom); R('repack', boot, 'rom.img', c=rom)
    i = open(rom + '/rom.img', 'rb').read(); open(rom + '/rom.img', 'wb').write(i.ljust(os.path.getsize(boot), b'\0')[:os.path.getsize(boot)])
    start = unpack(rom + '/rom.img', 'd.in'); r, out, dev4 = install(rom + '/rom.img', 'd'); assert r == 0, out
    d, diff = check(dev4, start, 'd.out', ['init.rc', 'init.inferno.rc', 'init.zero.rc', 'fstab.samsungexynos7420', 'fstab.samsungexynos7420.fwup', 'verity_key'])
    assert open(d + '/kernel', 'rb').read() == image and b'verify' not in files(d)['fstab.samsungexynos7420'] and files(d)['init.rc'].count(b'import /init.zero.rc') == 1
    print('other ROM without root: only', ', '.join(diff), 'change')
def refused():
    for name, kw in (('wrong phone', dict(model='G920FXXS5CRH1')), ('no device tree', {})):
        src = boot
        if name == 'no device tree':
            src = T + '/nodt.img'; b = bytearray(open(boot, 'rb').read()); b[40:44] = bytes(4); open(src, 'wb').write(b)
        r, out, dev = install(src, name.replace(' ', '-'), **kw)
        assert r and open(dev, 'rb').read() == open(src, 'rb').read(), name
        print('refused, nothing written: ' + name)
with concurrent.futures.ThreadPoolExecutor() as p:
    for f in [p.submit(f) for f in (rooted, other_rom, refused, off_switch)]: f.result()
print('ALL PASSED')
