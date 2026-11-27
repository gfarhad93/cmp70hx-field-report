# Optimisation: where it hurts and what actually helps

Everything below was measured on this rig. Ordered by how much it moved the needle.

## 1. Pick a dense model, not a hybrid one

The single biggest finding. Hybrid models with Gated DeltaNet layers (the Qwen3.5, 3.6 and 3.8
families) pay a **flat ~570 ms per request** in llama-server, regardless of prompt length:

| Model | Prompt | TTFT |
|---|---|---:|
| Qwen3.5-9B, hybrid | 4 tokens | 568 ms |
| Qwen3.5-9B, hybrid | 433 tokens | 572 ms |
| **Qwen3-8B, dense** | 27 tokens | **108 ms** |
| **Qwen3-8B, dense** | 345 tokens | **258 ms** |

In the pipeline this took time-to-first-audio from 1494 ms to **537 ms**.

So for voice: Qwen3-8B, or the MoE Qwen3-30B-A3B which also uses plain attention. Keep the
hybrid models for text channels where nobody is waiting on the first token.

## 2. `/apply-template` plus `/completion`, not `/v1/chat/completions`

Rendering the chat template inside llama-server costs **560 ms per request** on a 4-core CPU.
The `/apply-template` endpoint is cached and takes 2 to 30 ms, and `/completion` has no
template work at all.

```python
prompt = POST /apply-template {"messages": [...], "chat_template_kwargs": {"enable_thinking": False}}
POST /completion {"prompt": prompt, "stream": true, "cache_prompt": true, ...}
```

That is half of the TTFT on a dense model.

## 3. Prefix cache, and stable prompts

- `--parallel N` sized to the number of simultaneous conversations. With `--parallel 1`, three
  concurrent requests came back in 979, 1523 and 1934 ms instead of 1.3 to 1.5 s each.
- `cache_prompt: true` with an unchanged system prompt: follow-up turns answer in 84 to 112 ms
  instead of 1090 ms.
- Trimming history from 12 messages to 6 saves about 140 prompt tokens. On a MoE with slow
  prefill (155 t/s) that is visible.

## 4. Two model instances beat one model split across cards

| Approach | Throughput | First audio at 8 concurrent |
|---|---:|---:|
| Layer split, `-sm layer -ts 1,1` | 2.37 turns/s | 2.10 s |
| **Two processes, one per card** | **3.37 turns/s** | 1.3–1.8 s |

The reason is the link. Activations crossing a layer boundary are small for one token, but with
batching and MoE routing the traffic adds up. Two processes never touch the link between cards.

Implementation: two `llama-server` instances on different ports, round-robin at the application
level.

## 5. ASR has to run on the GPU, and you have to verify it does

`onnxruntime-gpu` falls back to CPU **silently** when `LD_LIBRARY_PATH` does not include the
libraries shipped in the pip `nvidia-*` packages:

```
Failed to load library libonnxruntime_providers_cuda.so:
libcublasLt.so.12: cannot open shared object file
```

The unit needs:

```ini
Environment=LD_LIBRARY_PATH=/path/venv/lib/python3.12/site-packages/nvidia/cublas/lib:…/nvidia/cudnn/lib:…/nvidia/cuda_runtime/lib
```

Effect: **483 ms to 22 ms** on 7.7 seconds of speech. Also mind the version pairing:
onnxruntime-gpu 1.32 wants CUDA 13, 1.22 wants CUDA 12.

## 6. Normalise the text yourself

`runorm`, the obvious choice, costs **192 to 714 ms per phrase** on our CPU and gets numbers
wrong. A small normaliser built on `num2words` plus domain rules runs in **0.1 to 1.1 ms** and
produces what we actually want:

