#!/usr/bin/env python3
"""Read each line of a video config with Kokoro and save one WAV per line.

Usage: make_voice.py videos/001-biggest-economies.json
Writes out/<slug>/voice/NN.wav and out/<slug>/voice/lines.json (duration of each line), once per
chapter for a config with segments (out/<slug>-cN/voice).
Model files go in models/ (see README).
"""
import json
import os
import sys

import soundfile as sf
from kokoro_onnx import Kokoro

from render_race import parts

MODEL = "models/kokoro-v1.0.onnx"
VOICES = "models/voices-v1.0.bin"


def main():
    cfg = json.load(open(sys.argv[1]))
    kokoro = Kokoro(MODEL, VOICES)
    for race in parts(cfg):
        speak(kokoro, race)


def speak(kokoro, cfg):
    out = f"out/{cfg['slug']}/voice"
    os.makedirs(out, exist_ok=True)
    durations = []
    for i, line in enumerate(cfg["lines"]):
        samples, rate = kokoro.create(line["text"], voice=cfg["voice"], speed=1.0, lang="en-us")
        sf.write(f"{out}/{i:02d}.wav", samples, rate)
        durations.append(len(samples) / rate)
        print(f"{i:02d} {durations[-1]:5.2f}s  {line['text']}")
    json.dump({"rate": rate, "durations": durations}, open(f"{out}/lines.json", "w"), indent=1)
    print(f"total speech {sum(durations):.1f}s")


if __name__ == "__main__":
    main()
