# All measurements and how we took them

Rig: 3 × CMP 70HX 8 GB on x1 Gen1 risers, i5-3570 (4C/4T), 16 GB DDR3, Ubuntu 24.04,
driver 610.43.03 open, compute-only unlock on all three cards.

Numbers are medians of real runs on this hardware. Where it says warm, the model is already in
VRAM and the caches are hot.

## 1. Raw math

torch 2.11.0+cu128, 4096³ matrices, 15 iterations after 5 warmup runs.

| Test | Locked | Unlocked |
|---|---:|---:|
| fp16 matmul | 1.40 TFLOP/s | **34.52 / 34.60 / 34.53** |
| bf16 matmul | 1.40 | 37.75 |
| fp32 matmul | 0.37 | — |
| cudnn conv3×3, 320ch, 128² | — | 32.0 TFLOP/s |
| SM per card | 30 | 30 |

Spread between cards is 0.08 TFLOP/s, so they are effectively identical.

## 2. LLM, llama.cpp b12648 with CUDA 12.8

### Qwen3.5-9B Q4_K_M (5.28 GiB), one card

| Test | Locked | Unlocked |
|---|---:|---:|
| pp512 | 173.3 | **1580.8** |
| pp2048 | 171.6 | — |
| pp4096 | 168.7 | **1547.0** |
| pp8192 | 163.1 | — |
| tg128 | 15.01 | **51.55** |
| tg128 at depth 4096 | 14.82 | — |
| peak power | 80.8 W | 146.9 W |

### Qwen3.5-4B Q4_0 (2.40 GiB)

| Test | Locked | Unlocked |
|---|---:|---:|
| pp512 | 313.8 | **2703.5** |
| tg128 | 34.54 | **71.25** |

### MoE Qwen3.6-35B-A3B IQ3_XXS (12.29 GiB), two cards, hybrid GDN

```
-dev CUDA0,CUDA1 -sm layer -ts 1/1 -ngl 99
pp512   1549 t/s
pp2048  2066 t/s
pp4096  2133 t/s
tg128   57.8 t/s
VRAM    6878 + 6750 MiB at ctx 32768, 6636 + 6508 at ctx 8192
```

### MoE Qwen3-30B-A3B Q3_K_S (13.29 GiB), two cards, plain attention

```
-dev CUDA0,CUDA2 -ts 0.9,1.1 -c 8192 -fa on -ctk q8_0 -ctv q8_0
load          147 s
prefill       155 t/s (129 tokens in 831 ms)
generation    52 t/s (19.1 ms per token)
TTFT turn 1   1090 ms, cold prefill of the system prompt
TTFT after    84-112 ms, prefix cache
VRAM          7668 + 7118 MiB
```

The `-ts 0.9,1.1` split is not cosmetic. Card 0 already holds about 1.3 GB of torch context
from the voice service, so an even split runs out of memory during KV allocation.

### Context ceiling, one card, 8 GB

| Model | ctx | VRAM |
|---|---:|---:|
| Qwen3.5-9B Q4_K_M, KV q8_0 | 32K | 5829 MiB |
| | 64K | 6533 MiB |
| | 96K | 7237 MiB |
| | 128K | OOM |

## 3. Diffusion, ComfyUI on card 2

### SDXL base 1.0 fp16, 1024², 25 steps

| | Locked | Unlocked |
|---|---:|---:|
| cold, including the 6.9 GB load | 285.4 / 290.6 s | 58.2 / 60.1 s |
| warm | about 245 s (estimate) | **14.0–18.0 s** |
| 512² warm | — | 5.3–6.0 s |
| peak VRAM | 7583 MiB | 5154–7060 MiB |
| peak power / temp | 72 W / 40 °C | 160–171 W / 50 °C |

The gap between 5x and 17x is the fixed cost of loading 6.9 GB over a 250 MB/s bus. About 45
seconds of every cold run is the model arriving from disk.

### ComfyUI flags, 1024², 25 steps, cold start

| Variant | Time |
|---|---:|
| default | **54.1 s** |
| `--use-pytorch-cross-attention` | **53.1 s** |
| `--fast` | 105.2 s |
| `--use-split-cross-attention` | 191.3 s |

### img2img, Pony Diffusion V6 XL, 1024², 24 steps, denoise 0.6

| Run | Time |
|---|---:|
| first, model load included | 49.3 s |
| second | 22.1 s |
| third | **14.0 s** |

### Instruction-based edit, Qwen-Image-Edit-2511

The only configuration that worked: unet **Q2_K GGUF 7.74 GB**, text encoder **fp8 9.38 GB kept
in RAM** (`--lowvram`), VAE 0.25 GB.

```
1024x1024, 20 steps, cfg 2.5 -> 767 s (12.8 minutes)
```

### Parallel generation

Two independent ComfyUI instances, one per card, 1024² / 25 steps: 19.0 s and 22.0 s, so about
5.5 images per minute against 4.3 on a single card. The 4-core CPU eats about 20%.

## 4. ASR, GigaAM v3 e2e CTC via onnx-asr

