# The rig: parts, power, risers, cooling

## Parts

| Part | Model |
|---|---|
| Motherboard | **ASUS P8Z77-V LX**, Intel Z77, 2012, ATX |
| BIOS | **2501**, 21.07.2014 |
| CPU | **Intel Core i5-3570**, 4 cores / 4 threads, 3.4 GHz, Ivy Bridge, LGA1155 |
| RAM | **16 GB DDR3**, about 15 GiB visible, the iGPU reserves a slice |
| GPUs | 3 × **NVIDIA CMP 70HX**, GA104, 8 GB GDDR6X, PCI `10de:248a`, subsystem `10de:248a`, VBIOS `94.04.5D.00.07` |
| GPU connection | **USB x1 to x16 risers** in the PCIe x1 slots (`PCIEX1_1`, `PCIEX1_2`); the third card also on a riser |
| GPU power | **two additional power supplies** for three cards, start-synced through an add2psu relay, plus the main PSU for the system |
| Disk 0 | SSD **Kingston SA400** 111.8 GB, system |
| Disk 1 | HDD **HGST HTS545050A7E680** 465.8 GB, models |
| OS | Ubuntu 24.04.5 LTS, kernel `6.8.0-151-generic` |
| Display | Intel integrated graphics over HDMI. **CMP cards have no video outputs** |

## Slots and links

| Slot | Electrical | What is plugged in |
|---|---|---|
| `PCIEX16_1` | x16 from CPU | free. We tested a card here, it still came up x1 |
| `PCIEX16_2` | x4 from chipset | free |
| `PCIEX1_1` | x1 from chipset | riser, card `06:00.0` |
| `PCIEX1_2` | x1 from chipset | riser, card `07:00.0` |
| `PCI1` to `PCI3` | 32-bit PCI legacy | unused |

Z77 provides eight PCIe 2.0 lanes for the chipset slots: x4 plus x1 plus x1 is six, so there is
headroom. The first x16 slot is wired to the CPU and independent of the chipset.

Every card ends up with **2.5 GT/s at width 1, which is 250 MB/s**:

```
LnkCap: Speed 2.5GT/s, Width x16
LnkSta: Speed 2.5GT/s, Width x1 (downgraded)
```

## Power

| Parameter | Value |
|---|---|
| Power cap | 220 W, default and maximum both 220, minimum 100 |
| Idle | 55–64 W per card, about 170 W for three |
| Under LLM prefill | 110–147 W per card |
| Under diffusion | 160–171 W per card |
| Highest we saw | 171 W of 220 |

Three cards under load pull up to about 500 W on the 12 V rail, plus the system. That is why
there are two extra PSUs: the original one feeds the board and disks, the other two feed the
cards and risers, all started together.

**Riser power comes from 6-pin PCIe straight off a PSU.** SATA to 6-pin adapters are rated
around 54 W and melt at 75 W, which is exactly the load a mining card puts on a riser. This is
the most common way these builds catch fire.

## Temperatures

| State | GPU temperature |
|---|---|
| Idle | 36–39 °C |
| LLM under load | 44–47 °C |
| Diffusion | 50 °C |
| Card limits | target 83 °C, max operating 93 °C, slowdown 95 °C, shutdown 98 °C |

There is a lot of headroom. Even under sustained load the cards stay under 50 °C on an open
frame with airflow. There is no VRAM temperature sensor on CMP (`Memory Current Temp: N/A`), so
GPU temperature is the only signal you get.

## BIOS settings that matter

| Setting | Value | Why |
|---|---|---|
| Secure Boot, OS Type | **Other OS** | otherwise `lockdown=integrity` blocks the unlock |
| Primary Display | **IGFX** | CMP has no video outputs, the console must live on the iGPU |
| PCIe x1 and x16 speed | Gen2 or Auto | stability with risers. Gen2 will not train anyway |
| Restore AC Power Loss | **Power On** | the server comes back by itself after a power cut |
| ErP Ready | Disabled | risers need standby power |
| CSM, Fast Boot | your call | not critical for Linux |

Above 4G Decoding does not exist on Z77, and we do not need it: BAR1 on CMP 70HX is **64 MiB**,
the full BAR set about 112 MB per card, roughly 340 MB for three. They fit below 4 GB with no
`BAR can't reserve` messages.

## What we would change

| Change | Why |
|---|---|
| Heatsinks or fans on the risers | 6-pin connectors get hot when a card sits at 150 W for hours |
| A clamp meter on the riser 12 V lines | you see an unbalanced PSU before something burns |
| i7-3770K | 8 threads instead of 4, the cheapest real upgrade for voice |
| 32 GB DDR3 | diffusion encoders in RAM, CPU-MoE, model caches |
| A larger SSD | 13 GB models are fine over x1, but 112 GB fills up fast |

## About moving the card to the x16 slot

We tried it deliberately. A card inserted **directly** into `PCIEX16_1` still came up as **x1**
(`LnkSta: Width x1`). The limitation is in the card's vBIOS, not the riser and not the slot, so
rearranging cards only changes cable length.

On other cards a x16 slot would at least speed up the first model load, 4 GB/s against
250 MB/s. On CMP 70HX we cannot have that either.
