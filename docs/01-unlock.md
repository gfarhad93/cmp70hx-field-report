# Unlocking CMP 70HX: procedure, verification, rollback

## What the lock actually is

CMP 70HX is GA104 with 8 GB. NVIDIA limited it in firmware and driver, not in silicon: the
**instruction issue rate is capped at roughly 1/32**, so compute instructions are issued about
32 times less often. Clocks are normal (1545 / 9501 MHz) and power stays well below the cap
(80 W of 220 W).

A locked card measures **1.40 TFLOP/s** in fp16 matmul, where 30 SM of Ampere should give
25 to 35.

Memory is not throttled. 608 GB/s is there. That is why memory-bound work suffers less than
compute-bound work.

What the unlock does **not** give you: 30 SM and 3840 cores are an OTP mask. 48 SM will never
appear, and the nvlight project proved it by reading the disable masks directly (6 GPC, of
which GPC0 and GPC1 are fused off and one TPC is off in GPC2, leaving 15 TPC and 2 SM each).

## Tooling

Our recommendation is [Yrun00/cmp70hx-linux-unlock](https://github.com/Yrun00/cmp70hx-linux-unlock)
v0.2.6. It builds a patched `nvidia.ko` from the **official** NVIDIA source, activates only the
cards you name (gate on BDF plus PCI ID `10de:248a`), verifies registers afterwards and can
uninstall.

Alternatives:

- the composite module from
  [Manglobite/inference-cmp70-tuning](https://github.com/Manglobite/inference-cmp70-tuning).
  It works, but the patch came out of a closed-source ForgeMiner binary, so provenance is worse;
- [nvlight/cmp70hx-unlock](https://github.com/nvlight/cmp70hx-unlock) is a UEFI loader for
  Windows and is not usable on a Linux server. It is still the best source of explanation for
  what is locked.

## Prerequisites

| Requirement | How to check |
|---|---|
| kernel headers for the running kernel | `ls /lib/modules/$(uname -r)/build` |
| driver **610.43.03 open** | `modinfo -F license nvidia` should say `Dual MIT/GPL` |
| Secure Boot **off** | `mokutil --sb-state` should say `SecureBoot disabled` |
| no process holding the GPU | `fuser -v /dev/nvidia*` returns nothing |
| a reboot window | yes |

## Proving the source is authentic

```bash
curl -LO https://download.nvidia.com/XFree86/NVIDIA-kernel-module-source/NVIDIA-kernel-module-source-610.43.03.tar.xz
sha256sum NVIDIA-kernel-module-source-610.43.03.tar.xz
# 7e118923c7a23edc36114d63273a46e3e04e9af98695a42203e7ac2dfe9fc1dc
```

That hash is what the installer expects, so no third-party binary is needed. Worth doing: read
the patch overlay before compiling. Ours is six files, about 1263 added lines. No network
calls, no `exec` or `system()`, no file writes, no allocations. Register access is limited to
a known BAR0 window (`0x88000`, `0x88fe8`, `0x823800/830/834/b04`, `0x8c1c0`), and every write
is a read-modify-write with a readback check and a restore on failure.

## Installing the open driver

```bash
sudo systemctl stop nvidia-persistenced
sudo apt purge $(grep -v linux-firmware nvidia-packages.txt | cut -d: -f1)
sudo sh NVIDIA-Linux-x86_64-610.43.03.run --silent --kernel-module-type=open \
     --module-signing-secret-key=/var/lib/shim-signed/mok/MOK.priv \
     --module-signing-public-key=/var/lib/shim-signed/mok/MOK.der \
     --no-x-check --no-nouveau-check --disable-nouveau --no-backup
sudo depmod -a && sudo update-initramfs -u -k all
```

## Build and activate

```bash
python3 cmp70hx.py configure --cards 0000:01:00.0,0000:06:00.0,0000:07:00.0 \
        --gfx "" --output host.json          # compute only
python3 cmp70hx.py build  --config host.json --archive kms.tar.xz --output build --jobs 4
sudo /usr/src/linux-headers-$(uname -r)/scripts/sign-file sha256 \
     /var/lib/shim-signed/mok/MOK.priv /var/lib/shim-signed/mok/MOK.der build/nvidia.ko
sudo python3 cmp70hx.py seal    --build build
sudo python3 cmp70hx.py install --build build --ack-shared-driver
sudo python3 cmp70hx.py apply   --ack-shared-driver
sudo python3 cmp70hx.py status  --verify
sudo systemctl enable cmp70hx-unlock.service
```

Compiling the module takes about three minutes on four cores. Activation takes seconds, but
requires that nothing holds `/dev/nvidia*` at that moment. Stop the voice service, ComfyUI and
`nvidia-persistenced` first.

## Verification

```bash
modinfo -F srcversion /usr/local/lib/cmp70hx/nvidia.ko   # must match the loaded module
cat /sys/module/nvidia/srcversion
python3 scripts/check_unlock.py                          # expect 34+ TFLOP/s
```

Registers after activation, identical on every card: `0x823804=0xffffffff`,
`0x82381c=0x88888888`, `0x823820=0x8`, `0x823830=0x3`, `0x823834=0x3`.

## Rollback

1. `sudo systemctl disable cmp70hx-unlock`
2. `sudo touch /etc/cmp70hx.disabled`, then reboot
3. `sudo python3 cmp70hx.py uninstall`
4. Or simply go back to the distro driver, for example `apt install nvidia-driver-580-server`.

The VBIOS is never written, so there is nothing to brick permanently. The worst case is a card
that fails to initialise, which a reboot and a module rollback fix.

## The four walls we hit

**1. Secure Boot puts the kernel into `lockdown=integrity`, and userspace loses access to PCI
BARs.** The installer reads GPU registers through `mmap` of
`/sys/bus/pci/devices/<bdf>/resource0`. Under lockdown that returns `EPERM`:

```
Lockdown: python3: direct PCI access is restricted
mmap(resource0, ACCESS_READ) -> EPERM
```

Signing modules does not help here. MOK is about module signatures, not about BAR access. The
only fix is turning Secure Boot off in the BIOS (`Boot → Secure Boot → OS Type: Other OS`).

**2. The MOK manager does not always show up.** After `mokutil --import` the blue screen may
not appear on the next boot and the key stays unenrolled. It worked on the second attempt. If
it keeps failing, disable Secure Boot instead.

**3. After purging the Ubuntu nvidia packages, nouveau grabs the cards.** `modprobe nvidia`
returns `No such device` and dmesg says `GPU … is already bound to nouveau`. The
`nvidia-installer-disable-nouveau.conf` that the `.run` writes can end up **empty**. Fix:

```bash
sudo printf "blacklist nouveau\noptions nouveau modeset=0\n" \
     > /etc/modprobe.d/nvidia-installer-disable-nouveau.conf
sudo modprobe -r nouveau && sudo modprobe nvidia
sudo update-initramfs -u
```

**4. Service ordering.** Our voice bench loads torch and takes `nvidia_uvm`. If it starts
before the activator, `apply` dies with `Module nvidia_uvm is in use` and the cards stay
locked. The unit needs:

```ini
Requires=cmp70hx-unlock.service
After=network.target cmp70hx-unlock.service
```

We also wrapped activation in a retry loop of three attempts, 15 seconds apart. At boot,
`nvidia-smi` from the activator itself sometimes still holds the module when the next stage
tries to unload it.

## Living with it

- Do not upgrade the kernel without rebuilding the module. `apt-mark hold linux-image-*
  linux-headers-*`.
- `nvidia-smi -lgc 1545` does not survive a reboot. Put it in a oneshot unit.
- If matmul drops back to 1.4 TFLOP/s, the unlock is not applied. Check
  `journalctl -u cmp70hx-unlock` and `/var/lib/cmp70hx/boot-result.json`.
