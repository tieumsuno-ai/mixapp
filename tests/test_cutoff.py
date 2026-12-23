"""Vraie qualité : fichiers honnêtes et faux 320, sur trois types de spectre (récent, équilibré, ancien)."""
import subprocess, sys, os, tempfile, numpy as np, soundfile as sf
from mixranger.audio import cutoff, real_kbps
os.chdir(tempfile.mkdtemp()); sr = 44100; rng = np.random.default_rng(1); n = sr * 60; fr = np.fft.rfftfreq(n, 1 / sr); bad = 0
def ff(*a): subprocess.run(["ffmpeg", "-loglevel", "error", "-y", *a], check=True)
def noise(p, soft):
    out = []
    for _ in range(3):
        w = np.fft.rfft(rng.normal(size=n)) / np.maximum(fr, 20) ** p
        if soft: w[fr > 9000] *= np.exp(-(fr[fr > 9000] - 9000) / soft)
        q = np.fft.irfft(w); out.append(q / abs(q).max())
    s = np.stack([out[0] + .4 * out[1], out[0] + .4 * out[2]], 1); s *= (.3 + .7 * (np.arange(n) % (sr // 2) < sr // 8))[:, None]
    return s / abs(s).max() * .8
for name, p, soft in (("récent", .5, 0), ("équilibré", 1.0, 0), ("ancien", 1.0, 1500), ("très sourd", 1.2, 700)):
    sf.write("s.wav", noise(p, soft), sr)
    for kb, via in ((320, 0), (256, 0), (192, 0), (128, 0), (320, 128), (320, 192), (320, 96)):
        ff("-i", "s.wav", "-b:a", f"{via or kb}k", "v.mp3")
        if via: ff("-i", "v.mp3", "-b:a", "320k", "w.mp3")
        x, _ = sf.read("w.mp3" if via else "v.mp3"); c = cutoff(x.mean(1), sr); r = real_kbps(c)
        flagged = bool(r and r <= 160 and kb >= 250); want = via in (96, 128)
        ok = flagged == want; bad += not ok
        print(f"{name:11}{kb} via {via:3} coupure {c and round(c)} → {r} faux={flagged} {'' if ok else '<<<'}")
print("erreurs", bad)