| Input | runorm | ours |
|---|---|---|
| «2 500 ₽» | «две пятьсот рублей» | «две тысячи пятьсот рублей» |
| «12 990 рублей» | «двенадцать девятьсот девяносто» | «двенадцать тысяч девятьсот девяносто» |
| «+7 912 345-67-89» | «плюс семь девятьсот двенадцать…» | digits, one by one |
| «№ 42-Б» | «три сорок два б» | «номер сорок два бэ» |

Script: [scripts/text_normalize.py](../scripts/text_normalize.py). Add ruaccent for stress and
«ё» before synthesis. It costs 11 to 156 ms and fixes «замо́к» against «за́мок».

## 7. TTS speed is an architectural property, not a tuning knob

| Engine | RTF | Why |
|---|---:|---|
| Silero v5, Kokoro-82M | 0.015–0.077 | about 100M parameters, VITS-like |
| Piper | 0.13–0.28 | CPU, ONNX |
| Qwen3-TTS 0.6B | 3.1–6.5 | autoregressive with a 12 Hz tokenizer |
| Qwen3-TTS 1.7B | 3.1–8.0 | same, larger |

For realtime you need RTF below 0.3. Qwen3-TTS will not get there without flash-attn and a
faster CPU, so its honest use is pre-generating fixed phrases: greetings, confirmations,
templates. In our listening tests it was also the only engine whose timbre we liked, which
makes the licensing question awkward, since Silero is non-commercial and Kokoro did not
convince us.

## 8. ComfyUI: not every recommended flag helps

| Flag | 1024², 25 steps |
|---|---:|
| default | 54.1 s |
| `--use-pytorch-cross-attention` | 53.1 s |
| `--fast` | **105.2 s** |
| `--use-split-cross-attention` | **191.3 s** |

Also: ComfyUI caches identical jobs. Change the seed between runs, or you will measure the
cache and conclude the card got ten times faster.

## 9. Small things that add up to hundreds of milliseconds

| Trick | Effect |
|---|---|
| `nvidia-smi -lgc 1545` | about 300 ms off a cold TTFT, lost on reboot |
| Warm the LLM when the service starts | first turn does not wait 25 to 150 s |
| `-fa on` with `-ctk/-ctv q8_0` | half the VRAM for context, no speed loss |
| KV cache at q4_0 | another 50% of context memory, at some quality cost |
| Endpointing at 380 ms, 700 ms mid-sentence | fewer false cut-offs |
| Barge-in needs 200 to 350 ms of speech, above the noise floor | otherwise speaker echo kills the reply |
| `apt-mark hold` on the kernel | otherwise an update drops the patched module |

## 10. What will not help on this card

- **Putting the card in the x16 slot.** It still trains at x1. Verified: `LnkSta: 2.5GT/s, x1`
  in a x16 slot.
- **Chasing PCIe Gen2.** nvlight closed this experimentally, and our card reports
  `Device Max: 1`.
- **vLLM.** No GGUF support. An AWQ 9B does not fit in 8 GB because the bf16 `lm_head` alone is
  1.9 GB over a 248k vocabulary. TP=2 over x1 hangs at CUDA graph capture.
- **Layer splitting a big diffusion model in ComfyUI.** Not supported. The only option is
  `--lowvram`, which streams blocks over the same 250 MB/s bus, so minutes per step.
- **FSDP or sequence parallelism, xDiT and friends.** They need NVLink-class interconnect.

## 11. Upgrade order, by value for money

1. **CPU**, i5-3570 to i7-3770K (4C/8T). Cheapest win for the voice scenario, stops ASR and TTS
   competing with the LLM for four threads.
2. **RAM**, 16 to 32 GB. Needed for diffusion encoders in RAM, CPU-MoE, and model caches.
3. **A fourth card**: possible on this board, but you run out of slots and power before you run
   out of software options.
4. **A 16 to 24 GB card** (RTX 4090 or 5090, A6000). The only way to work comfortably with 20B+
   diffusion models and large MoE. The CMP cards remain "a lot of VRAM for quantised models".
