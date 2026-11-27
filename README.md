# CMP 70HX in a home server: unlocking the compute lock and what it actually does

We bought three NVIDIA CMP 70HX cards as cheap VRAM for local inference. This is what we
learned: how the performance lock is removed, what runs on them, how fast, and where the
whole idea runs into a wall.

Every number below was measured on our own rig. Nothing is copied from a spec sheet.

---

## The short version

- The lock is an **instruction issue-rate cap, roughly 1/32**. It comes off by patching the
  open NVIDIA kernel module. No VBIOS flashing.
- After unlocking, fp16 math goes from **1.40 to 34.5 TFLOP/s** per card, about **24x**.
- LLM prefill gets **9x** faster, token generation **3.4x**, SDXL images about **20x**.
- The cards are 8 GB each with a **PCIe x1 Gen1 link (250 MB/s)**. Layer splitting over that
  link is cheap for LLMs and expensive for MoE.
- **30 SM and 3840 cores are an OTP mask.** You will not get 48 SM. Anyone selling you an
  unlock that promises more cores is selling nothing.

One more thing up front, because it cost us the most time: **of the seven TTS engines we
tried, only Silero v5 was good enough to leave in the pipeline.** Everything else either
sounded wrong to our ear or was too slow to be a conversation partner. Details in
[TTS](#tts-seven-engines-one-keeper).

| Metric | Locked | Unlocked |
|---|---:|---:|
| fp16 matmul, 4096³ | 1.40 TFLOP/s | **34.5 TFLOP/s** |
| Qwen3.5-9B prefill | 173 t/s | **1581 t/s** |
| Qwen3.5-9B generation | 15.0 t/s | **51.6 t/s** |
| SDXL 1024², 25 steps | 285 s | **14 s** (warm) |
| Voice agent, time to first audio | — | **537 ms** |

---

## The rig

| Part | Model |
|---|---|
| Motherboard | ASUS **P8Z77-V LX** (Z77, 2012), BIOS **2501** from 07/2014 |
| CPU | Intel **Core i5-3570**, 4 cores / 4 threads, 3.4 GHz |
| RAM | **16 GB DDR3**, about 15 GiB usable, the iGPU takes a slice |
| GPUs | 3 × **CMP 70HX**, GA104, 8 GB, PCI `10de:248a`, subsystem `10de:248a`, VBIOS `94.04.5D.00.07` |
| GPU connection | **USB x1 to x16 risers** in the **PCIe x1 slots**; the third card also sits on a riser |
| GPU power | **two additional power supplies** for three cards, started together through an add2psu relay, plus the main PSU for the system |
| Storage | SSD Kingston SA400 112 GB (system) and HDD HGST 466 GB (models) |
| OS | Ubuntu 24.04.5, kernel `6.8.0-151-generic` |
| Driver | NVIDIA **610.43.03 open**, built from the `.run`, modules signed with a local MOK key |
| Secure Boot | off. With it on, `lockdown=integrity` blocks GPU register access |

The 2012 board has no Above 4G Decoding, and that turns out not to matter: BAR1 on a CMP 70HX
is only **64 MiB**, the whole BAR set is about 112 MB per card. Three cards fit below 4 GB
without a single `BAR can't reserve` message.

### The PCIe situation

All three cards train at **x1 Gen1, 250 MB/s** each:

```
LnkCap: 2.5GT/s, Width x16      LnkSta: 2.5GT/s, Width x1
```

We tested this properly. A card placed **directly in the x16 slot** still comes up as **x1**.
The width limit lives in the card's vBIOS, not in the riser and not in the slot, so moving
cards around buys nothing. The only thing a x16 slot would speed up is the initial model
load, and that we cannot have.

---

## Repos we used

| Repo | What we took from it |
|---|---|
| [Yrun00/cmp70hx-linux-unlock](https://github.com/Yrun00/cmp70hx-linux-unlock) | the unlock itself: builds a patched `nvidia.ko` from the open driver, activates per card by BDF, verifies registers, rolls back |
| [Manglobite/inference-cmp70-tuning](https://github.com/Manglobite/inference-cmp70-tuning) | methodology and reference numbers for the issue-rate unlock on inference workloads |
| [nvlight/cmp70hx-unlock](https://github.com/nvlight/cmp70hx-unlock) | the explanation of what is actually locked (issue rate 1/32, OTP mask, 30 SM / 15 TPC), plus the useful negative result on Gen2 |
| [alphacep/awesome-russian-speech](https://github.com/alphacep/awesome-russian-speech) | catalog of Russian speech tools. We kept **ruaccent**, tested and dropped **runorm** |
| [ggml-org/llama.cpp](https://github.com/ggml-org/llama.cpp) | all LLM inference, CUDA 12.8 build, nightly b12648 |
| [comfyanonymous/ComfyUI](https://github.com/comfyanonymous/ComfyUI) + [city96/ComfyUI-GGUF](https://github.com/city96/ComfyUI-GGUF) | diffusion and image editing |
| [istupakov/onnx-asr](https://github.com/istupakov/onnx-asr) + [salute-developers/GigaAM](https://github.com/salute-developers/GigaAM) | Russian ASR, GigaAM v3 e2e CTC |
| [snakers4/silero-models](https://github.com/snakers4/silero-models) | TTS. The only engine that stayed |
| [rhasspy/piper](https://github.com/rhasspy/piper) | CPU TTS, MIT licensed |
| [zaakirio/kokoro-ru](https://huggingface.co/zaakirio/kokoro-ru) | Kokoro-82M ported to Russian |
| [Den4ikAI/ruaccent](https://github.com/Den4ikAI/ruaccent) | stress marks, «ё», homographs before synthesis |
| [QwenLM/Qwen3-TTS](https://github.com/QwenLM/Qwen3-TTS) | TTS 0.6B and 1.7B, Apache-2.0 |
| [Misha24-10/F5-TTS_RUSSIAN](https://huggingface.co/Misha24-10/F5-TTS_RUSSIAN) | voice cloning, Russian finetune of F5 |

---

## Unlocking

The source is authentic NVIDIA. `NVIDIA-kernel-module-source-610.43.03.tar.xz` from
download.nvidia.com hashes to `7e118923…fc1dc`, which is exactly what the installer expects.
No third-party miner binaries involved, which was the main thing we wanted to avoid.

Procedure in [docs/01-unlock.md](docs/01-unlock.md). In short:

1. Turn off Secure Boot. Otherwise the kernel enters lockdown and the installer cannot read
   GPU registers through `resource0`.
2. Install driver **610.43.03 open** from the `.run`, signing modules with your own MOK.
3. `configure` (compute only, no GFX/MME/PCIe) → `build` → `seal` → `install` → `apply`.
4. `systemctl enable cmp70hx-unlock.service`, and make sure nothing else touches the GPU
   before it runs.

Result on three cards: **34.5 TFLOP/s fp16** each, instead of 1.40.

---

## Benchmarks

Full tables and methodology in [docs/02-benchmarks.md](docs/02-benchmarks.md).

### Raw math

| Test | Locked | Unlocked |
|---|---:|---:|
| fp16 matmul 4096³ | 1.40 TFLOP/s | **34.5** |
| bf16 matmul | 1.40 | 37.8 |
| fp32 matmul | 0.37 | — |
| cudnn conv3×3, 320ch, 128² | — | 32.0 TFLOP/s |
| SM per card | 30 | 30, unchanged |

Spread across the three cards is 34.5 to 34.7, so they behave identically.

### LLM

llama.cpp b12648, Q4-class quants.

| Model | Cards | prefill | generation | Note |
|---|---:|---:|---:|---|
| Qwen3-8B, dense | 1 | 1400 t/s | **57 t/s** | TTFT 19–112 ms. Best for realtime |
| Qwen3.5-9B, hybrid GDN | 1 | 1581 t/s | 51.6 t/s | TTFT 570–900 ms because of hybrid layers |
| Qwen3-30B-A3B, MoE, plain attention | 2 | 155 t/s | **52 t/s** | 30B quality, 52 t/s, TTFT 84–112 ms cached |
| Qwen3.6-35B-A3B, MoE, hybrid | 2 | 1549–2133 t/s | 57.8 t/s | fast prefill, still 570 ms of TTFT |
| Qwen3.5-4B | 1 | 2703 t/s | 71.3 t/s | — |

The finding that shaped everything else: **hybrid models (Gated DeltaNet, the Qwen3.5/3.6/3.8
family) cost a flat ~570 ms per request in llama-server.** It does not depend on prompt
length. A 4-token prompt and a 433-token prompt both took 568 to 572 ms. A dense model of the
same size answered in 19 to 112 ms.

In a voice pipeline that is the difference between a real conversation and waiting.

VRAM fit, with about 7.8 GB usable per card:

| Model | Quant | Size | Cards |
|---|---|---:|---:|
| Qwen3-8B | Q4_K_M | 4.7 GB | 1 |
| Qwen3.5-9B | Q4_K_M | 5.3 GB | 1 |
| Qwen3-30B-A3B | Q3_K_S | 13.3 GB | 2 |
| Qwen3.6-35B-A3B | IQ3_XXS | 12.3 GB | 2 |
| Qwen3.8-27B, dense hybrid | Q4 | 17.7 GB | 3 |

### Diffusion

ComfyUI, single card.

| Task | Model | Time at 1024² |
|---|---|---:|
| SDXL, 25 steps | SDXL base 1.0 fp16 | 285 s locked, **14 s** unlocked |
| img2img, 24 steps, denoise 0.6 | Pony Diffusion V6 XL | **14 s** warm |
| Instruction-based edit | Qwen-Image-Edit-2511, Q2 plus fp8 encoder in RAM | **12.8 min** |

Two ComfyUI flags that people recommend and that made things worse here: `--fast` doubled the
time, `--use-split-cross-attention` made it 3.6 times slower. Default or
`--use-pytorch-cross-attention` is what works.

### ASR

GigaAM v3 e2e CTC through onnx-asr.

| Mode | 7.7 s of speech |
|---|---:|
| CPU, fp32 or int8 | 483 ms |
| **GPU, CUDA** | **22–25 ms** |
| CPU while the LLM is busy | 1.2–1.5 s |

Accuracy held up. Round-trip TTS to ASR gave WER close to zero on 17 samples. On a telephony
path (8 kHz plus G.711 µ-law) the word error rate did not get worse: 0.024 against 0.032 at
16 kHz. That was the good surprise of the project.

### TTS: seven engines, one keeper

This is where our expectations and reality disagreed most, so here is the blunt version.

**Only Silero v5 sounded good enough to keep.** We tried six others, listened to all of them
on the same phrase, and none of them earned a place in the pipeline.

| Engine | Voices | RTF | License | Verdict |
|---|---|---:|---|---|
| **Silero v5** | xenia, aidar, baya, eugene | **0.015** | CC BY-NC-SA | **kept.** Fast, natural, no artefacts |
| Kokoro-82M RU | masha, sveta, dima | 0.024–0.077 | openrail | fast, but the voice did not convince us |
| Piper | irina, denis, dmitri, ruslan | 0.13–0.28 | MIT | audibly robotic |
| TeraTTS | natasha, glados, girl_nice | 0.37–1.16 | — | slow and flat |
| Qwen3-TTS 0.6B | serena, aiden, vivian, ono_anna | 3.1–6.5 | Apache-2.0 | best timbre, 3 to 6 times slower than realtime |
| Qwen3-TTS 1.7B | same | 3.1–8.0 | Apache-2.0 | worse than 0.6B on time, no better on ear |
| F5-TTS Russian | cloning from reference | 0.6–0.9 | CC-BY-NC | clone was unstable between phrases |

RTF is synthesis time divided by audio length, measured on one 5 to 8 second phrase. Silero
and Kokoro ran on GPU, Piper and TeraTTS on CPU.

The uncomfortable part: Silero is **CC BY-NC-SA**, so it is fine for a demo and not fine for
a product. Kokoro is the only engine in the same speed class with a workable license, and we
did not like how it sounded. That decision is still open.

### Voice agent end to end

Pipeline: browser or Telegram WebView sends 16 kHz PCM over a WebSocket in 32 ms frames, then
VAD, GigaAM, the LLM, and Silero back out.

| Metric | Qwen3-8B | Qwen3.5-9B, hybrid | MoE 30B |
|---|---:|---:|---:|
| ASR | 90–130 ms | 90–130 ms | 90–130 ms |
| TTFT | 19–112 ms | 570–900 ms | 84–112 ms |
| **time to first audio** | **395–537 ms** | 1494 ms | ~600 ms |
| whole turn, 30 tokens | 615–900 ms | 1586 ms | 892–1643 ms |

Endpointing waits 380 ms of silence, or 700 ms when the recognised text does not end with
punctuation.

Concurrency, measured with real simultaneous turns:

| Setup | Concurrent | Throughput |
|---|---:|---:|
| 1 card, 4 slots | 4 | 2.27 turns/s |
| 2 cards, layer split, 8 slots | 8 | 2.37 turns/s |
| **2 separate instances, 8 slots** | 8 | **3.37 turns/s** |
| same, pushed harder | 12 | **4.08 turns/s** |

Two independent model processes beat one model split across two cards by about 42%, because
nothing has to cross the x1 link. At 12 concurrent conversations the CPU sat at 1.6 out of 4,
so the limit is the GPU, not the processor.

---

## Things we built ourselves

| What | What it gave |
|---|---|
| Compute-only unlock patch, no GFX, MME or PCIe experiments | 24x math, 9x prefill, 20x diffusion |
| **Dense model instead of hybrid for voice** | TTFT 570 ms to 19–112 ms |
| `/apply-template` plus `/completion` instead of `/v1/chat/completions` | 560 ms off TTFT. Rendering the chat template on a 4-core CPU is expensive |
| Text normaliser before TTS, `num2words` plus domain rules | 1 ms against 192–714 ms for runorm, and correct numbers |
| ASR on CUDA, with `LD_LIBRARY_PATH` pointing at the pip `nvidia-*` libs | 483 ms to 22 ms |
| ruaccent for stress and «ё» | correct «за́мок/замо́к», 11–156 ms |
| Two model instances instead of a layer split | 42% more throughput, lower latency |
| `--parallel N` instead of 1 | conversations stop queueing |
| Warming the LLM when the service starts | the first turn does not wait 25 to 150 s |
| `nvidia-smi -lgc 1545` | 300 ms off a cold TTFT |
| Turn id in audio frames, and resetting the muted-turn flag | fixed the "text arrived, audio did not" bug |

The normaliser is the one we would recommend to anyone running Russian TTS. Every off-the-shelf
option we tried either mangled numbers or cost a fifth of a second per phrase:

```
"Заказ №1423, сумма 2 500 ₽, доставка 18:00"
runorm:   «Заказ №тысяча четыреста двадцать три, сумма две пятьсот рублей»   (192–714 ms)
ours:     «Заказ номер один четыре два три, сумма две тысячи пятьсот рублей»   (0.1–1.1 ms)
```

Code is in [scripts/text_normalize.py](scripts/text_normalize.py).

---

## Dead ends

| Attempt | What happened |
|---|---|
| vLLM | no GGUF support at all. An AWQ 9B does not fit 8 GB because the bf16 `lm_head` alone is 1.9 GB over a 248k vocab. TP=2 over x1 hangs on CUDA graph capture |
| Inkling-2-Mini 26B | its loop architecture reuses the same layers, so there is nothing to split. `-sm row` is unsupported on CUDA. With `--cpu-moe` it loads and runs at 2.4 t/s with 68–132 s TTFT |
| Qwen-Image-Edit, 4-bit diffusers | `device_map` accepts a string only. Pre-quantised bnb weights end up on one card and OOM |
| Qwen-Image-Edit, full | only works as Q2 plus an fp8 encoder living in RAM. 12.8 minutes per image |
| Zonos, XTTS, Chatterbox, MOSS | each pins its own torch and numpy. In one environment they break each other with `torchvision::nms does not exist` |
| PCIe Gen2 | unreachable. The card reports Gen1 max, and nvlight closed the question experimentally too |
| 20B+ models at 4-bit | 11.6 GB of weights against 8 GB of VRAM, and ComfyUI cannot split one model across cards |
| Training our own TTS | postponed. We have no recordings, and you need about an hour of clean speech from one speaker |

---

## Where it hurts, and what helps

Full list in [docs/03-optimization.md](docs/03-optimization.md). Ordered by how much it matters.

**PCIe x1 Gen1 only hurts cold paths.** Model load: 5.3 GB takes about 20 s, 13.3 GB about
100 s. Layer split costs 3% for a dense LLM but destroys MoE prefill, because experts end up
on the far card. Anything that streams weights over the bus per step is a non-starter.

**8 GB per card is the hard ceiling.** 20B+ at 4-bit does not fit, and there is no split in
ComfyUI. The layout that worked: LLM on two cards, ASR plus TTS plus emotion on the third.

**The 4-core CPU is the real limit for interactive work.** Two parallel voice pipelines lose
about 20%. With a MoE occupying both cards, CPU ASR degrades from 0.5 s to 6.9 s. An i7-3770K
costs very little on LGA1155 and buys you 8 threads.

**Software wins are bigger than hardware wins.** Prefix cache took TTFT from 570 ms to 84–112 ms
on follow-up turns. Dense instead of hybrid saved 500 ms. `/apply-template` saved another 560 ms.
None of that needed new hardware.

What will not help, however tempting: putting the card in the x16 slot, chasing Gen2, vLLM,
splitting diffusion models, or FSDP-style parallelism.

---

## Buy or skip

Buy if you want cheap VRAM for quantised LLMs up to 30B, SDXL-class diffusion and speech, and
you are comfortable building a kernel module and turning Secure Boot off.

Skip if you need 20 GB or more of VRAM, FP8, Gen4, working support, or plan to train anything.
30 SM and a 250 MB/s bus make training pointless.

After the unlock these cards land around RTX 3070 territory for fp16 math: 30 SM against 48,
but 608 GB/s. At used mining card prices that is a good deal for inference and a bad deal for
anything else.

---

## Check whether a card is unlocked

```bash
python3 scripts/check_unlock.py
```

`~1.4 TFLOP/s` means still locked, `~34` means unlocked.

---

## Repo layout

```
README.md              this file
README.ru.md           Russian version
docs/01-unlock.md      unlock procedure, verification, rollback, pitfalls
docs/02-benchmarks.md  all measurements and methodology
docs/03-optimization.md bottlenecks and speed-up techniques
docs/04-hardware.md    the rig: board, power, risers, cooling
docs/05-gotchas.md     problems and how we fixed them
scripts/               text normaliser, telephony ASR bench, unlock check
results/               raw measurement logs
```

Russian copies of the docs sit alongside as `*.ru.md`.

## License

Code in `scripts/` is MIT. The text and tables are CC BY 4.0, link back if you reuse them.

Unlocking modifies a kernel driver. The VBIOS is not flashed and rollback works, but nobody
guarantees anything. Secure Boot has to be off. Your hardware, your risk.

We are not affiliated with NVIDIA. CMP 70HX is discontinued hardware from the secondary
market, and some units ship with compute throttled, which is precisely what this removes.
