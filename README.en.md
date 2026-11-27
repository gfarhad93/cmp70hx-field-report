# NVIDIA CMP 70HX in a home server: unlock and real-world benchmarks

Field report: what a mining **CMP 70HX** (GA104, 8 GB) actually is, how its software
performance lock is removed, which models run on it and how fast. Every number is measured
on three cards — not copied from spec sheets.

> The cards were bought as cheap VRAM for local inference. Below is an honest breakdown:
> where they shine, where they are useless, and what scaling runs into.

---

## TL;DR

| Metric | Locked | Unlocked | × |
|---|---:|---:|---:|
| fp16 matmul (4096³) | 1.40 TFLOP/s | **34.5 TFLOP/s** | **24.6** |
| Qwen3.5-9B prefill | 173 t/s | **1581 t/s** | 9.1 |
| Qwen3.5-9B generation | 15.0 t/s | **51.6 t/s** | 3.4 |
| SDXL 1024², 25 steps | 285 s | **14 s** (warm) | ~20 |
| Voice agent: time to first audio | — | **537 ms** | — |
| MoE Qwen3-30B-A3B (2 cards) | — | 155 t/s prefill, 52 t/s gen | — |

**The lock is an instruction-issue-rate cap** (≈1/32), removed by patching the open NVIDIA
kernel module. The hardware does not change: 30 SM / 3840 cores, 8 GB, ~608 GB/s. You will
never get 48 SM — that is an OTP mask, not software.

---

## Test rig

| Part | Model |
|---|---|
| **Motherboard** | ASUS **P8Z77-V LX** (Z77, 2012), BIOS **2501** (07/2014) |
| **CPU** | Intel **Core i5-3570**, 4C/4T, 3.4 GHz |
| **RAM** | **16 GB DDR3** (~15 GiB usable, iGPU takes a slice) |
| **GPUs** | 3 × **CMP 70HX** — GA104, 8 GB, PCI `10de:248a`, subsystem `10de:248a`, VBIOS `94.04.5D.00.07` |
| **GPU connection** | **USB x1→x16 risers** plugged into **PCIe x1 slots**; the third card also via riser |
| **GPU power** | **two additional PSUs** for three cards, start-synced (add2psu relay) + main PSU for the system |
| **Storage** | SSD Kingston SA400 112 GB (system) + HDD HGST 466 GB (models) |
| **OS** | Ubuntu 24.04.5, kernel `6.8.0-151-generic` |
| **Driver** | NVIDIA **610.43.03 (open)** built from `.run`, modules signed with a local MOK |
| **Secure Boot** | disabled (otherwise `lockdown=integrity` blocks GPU register access) |

### PCIe reality

All three cards run at **x1 Gen1 = 250 MB/s** each:

```
LnkCap: 2.5GT/s, Width x16      LnkSta: 2.5GT/s, Width x1
```

We verified separately: a card inserted **directly** into the x16 slot still negotiates
**x1** — link width is limited by the card's own vBIOS, not by the riser or the board.
Moving cards between slots is pointless.

The 2012 board has **no Above 4G Decoding**, which is fine: CMP 70HX has a tiny **64 MiB BAR1**
(mining-card trait), total ~112 MB of BAR space per card. Three cards need ~340 MB below 4 GB.

---

## Repositories used

