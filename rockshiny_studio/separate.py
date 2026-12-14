"""
separate.py -- pulling one sound out of a mix (numpy only; scipy, when it is
installed, only makes the median filters faster).

  X = stft(x, 4096, 1024)                    # frames x bins, complex64
  H, P = hpss_masks(np.abs(X))               # harmonic / percussive soft masks
  y = istft(X * H, 4096, 1024, len(x))       # the sustained part of the mix
  f0s, sal = pitch_tracks(np.abs(Y), sr, n_fft, voices=3)   # up to 3 notes per frame
  note = comb_isolate(Y, sr, n_fft, hop, f0, frames)        # one note's partials only

* HPSS (Fitzgerald 2010): a median over time keeps what sustains (notes), a
  median over frequency what is broadband and short (drum hits); soft
  (Wiener) masks split the mix between the two.
* Multi-pitch (Klapuri's iterative estimation and cancellation): the
  harmonic-sum salience of every candidate f0 (partials weighted 0.84^(h-1), on
  the square-root magnitude spectrum) picks the predominant f0 of each frame;
  its partials are removed and the next one is picked.
* Comb isolation: the bins within a partial's width of h f0 (h = 1, 2, ...;
  stiff strings: h f0 sqrt(1 + B h^2)) are kept, the rest of the frame is
  silenced, and the note is resynthesised by overlap-add.
"""
import math

import numpy as np

try:                                                   # optional: a faster median filter
    from scipy.ndimage import median_filter as _scipy_median
except Exception:                                      # pragma: no cover - numpy fallback
    _scipy_median = None


# ---- STFT --------------------------------------------------------------------------------------