| Mode | 7.7 s of speech | RTF |
|---|---:|---:|
| CPU fp32 | 483 ms | 0.063 |
| CPU int8 | 483 ms | 0.063 |
| **GPU, CUDA** | **22–25 ms** | 0.003 |
| CPU while the LLM runs | 1.2–1.5 s | 0.18 |
| CPU while a MoE owns both cards | 6.9 s | 0.9 |

Accuracy. Round-trip TTS to ASR gave WER near zero across 17 samples, with punctuation and
normalisation intact.

Telephony path, 8 kHz plus G.711 µ-law, 12 phrases in two voices:

| Path | WER | WER excluding numerals |
|---|---:|---:|
| 16 kHz, microphone | 0.075 | 0.032 |
| **8 kHz µ-law, telephone** | 0.067 | **0.024** |
| 8 kHz µ-law plus 25 dB noise | 0.067 | 0.024 |

The remaining "error" is a metric artefact. GigaAM writes «№ 1423» where the reference has
«номер четырнадцать двадцать три». That is formatting, not misrecognition.

## 5. TTS

| Engine | Voices | RTF | First chunk | License |
|---|---|---:|---:|---|
| Silero v5 | xenia, aidar, baya, eugene | **0.015** | ~100 ms | CC BY-NC-SA, non-commercial |
| Kokoro-82M RU | masha, sveta, dima | **0.024–0.077** | — | openrail |
| Piper | irina, denis, dmitri, ruslan | 0.13–0.28 | 190 ms | MIT |
| TeraTTS | natasha, glados, girl_nice | 0.37–1.16 | — | — |
| Qwen3-TTS 0.6B | serena, aiden, vivian, ono_anna | 3.1–6.5 | — | Apache-2.0 |
| Qwen3-TTS 1.7B | same voices | 3.1–8.0 | — | Apache-2.0 |
| F5-TTS Russian | cloning from a reference | ~0.6–0.9 | — | CC-BY-NC |

RTF is synthesis time divided by audio length on one 5 to 8 second phrase. Silero and Kokoro
ran on GPU, Piper and TeraTTS on CPU. Through the whole service, including text normalisation
and HTTP, Silero measured 0.12–0.15 and Kokoro 0.077–0.095.

Only Silero v5 was good enough to keep in the pipeline. See the verdict table in the main
README for why the others were dropped.

## 6. Voice agent, end to end

Browser or Telegram WebView sends 16 kHz PCM in 32 ms frames over a WebSocket, then VAD,
GigaAM, the LLM, and TTS back out.

| Metric | Qwen3-8B | Qwen3.5-9B hybrid | MoE 30B |
|---|---:|---:|---:|
| ASR | 90–130 ms | 90–130 ms | 90–130 ms |
| TTFT | 19–112 ms | 570–900 ms | 84–112 ms |
| **time to first audio** | **395–537 ms** | 1494 ms | ~600 ms |
| whole reply, 30 tokens | 615–900 ms | 1586 ms | 892–1643 ms |

Endpointing: 380 ms of silence, or 700 ms when the recognised text does not end with
punctuation. The longer window stopped us from cutting people off mid-sentence.

### Concurrency, real simultaneous turns

| Setup | Concurrent | Time to first audio | Throughput |
|---|---:|---:|---:|
| 1 card, 4 slots | 4 | 1.15 s | 2.27 turns/s |
| 2 cards, layer split, 8 slots | 8 | 2.10 s | 2.37 turns/s |
| **2 instances, 8 slots** | 8 | 1.3–1.8 s | **3.37 turns/s** |
| 2 instances, 8 slots | 12 | 1.2–2.1 s | **4.08 turns/s** |

At 12 concurrent conversations the CPU load average was 1.6 of 4, so the GPU is the limit here.

### Emotion classification

hubert-large fine-tuned on DUSHA, 20 real labelled recordings: top-1 accuracy **70%**, latency
**132 ms**. Recall on "angry" was 2 of 4, meaning the model under-reports irritation. For an
escalation trigger you would want to calibrate the threshold on your own recordings rather
than use the argmax.

## 7. Load times over x1

| What | Time |
|---|---:|
| 5.3 GB model, 9B Q4 | about 20 s |
| 6.9 GB model, SDXL fp16 | about 45 s |
| 13.3 GB model, MoE 30B | about 100 s, 147 s including initialisation |

## Methodology

- LLM throughput: `llama-bench` with `pp512/2048/4096/8192` and `tg128`, three repetitions.
  TTFT was read from the server's `prompt eval time` line and cross-checked against SSE
  first-token timing from a client.
- Matmul: torch, 15 iterations after warmup, with `torch.cuda.synchronize(dev)` on the right
  device. Without that sync you get fantasy numbers in the thousands of TFLOP/s.
- Diffusion: ComfyUI API with a fixed seed, and a different seed for each new run. ComfyUI
  caches identical jobs, so repeating a prompt without changing the seed measures the cache,
  not the card.
- ASR: onnx-asr, the same wav through each provider. WER counted over words after
  normalisation.
- TTS: one phrase per engine, RTF as synthesis time over audio duration.
- Power and temperature: `nvidia-smi --query-gpu` sampled once a second in the background,
  reporting the peak of each run.
