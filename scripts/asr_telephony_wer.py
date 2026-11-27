#!/usr/bin/env python3
"""
02 — насколько ASR просядет на ТЕЛЕФОННОМ звуке.

Что делаем:
  * берём эталонный текст, синтезируем его несколькими голосами (Silero, 48 кГц);
  * вариант A: 16 кГц (как в нашем стенде, микрофонный тракт);
  * вариант B: 8 кГц + G.711 µ-law round-trip (реальный телефонный тракт);
  * вариант C: то же + лёгкий шум/уровень как на линии;
  * прогоняем GigaAM v3 e2e CTC на всех вариантах и считаем WER.

Запуск:  ~/comfy/venv/bin/python 02_telephony_wer.py
"""
import audioop
import os
import re
import time
import wave

import numpy as np

OUT = "~/voice/samples/tel"
os.makedirs(OUT, exist_ok=True)

PHRASES = [
    "Здравствуйте, я хочу узнать статус заказа номер четырнадцать двадцать три.",
    "Курьер не приехал вчера, перенесите доставку на субботу после обеда.",
    "Мне нужен возврат средств за товар, который пришёл с трещиной на корпусе.",
    "Подскажите, действует ли гарантия на аккумулятор и сколько она длится.",
    "Оформите, пожалуйста, счёт на юридическое лицо и пришлите на почту.",
    "Спасибо, всё понятно, соединение с оператором больше не требуется.",
]


def write_wav(path, arr, sr):
    with wave.open(path, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes(arr.astype(np.int16).tobytes())


def resample(arr, sr_from, sr_to):
    """Простой ресемпл через линейную интерполяцию (достаточно для теста деградации)."""
    if sr_from == sr_to:
        return arr
    n_to = int(len(arr) * sr_to / sr_from)
    x_old = np.linspace(0, 1, len(arr), endpoint=False)
    x_new = np.linspace(0, 1, n_to, endpoint=False)
    return np.interp(x_new, x_old, arr).astype(np.int16)


def telephone(arr, sr):
    """8 кГц + G.711 µ-law (то, что реально делает АТС/кодек)."""
    a8 = resample(arr, sr, 8000)
    raw = a8.astype(np.int16).tobytes()
    mulaw = audioop.lin2ulaw(raw, 2)
    back = audioop.ulaw2lin(mulaw, 2)
    return np.frombuffer(back, dtype=np.int16)


def add_line_noise(arr, snr_db=25):
    rms = np.sqrt(np.mean(arr.astype(np.float64) ** 2)) or 1.0
    noise_rms = rms / (10 ** (snr_db / 20))
    noise = np.random.normal(0, noise_rms, len(arr))
    return np.clip(arr + noise, -32768, 32767).astype(np.int16)


def norm_text(t):
    t = t.lower().replace("ё", "е")
    t = re.sub(r"[^а-яa-z0-9 ]+", " ", t)
    return re.sub(r"\s+", " ", t).strip()


def wer(ref, hyp):
    r, h = norm_text(ref).split(), norm_text(hyp).split()
    if not r:
        return 0.0
    d = np.zeros((len(r) + 1, len(h) + 1), dtype=np.int32)
    d[:, 0] = np.arange(len(r) + 1)
    d[0, :] = np.arange(len(h) + 1)
    for i in range(1, len(r) + 1):
        for j in range(1, len(h) + 1):
            d[i][j] = min(d[i - 1][j] + 1, d[i][j - 1] + 1,
                          d[i - 1][j - 1] + (r[i - 1] != h[j - 1]))
    return d[len(r)][len(h)] / len(r)


print("загрузка Silero…")
import torch
model, _ = torch.hub.load(repo_or_dir="snakers4/silero-models", model="silero_tts",
                          language="ru", speaker="v5_ru", trust_repo=True)
dev = torch.device("cuda:1" if torch.cuda.is_available() else "cpu")
model.to(dev)
print("Silero на", dev)

print("загрузка GigaAM…")
import onnx_asr
try:
    asr = onnx_asr.load_model("gigaam-v3-e2e-ctc", providers=["CUDAExecutionProvider"])
    print("ASR на CUDA")
except Exception:
    asr = onnx_asr.load_model("gigaam-v3-e2e-ctc")
    print("ASR на CPU")

rows = []
for voice in ("xenia", "aidar"):
    for idx, text in enumerate(PHRASES):
        with torch.no_grad():
            audio = model.apply_tts(text=text, speaker=voice, sample_rate=48000,
                                    put_accent=True, put_yo=True)
        clean = (audio.detach().cpu().numpy() * 32767).astype(np.int16)

        a16 = resample(clean, 48000, 16000)
        a8 = telephone(clean, 48000)
        a8n = add_line_noise(a8, snr_db=25)

        p16 = os.path.join(OUT, "%s_%02d_16k.wav" % (voice, idx))
        p8 = os.path.join(OUT, "%s_%02d_8k_ulaw.wav" % (voice, idx))
        p8n = os.path.join(OUT, "%s_%02d_8k_ulaw_noise.wav" % (voice, idx))
        write_wav(p16, a16, 16000)
        write_wav(p8, a8, 8000)
        write_wav(p8n, a8n, 8000)

        res = {}
        for tag, path, sr in (("16k", p16, 16000), ("8k", p8, 8000), ("8k+noise", p8n, 8000)):
            t0 = time.time()
            hyp = asr.recognize(path, sample_rate=sr)
            res[tag] = (wer(text, hyp), (time.time() - t0) * 1000, hyp)
        rows.append((voice, idx, text, res))
        print("%-7s %02d  16k WER %.2f | 8k WER %.2f (%4.0f мс) | 8k+шум WER %.2f"
              % (voice, idx, res["16k"][0], res["8k"][0], res["8k"][1], res["8k+noise"][0]))

print("\n" + "=" * 78)
print("%-10s %8s %8s %10s" % ("тракт", "WER", "отн.", "лат., мс"))
print("=" * 78)
for tag in ("16k", "8k", "8k+noise"):
    vals = [r[3][tag][0] for r in rows]
    lat = [r[3][tag][1] for r in rows]
    base = np.mean([r[3]["16k"][0] for r in rows]) or 1e-9
    print("%-10s %8.3f %8.2f %10.0f" % (tag, np.mean(vals), np.mean(vals) / base, np.mean(lat)))

print("\nПримеры ошибок на 8k:")
shown = 0
for voice, idx, text, res in rows:
    if res["8k"][0] > 0.05 and shown < 3:
        print("\n  эталон: %s" % text)
        print("  8k    : %s" % res["8k"][2])
        print("  16k   : %s" % res["16k"][2])
        shown += 1