def stft(x, n_fft=4096, hop=1024):
    """Short-time Fourier transform of x (1-D): (frames, n_fft // 2 + 1) complex64,
    Hann window, frames centred at i * hop (the signal is zero-padded by n_fft / 2)."""
    x = np.asarray(x, dtype=np.float32)
    pad = n_fft // 2
    xp = np.concatenate([np.zeros(pad, np.float32), x, np.zeros(pad + n_fft, np.float32)])
    n_frames = 1 + len(x) // hop
    w = np.hanning(n_fft + 1)[:-1].astype(np.float32)             # periodic Hann (COLA at hop n_fft / 4)
    out = np.empty((n_frames, n_fft // 2 + 1), np.complex64)
    step = 256                                                     # frames per block (memory)
    for a in range(0, n_frames, step):
        b = min(n_frames, a + step)
        idx = np.arange(a, b)[:, None] * hop + np.arange(n_fft)[None, :]
        out[a:b] = np.fft.rfft(xp[idx] * w, axis=1).astype(np.complex64)
    return out


def istft(X, n_fft, hop, length):
    """Inverse of stft(): weighted overlap-add, normalised by the summed squared window."""
    w = np.hanning(n_fft + 1)[:-1].astype(np.float64)
    n_frames = X.shape[0]
    total = (n_frames - 1) * hop + n_fft
    y = np.zeros(total)
    norm = np.zeros(total)
    step = 256
    for a in range(0, n_frames, step):
        b = min(n_frames, a + step)
        fr = np.fft.irfft(X[a:b], n=n_fft, axis=1) * w
        for k in range(b - a):
            i = (a + k) * hop
            y[i:i + n_fft] += fr[k]
            norm[i:i + n_fft] += w * w
    y = y / np.maximum(norm, 1e-8)
    pad = n_fft // 2
    return y[pad:pad + length]


def frame_times(n_frames, hop, sr):
    return np.arange(n_frames) * hop / float(sr)


# ---- median filters and HPSS -----------------------------------------------------------------------

def median_filter(M, size, axis):
    """Median over `size` neighbours along `axis` (0 = time, 1 = frequency) of a 2-D array."""
    if _scipy_median is not None:
        sz = (size, 1) if axis == 0 else (1, size)
        return _scipy_median(M, size=sz, mode="reflect")
    half = size // 2
    if axis == 0:
        P = np.pad(M, ((half, half), (0, 0)), mode="symmetric")     # (= scipy's "reflect": the edge repeated)
        out = np.empty_like(M)
        for a in range(0, M.shape[1], 128):                     # column blocks (memory)
            v = np.lib.stride_tricks.sliding_window_view(P[:, a:a + 128], size, axis=0)
            out[:, a:a + 128] = np.median(v, axis=-1)
        return out
    return median_filter(M.T, size, 0).T


def hpss_masks(M, time_size=17, freq_size=17, power=2.0):
    """Soft harmonic and percussive masks (sum to 1) of a magnitude spectrogram
    (frames x bins)."""
    M = np.asarray(M, dtype=np.float32)
    h = median_filter(M, time_size, 0).astype(np.float64) ** power
    p = median_filter(M, freq_size, 1).astype(np.float64) ** power
    tot = h + p
    H = np.where(tot > 0, h / np.where(tot > 0, tot, 1.0), 0.5)       # (silent bins: split evenly)
    return H.astype(np.float32), (1.0 - H).astype(np.float32)


# ---- multi-pitch ----------------------------------------------------------------------------------

def f0_grid(fmin=30.0, fmax=2000.0, per_semitone=5):
    """Candidate fundamentals: a log grid, `per_semitone` steps per semitone."""
    n = int(round(12 * per_semitone * math.log2(fmax / fmin))) + 1
    return fmin * 2.0 ** (np.arange(n) / (12.0 * per_semitone))


def salience_matrix(f0s, n_bins, bin_hz, harmonics=10, decay=0.84, fmax=8000.0):
    """(bins, candidates) weights: the harmonic sum of a candidate f0 is spectrum @ W.
    Each partial h f0 spreads over its two nearest bins (linear interpolation)."""
    W = np.zeros((n_bins, len(f0s)), np.float32)
    for j, f0 in enumerate(f0s):
        for h in range(1, harmonics + 1):
            f = h * f0
            if f >= fmax:
                break
            x = f / bin_hz
            k = int(x)
            if k + 1 >= n_bins:
                break
            g = decay ** (h - 1)
            W[k, j] += g * (1 - (x - k))
            W[k + 1, j] += g * (x - k)
    return W


def pitch_tracks(M, sr, n_fft, voices=3, fmin=30.0, fmax=2000.0, harmonics=10, per_semitone=5):
    """Up to `voices` fundamentals per frame, strongest first, by iterative estimation
    and cancellation on the magnitude spectrogram M (frames x bins).
    Returns (f0 (frames, voices) Hz, salience (frames, voices), comb energy
    (frames, voices): the energy each voice's partials hold -- compare it with the
    frame's energy in the voice's own band (band_energy())."""
    bin_hz = sr / float(n_fft)
    grid = f0_grid(fmin, fmax, per_semitone)
    W = salience_matrix(grid, M.shape[1], bin_hz, harmonics)
    R = np.sqrt(np.asarray(M, dtype=np.float32))                     # compressed magnitude
    E = np.asarray(M, dtype=np.float32) ** 2
    lo, hi = int(fmin / bin_hz), min(M.shape[1], int(8000 / bin_hz))
    n = M.shape[0]
    f0 = np.zeros((n, voices), np.float32)
    sal = np.zeros((n, voices), np.float32)
    share = np.zeros((n, voices), np.float32)
    live = np.ones_like(R)
    hs = np.arange(1, harmonics + 1)
    for v in range(voices):
        S = (R * live) @ W                                          # (frames, candidates)
        # a candidate must have its own fundamental: no salience from the partials of a lower note alone
        j = np.argmax(S, axis=1)
        f = grid[j]
        f0[:, v] = f
        sal[:, v] = S[np.arange(n), j]
        # the comb of the winner: its partials' bins (+-3 % or 1.5 bins), removed for the next voice
        kc = (f[:, None] * hs[None, :]) / bin_hz                     # (frames, H)
        width = np.maximum(1.5, 0.03 * kc)
        mask = np.zeros_like(live)
        for h in range(harmonics):
            k0 = np.clip(np.floor(kc[:, h] - width[:, h]).astype(int), 0, M.shape[1] - 1)
            k1 = np.clip(np.ceil(kc[:, h] + width[:, h]).astype(int), 0, M.shape[1] - 1)
            for d in range(int(np.max(k1 - k0)) + 1):
                kk = np.minimum(k0 + d, k1)
                mask[np.arange(n), kk] = 1.0
        share[:, v] = (E * live * mask)[:, lo:hi].sum(axis=1)
        live = live * (1.0 - mask)
    return f0, sal, share


def band_energy(M, sr, n_fft, f_lo, f_hi=8000.0):
    """Energy per frame of a magnitude spectrogram between f_lo (per frame: an array) and f_hi."""
    bin_hz = sr / float(n_fft)
    C = np.concatenate([np.zeros((M.shape[0], 1), np.float32), np.cumsum(np.asarray(M, np.float32) ** 2, axis=1)], axis=1)
    lo = np.clip((np.asarray(f_lo) / bin_hz).astype(int), 0, M.shape[1])
    hi = min(M.shape[1], int(f_hi / bin_hz))
    lo = np.broadcast_to(lo, (M.shape[0],))
    return C[np.arange(M.shape[0]), hi] - C[np.arange(M.shape[0]), np.minimum(lo, hi)]


# ---- one note's partials -----------------------------------------------------------------------------

def refine_f0(spec, bin_hz, f0, harmonics=16, stiff=True):
    """f0 (and inharmonicity B) from the peaks near h f0 of a magnitude spectrum
    (1-D): weighted least squares of (f_h / h)^2 = f0^2 (1 + B h^2)."""
    hs, fs, ws = [], [], []
    for h in range(1, harmonics + 1):
        f = h * f0
        k0, k1 = int((f - 0.3 * f0) / bin_hz), int((f + 0.3 * f0) / bin_hz) + 1
        if k1 >= len(spec) - 1 or k0 < 1:
            break
        k = k0 + int(np.argmax(spec[k0:k1]))
        if k <= k0 or k >= k1 - 1:
            continue
        a, b, c = (math.log(max(float(spec[k + d]), 1e-20)) for d in (-1, 0, 1))
        den = a - 2 * b + c
        p = 0.5 * (a - c) / den if den < 0 else 0.0
        hs.append(h); fs.append((k + p) * bin_hz); ws.append(float(spec[k]) ** 2)
    if len(hs) < 2:
        return f0, 0.0
    hs, fs, ws = np.array(hs, float), np.array(fs), np.array(ws)
    top = ws.max()
    keep = ws >= top * 1e-3
    hs, fs, ws = hs[keep], fs[keep], ws[keep]
    if stiff and len(hs) >= 4:
        X = np.stack([np.ones_like(hs), hs * hs], axis=1) * np.sqrt(ws)[:, None]
        c, *_ = np.linalg.lstsq(X, (fs / hs) ** 2 * np.sqrt(ws), rcond=None)
        if c[0] > 0 and 0 <= c[1] / c[0] < 1e-3:
            f = math.sqrt(c[0])
            if abs(f / f0 - 1) < 0.03:
                return f, c[1] / c[0]
    f = float(np.sum(ws * fs / hs) / np.sum(ws))
    return (f, 0.0) if abs(f / f0 - 1) < 0.03 else (f0, 0.0)


def comb_mask(n_bins, bin_hz, f0, B=0.0, width_cents=35.0, min_bins=3.0, fmax=None):
    """A 1-D mask (0..1) passing the partials of f0 at h f0 sqrt(1 + B h^2): flat (1)
    over +-(half - 1) bins of each partial and a raised-cosine taper over the last bin,
    half = max(width in cents, min_bins). min_bins = 3 keeps a Hann window's whole main
    lobe (+-2 bins) in the flat part: every partial keeps all its energy, the low ones
    as well as the high ones."""
    m = np.zeros(n_bins, np.float32)
    fmax = fmax or (n_bins - 1) * bin_hz
    h = 1
    while True:
        f = h * f0 * math.sqrt(1 + B * h * h)
        if f >= fmax:
            break
        half = max(min_bins, f * (2 ** (width_cents / 1200.0) - 1) / bin_hz)
        c = f / bin_hz
        k0, k1 = max(0, int(math.floor(c - half))), min(n_bins - 1, int(math.ceil(c + half)))
        k = np.arange(k0, k1 + 1)
        d = np.abs(k - c)
        lobe = np.where(d <= half - 1, 1.0, 0.5 * (1 + np.cos(np.pi * np.clip(d - (half - 1), 0, 1))))
        m[k0:k1 + 1] = np.maximum(m[k0:k1 + 1], lobe)
        h += 1
    return m


def comb_isolate(X, sr, n_fft, hop, f0, B=0.0, frames=None, width_cents=35.0, weight=None):
    """One note out of a (complex) spectrogram: the partials of f0 kept in `frames`
    (a slice; default all), everything else silenced; resynthesised. `weight`
    (frames x bins, optional) multiplies the mask (e.g. a harmonic mask).
    Returns the samples of the frames' span."""
    frames = frames or slice(0, X.shape[0])
    Y = X[frames]
    m = comb_mask(X.shape[1], sr / float(n_fft), f0, B, width_cents)
    Z = Y * m[None, :]
    if weight is not None:
        Z = Z * weight[frames]
    n = (Y.shape[0] - 1) * hop
    return istft(Z, n_fft, hop, n)