| Repository | What we took |
|---|---|
| [Yrun00/cmp70hx-linux-unlock](https://github.com/Yrun00/cmp70hx-linux-unlock) | **the unlock tool**: builds a patched `nvidia.ko` from the open driver, per-BDF activation, register verification, rollback |
| [Manglobite/inference-cmp70-tuning](https://github.com/Manglobite/inference-cmp70-tuning) | methodology and reference numbers for issue-rate unlock on inference |
| [nvlight/cmp70hx-unlock](https://github.com/nvlight/cmp70hx-unlock) | the technical explanation (issue-rate 1/32, OTP mask, 30 SM / 15 TPC) and the **negative result**: Gen2 is unreachable |
| [alphacep/awesome-russian-speech](https://github.com/alphacep/awesome-russian-speech) | Russian speech tooling catalog: took **ruaccent**, rejected **runorm**, found eval datasets |
| [ggml-org/llama.cpp](https://github.com/ggml-org/llama.cpp) | all LLM inference (CUDA 12.8 build, nightly b12648) |
| [comfyanonymous/ComfyUI](https://github.com/comfyanonymous/ComfyUI) + [city96/ComfyUI-GGUF](https://github.com/city96/ComfyUI-GGUF) | diffusion and image editing |
| [istupakov/onnx-asr](https://github.com/istupakov/onnx-asr) + [salute-developers/GigaAM](https://github.com/salute-developers/GigaAM) | Russian ASR (GigaAM v3 e2e CTC) |
| [snakers4/silero-models](https://github.com/snakers4/silero-models) | fast Russian TTS |
| [rhasspy/piper](https://github.com/rhasspy/piper) | CPU TTS (MIT) |
| [zaakirio/kokoro-ru](https://huggingface.co/zaakirio/kokoro-ru) | **Kokoro-82M with Russian** — faster than Silero, openrail license |
| [Den4ikAI/ruaccent](https://github.com/Den4ikAI/ruaccent) | stress marks, «ё», homographs before synthesis |
| [QwenLM/Qwen3-TTS](https://github.com/QwenLM/Qwen3-TTS) | TTS 0.6B/1.7B (Apache-2.0, best quality, slow) |
| [Misha24-10/F5-TTS_RUSSIAN](https://huggingface.co/Misha24-10/F5-TTS_RUSSIAN) | voice cloning (Russian F5 finetune) |

---

## Unlock: result and cost

Upstream source is **authentic NVIDIA**: `NVIDIA-kernel-module-source-610.43.03.tar.xz` from
download.nvidia.com has sha256 `7e118923…fc1dc` — exactly what the installer expects. No
third-party miner binaries required.

Steps ([docs/01-unlock.md](docs/01-unlock.md)):

1. Disable **Secure Boot** (otherwise `lockdown=integrity` denies userspace access to
   `resource0` and the installer fails at verification).
2. Install **610.43.03 open** from `.run`, signing modules with your own MOK.
3. `cmp70hx.py configure --cards <bdf,…> --gfx ""` → `build` → `seal` → `install` → `apply`.
4. `systemctl enable cmp70hx-unlock.service`.

Result on three cards: **34.5 TFLOP/s fp16** each instead of 1.40.

---

## Benchmarks

Full tables and methodology: [docs/02-benchmarks.md](docs/02-benchmarks.md).

### Math

| Test | Locked | Unlocked |
|---|---:|---:|
| fp16 matmul 4096³ | 1.40 TFLOP/s | **34.5** |
| bf16 matmul | 1.40 | 37.8 |
| cudnn conv3×3 | — | 32.0 TFLOP/s |
| SM per card | 30 | 30 (unchanged) |

### LLM (llama.cpp, Q4-class quantisation)

| Model | Cards | prefill | generation | Note |
|---|---:|---:|---:|---|
| Qwen3-8B (dense) | 1 | 1400 t/s | **57 t/s** | TTFT **19–112 ms** — best for realtime |
| Qwen3.5-9B (hybrid GDN) | 1 | 1581 t/s | 51.6 t/s | TTFT **570–900 ms** due to hybrid layers |
| Qwen3-30B-A3B (MoE, plain attention) | 2 | 155 t/s | **52 t/s** | TTFT 84–112 ms cached, 30B quality |
| Qwen3.6-35B-A3B (MoE, hybrid) | 2 | 1549–2133 t/s | 57.8 t/s | fast prefill, +570 ms TTFT |
| Qwen3.5-4B | 1 | 2703 t/s | 71.3 t/s | — |

Key finding: **hybrid models (Gated DeltaNet — Qwen3.5/3.6/3.8) pay a fixed ~570 ms penalty
per request in llama-server**, independent of prompt length. A dense model of the same size
gives 19–112 ms. That decides realtime voice.

VRAM fit (~7.8 GB usable per card):

| Model | Quant | Size | Cards |
|---|---|---:|---:|
| Qwen3-8B | Q4_K_M | 4.7 GB | 1 |
| Qwen3.5-9B | Q4_K_M | 5.3 GB | 1 |
| Qwen3-30B-A3B | Q3_K_S | 13.3 GB | 2 |
| Qwen3.6-35B-A3B | IQ3_XXS | 12.3 GB | 2 |
| Qwen3.8-27B (dense, hybrid) | Q4 | 17.7 GB | 3 |

### Diffusion (ComfyUI)

| Task | Model | Time @1024² |
|---|---|---:|
| SDXL, 25 steps | SDXL base 1.0 fp16 | **285 s** locked → **14 s** unlocked |
| img2img, 24 steps, denoise 0.6 | Pony Diffusion V6 XL | **14 s** warm |
| Instruction editing | Qwen-Image-Edit-2511 (Q2 + fp8 encoder in RAM) | **12.8 min** |

Settings that **hurt** on this card: `--fast` (2× slower), `--use-split-cross-attention`
(3.6× slower). Default or `--use-pytorch-cross-attention` is best.

### ASR — GigaAM v3 e2e CTC

| Mode | 7.7 s of speech |
|---|---:|
| CPU fp32/int8 | 483 ms |
| **GPU (CUDA)** | **22–25 ms** |
| CPU while LLM is busy | 1.2–1.5 s |

Round-trip TTS→ASR: **WER ≈ 0** on 17 samples. Telephony path (8 kHz + G.711 µ-law):
WER did not increase (0.024 vs 0.032 at 16 kHz).

### TTS — one phrase, 5–8 s of audio

| Engine | Voices | RTF | License |
|---|---|---:|---|
| **Silero v5** | xenia/aidar/baya/eugene | **0.015** | ✗ CC BY-NC-SA |
| **Kokoro-82M RU** | masha/sveta/dima | **0.024–0.077** | openrail |
| **Piper** | irina/denis/dmitri/ruslan | 0.13–0.28 | ✓ MIT |
| TeraTTS | natasha/glados/girl_nice | 0.37–1.16 | — |
| Qwen3-TTS 0.6B / 1.7B | serena/aiden/vivian/ono_anna | 3.1–8.0 | ✓ Apache-2.0 |
| F5-TTS Russian | cloning from reference | ~0.6–0.9 | ✗ CC-BY-NC |

### Voice agent end-to-end

| Metric | Value |
|---|---:|
| ASR | 90–130 ms |
| TTFT (Qwen3-8B) | 19–112 ms |
| first TTS chunk | ~60–100 ms |
| **time to first audio** | **395–537 ms** |
| whole turn | 615–900 ms |

Concurrency (real simultaneous turns):

| Setup | Concurrent | Throughput |
|---|---:|---:|
| 1 card, 4 slots | 4 | 2.27 turns/s |
| 2 cards, layer split, 8 slots | 8 | 2.37 turns/s |
| **2 independent instances, 8 slots** | 8 | **3.37 turns/s** |
| same | 12 | **4.08 turns/s** |

---

## Our own solutions and what they gave

| Solution | Effect |
|---|---|
| Open-driver patch, compute-only (no GFX/MME/PCIe) | ×24 math, ×9 prefill, ×20 diffusion |
| **Dense model instead of hybrid** for voice | TTFT 570 → **19–112 ms** |
| `/apply-template` + `/completion` instead of `/v1/chat/completions` | **−560 ms** TTFT |
| Custom text normaliser before TTS (`num2words` + domain rules) | **1 ms** vs 192–714 ms for runorm, and correct numbers («2 500 ₽» → «two thousand five hundred rubles») |
| ASR on CUDA + `LD_LIBRARY_PATH` to pip `nvidia-*` libs | 483 → **22 ms** |
| ruaccent (stress/ё) before synthesis | correct «за́мок/замо́к», 11–156 ms |
| Kokoro-82M RU instead of Silero | same speed class, commercially usable license |
| Warming the LLM at service start | first user turn doesn't wait 25–150 s |
| Two model instances instead of layer split | +42% throughput, lower latency |
| `--parallel N` instead of 1 | concurrent conversations without queuing |
| `nvidia-smi -lgc 1545` | −300 ms cold TTFT |
| Turn id in audio frames + reset of the muted-turn flag | fixed "text arrived, audio didn't" |

---

## What did not work

| Attempt | Result |
|---|---|
| **vLLM** | no GGUF support; AWQ-9B doesn't fit 8 GB (bf16 lm_head 1.9 GB over a 248k vocab); TP=2 over x1 hangs at CUDA graph capture |
| **Inkling-2-Mini 26B** (loop architecture) | cannot be layer-split (same layers reused), `-sm row` unsupported on CUDA; with `--cpu-moe` it loads but 2.4 t/s and 68–132 s TTFT |
| **Qwen-Image-Edit 4-bit (diffusers)** | `device_map` only accepts a string; pre-quantized bnb puts everything on one card → OOM |
| **Qwen-Image-Edit full** | works only as Q2 (7.74 GB) + fp8 encoder in RAM: **12.8 min per image** |
| **Zonos / XTTS / Chatterbox / MOSS** | each pins its own torch/numpy, they break each other in one venv |
| **PCIe Gen2** | unreachable: the card itself reports Gen1 max |
| **Silero for production** | CC BY-NC-SA forbids commercial use |
| Training our own TTS | postponed: no recordings (needs ~1 h of clean speech); Kokoro-82M is the only fast one that trains on 8 GB |

---

## Where the bottlenecks are

1. **PCIe x1 Gen1 (250 MB/s)** — only hurts cold operations: model load (5.3 GB ≈ 20 s,
   13.3 GB ≈ 100 s), layer-split (−3% for LLM, 9× worse prefill for MoE), and any
   RAM↔VRAM streaming. Cannot be fixed on CMP: the card forces x1.
2. **8 GB VRAM** — 20B+ models at 4-bit (11.6 GB) don't fit, and ComfyUI cannot layer-split.
3. **CPU (4 cores)** — two parallel voice pipelines lose ~20%; CPU ASR degrades 0.5 → 6.9 s
   when a MoE occupies both cards. An i7-3770K is the cheapest upgrade.
4. **Software**: prefix cache (570 → 84–112 ms TTFT), dense models, `/apply-template`,
   `-fa on` + `-ctk/-ctv q8_0`, pre-warmed LLM.

Details and the upgrade ordering: [docs/03-optimization.md](docs/03-optimization.md).

---

## Should you buy CMP 70HX

**Yes** if you need cheap VRAM for local inference (8 GB × N), you are comfortable building
a kernel module by hand and disabling Secure Boot, and your workload is LLMs up to 30B in
quantised form, SDXL-class diffusion, ASR/TTS.

**No** if you need out-of-the-box support and warranty, Ada-class features (FP8), 20 GB+ VRAM,
Gen4/Gen5 PCIe, or if you plan to train models — 30 SM and an x1 bus make that pointless.

Price/performance is excellent specifically as "a lot of VRAM for inference": after unlock
it is roughly RTX 3070-class fp16 math (30 SM vs 48, but 608 GB/s) at used-mining-card money.

---

## Quick unlock check

```bash
python3 scripts/check_unlock.py
```

`~1.4 TFLOP/s` — still locked; `~34` — unlocked.

```bash
python3 -c "
import torch,time
a=torch.randn(4096,4096,device='cuda:0',dtype=torch.float16)
b=torch.randn(4096,4096,device='cuda:0',dtype=torch.float16)
[a@b for _ in range(5)]; torch.cuda.synchronize(0); t=time.time()
[a@b for _ in range(15)]; torch.cuda.synchronize(0)
print(2*4096**3/((time.time()-t)/15)/1e12, 'TFLOP/s')"
```

---

## Repository layout

```
README.md              this report (RU)
README.en.md           English version
docs/01-unlock.md      unlock: procedure, verification, rollback, pitfalls
docs/02-benchmarks.md  all measurements and methodology
docs/03-optimization.md bottlenecks and speed-up techniques
docs/04-hardware.md    the rig: board, power, risers, cooling
docs/05-gotchas.md     problems and fixes (Secure Boot, nouveau, service ordering)
scripts/               our tools: text normaliser, ASR bench, unlock check
results/               raw measurement logs
```

## License and disclaimer

Code in `scripts/` is MIT. Text and tables are CC BY 4.0 — a link back is required.

Unlocking is a **kernel driver modification**. The VBIOS is not flashed and rollback is
possible, but there are no guarantees. Secure Boot must be disabled. Do it at your own risk.

Not affiliated with NVIDIA. CMP 70HX is discontinued hardware sold on the secondary market;
some units ship with compute throttled — which is exactly what we remove.
