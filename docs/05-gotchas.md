# Problems we hit and how we fixed them

Every item below actually happened during the project, and every fix was tested.

## Driver and unlock

**1. Secure Boot puts the kernel in lockdown, and `mmap(resource0)` returns `EPERM`.** The
installer cannot read GPU registers. Signing modules does not help. Fix: disable Secure Boot in
the BIOS.

**2. The MOK manager does not always appear.** `mokutil --import` succeeds, the blue screen
does not show up, the key stays out of the list. It worked on the second boot.

**3. Nouveau grabs the cards after purging the distro nvidia packages.** `modprobe nvidia`
returns `No such device`. The blacklist file written by the `.run` turned out to be **empty**.
Fix: write the blacklist by hand and rebuild the initramfs.

**4. The activator dies on its second stage with `Module nvidia is in use`.** At boot, the
`nvidia-smi` call from the activator itself still holds the module. Fix: wrap activation in a
retry loop, three attempts 15 s apart. Without it the unit ends up failed and everything that
depends on it never starts.

**5. `cmp70hx.py install` refuses to update the config** with `Installation exists`. Fix:
`touch /etc/cmp70hx.disabled`, reboot, `uninstall`, then `install` with the new build and
`apply`.

**6. A kernel upgrade breaks the whole stack.** Both the patched and the stock module are built
for one specific kernel. Fix: `apt-mark hold linux-image-* linux-headers-* linux-modules-extra-<ver>`.

## GPU and memory

**7. OOM when loading a model "across two cards".** In `llama-bench`, devices are separated by
a slash (`-dev CUDA0/CUDA1`) together with `-sm layer -ts 1/1`. In `llama-server` they are
comma-separated. Mixing the two silently loads everything on one device.

**8. Some models cannot be split at all.** A loop architecture (Inkling-2-Mini) reuses the same
layers, so there is nothing to distribute and everything lands on one device. `-sm row` is
unavailable on CUDA (`device does not support split buffers`). A 26B model on 8 GB therefore
cannot run.

**9. `device_map` in diffusers only accepts a string.** For pre-quantised bnb models,
`"balanced"` puts everything on one card and OOMs. `max_memory` is ignored, and disabling
`_caching_allocator_warmup` does not help either. There is no layer split for 4-bit models.

**10. A generous `-ts` OOMs even when the arithmetic looks right.** The service itself holds
about 1.3 GB of torch context on card 0. Splitting 0.9 / 1.1 instead of 1 / 1 fixed it.

## llama.cpp

**11. `/v1/chat/completions` costs 560 ms per request** because of template rendering on a slow
CPU. Fix: `/apply-template` then `/completion`.

**12. `--parallel 2` breaks prefix reuse.** Requests land on different slots and the cache
misses. For a single user, `--parallel 1`; for concurrent conversations, `--parallel N` with a
stable prefix.

**13. Hybrid models pay a flat 570 ms per request.** Not a bug you can tune around. Fix: use a
dense model when latency matters.

**14. vLLM does not read GGUF at all.** It answers `Unknown quantization method: gguf`.

## ASR and TTS

**15. `onnxruntime-gpu` silently runs on the CPU** when `LD_LIBRARY_PATH` lacks the pip
`nvidia-*` libraries. The only trace is a warning, and the pipeline is 20 times slower. Check
the provider list and the actual timing.

**16. onnxruntime versions are pinned to CUDA versions.** 1.32 wants CUDA 13, 1.22 wants CUDA 12.

**17. `torchaudio` from the wrong index** fails with `Could not load library … _torchaudio.so`
because it wants `libcudart.so.13` while torch is cu128. Fix: install
`torchaudio==2.11.0` from the cu128 index.

**18. The PyPI package `zonos` is a squatter.** Author "Your Name", no code. Install from GitHub
only.

**19. Engine dependencies conflict.** `coqui-tts` wants a `trainer` package that does not exist
for Python 3.12, `chatterbox-tts` pins `torch==2.6` with `numpy<2`, F5 pulls `torch 2.15`. In
one environment they break each other with `torchvision::nms does not exist`. Each needs its own
virtualenv, about 6 to 7 GB and an hour per engine.

## Client side, browser and Telegram WebView

**20. An `AudioContext` created outside a user gesture stays `suspended`**, so the server sends
audio and nothing plays. Fix: create and `resume()` the context inside the button handler, and
play one empty buffer to unlock it.

**21. `AudioContext({sampleRate: 16000})` is ignored in Safari.** We were sending 48 kHz frames
labelled as 16 kHz, which made speech look three times faster to the server and threw off VAD,
endpointing and barge-in. Fix: read the real `ctx.sampleRate` and resample. Use linear
interpolation: at 44100 the ratio is fractional and integer averaging produces NaNs.

**22. The muted-turn flag was never reset**, so after any interruption the client discarded the
entire audio reply. That is the "text arrives, voice does not" bug. Fix: reset on connect and
disconnect, and mute by turn only while an interruption is actually in progress.

**23. Local barge-in fired on a single frame**, so speaker echo was enough to kill the answer.
Fix: 350 ms of speech, threshold above the noise floor times six, and tell the server when you
do interrupt.

**24. Telegram caches the WebView page hard.** Fix: bump the bot's menu button URL with
`?v=<timestamp>` on every deployment.

## Infrastructure

**25. `pkill -f <pattern>` can kill your own ssh session** when the pattern appears in the
command line. Use `pkill -x <exact name>` or `fuser -k <port>/tcp`.

**26. `sudo -S` and heredocs fight each other.** The password gets eaten by the heredoc. Write
the script to a file in one call, then `echo pass | sudo -S bash file`.

**27. Long commands with `&` keep the ssh session open.** Use
`setsid env … cmd > log 2>&1 </dev/null &`.

**28. Wake-on-LAN was never configured and the MAC was not saved**, so the server cannot be
woken over the network. If remote power control matters, record the MAC and enable WoL in the
BIOS.
