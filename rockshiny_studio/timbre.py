"""
timbre.py -- a sound's timbre from a WAV file: its harmonics (FFT) and its
envelope (ADSR), as the JSON payload the Studio shows and plays
(format "rockshiny-timbre/1").

  from rockshiny_studio import extract_timbre, to_json
  t = extract_timbre("cello-A2.wav")                    # the whole file (up to 20 s)
  t = extract_timbre("song.wav", start=61.2, end=63.0)  # one note of a song
  t["pitch"]["note"], t["adsr"], t["harmonics"]["amp"]

How (numpy only):

 1. pitch   YIN (cumulative mean normalised difference) over the loud part of
            the sound, median of the confident frames; refined from the
            measured partials, with the inharmonicity B of stiff strings
            (f_h = h f0 sqrt(1 + B h^2)) fitted by least squares.
 2. envelope  RMS over a whole number of periods (no ripple from the waveform),
            every millisecond; the noise floor is removed in the power domain.
 3. ADSR    attack from the 10 %-90 % rise (a linear attack, extrapolated); decay,
            sustain and release by least squares on the rest of the envelope with
            the Studio's envelope model (synth.py: exponential decay and release,
            times to 60 dB), over a grid of decay times x release starts x release
            times, the sustain level solved in closed form for each, refined twice.
 4. harmonics  Hann-windowed, 4x zero-padded FFT of the steady part (sustained
            sounds: after the decay and before the release; plucked or struck ones:
            the first moments after the attack). Each partial is searched near its
            predicted frequency, refined by parabolic interpolation of the log
            magnitude; a partial under the local floor + 10 dB (or 80 dB below
            the strongest) is absent (amplitude 0).
 5. features  spectral centroid (brightness), odd / even harmonic balance,
            harmonics-to-noise ratio, level.

Everything is reported in columns (as in the app's other payloads), with the
waveform of the whole file for drawing and the analysed region.
"""
import hashlib
import math
import os

import numpy as np

from . import wav as W
from .synth import DEFAULT_RELEASE, LN1000, adsr_level

FORMAT = "rockshiny-timbre/1"
VERSION = "0.2.0"
NOTE_NAMES = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]


class TimbreError(ValueError):
    """A sound the timbre cannot be measured from (the message says why)."""


# ---- helpers --------------------------------------------------------------------------------

def _next_pow2(n):
    return 1 << max(0, int(math.ceil(math.log2(max(1, n)))))


def file_md5(path):
    """The file's md5 (hex): the key of the sound it holds (a preset's timbre.key)."""
    h = hashlib.md5()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def note_name(midi):
    m = int(round(midi))
    return f"{NOTE_NAMES[m % 12]}{m // 12 - 1}"


def _rms_env(x, sr, win, hop):
    """RMS in a window of `win` samples centred every `hop` samples -> (times, levels)."""
    n = len(x)
    c = np.concatenate([[0.0], np.cumsum(x * x)])
    centres = np.arange(0, n, hop)
    i0 = np.clip(centres - win // 2, 0, n)
    i1 = np.clip(centres - win // 2 + win, 0, n)
    e = (c[i1] - c[i0]) / np.maximum(i1 - i0, 1)
    return centres / float(sr), np.sqrt(np.maximum(e, 0.0))


def _crossing(y, level, lo, hi):
    """First index i in [lo, hi] with y[i] >= level, as a fractional index (linear
    interpolation with the frame before); None if there is none."""
    idx = np.nonzero(y[lo:hi + 1] >= level)[0]
    if not len(idx):
        return None
    i = lo + int(idx[0])
    if i == 0 or y[i] == y[i - 1]:
        return float(i)
    return i - 1 + (level - y[i - 1]) / (y[i] - y[i - 1])


# ---- 1. pitch (YIN) -------------------------------------------------------------------------

def _yin_frame(s, W_, tau_min, thr=0.15):
    """YIN on one frame s (length >= 2 W_): (period in samples, fractional; CMND at it)."""
    a = s[:W_]
    N = _next_pow2(2 * W_ + 1)
    r = np.fft.irfft(np.conj(np.fft.rfft(a, N)) * np.fft.rfft(s[:2 * W_], N), N)[:W_ + 1]
    c = np.concatenate([[0.0], np.cumsum(s[:2 * W_] ** 2)])
    taus = np.arange(W_ + 1)
    d = c[W_] + (c[taus + W_] - c[taus]) - 2.0 * r
    d[0] = 0.0
    d = np.maximum(d, 0.0)
    cm = np.ones(W_ + 1)
    cs = np.cumsum(d[1:])
    cm[1:] = d[1:] * taus[1:] / np.where(cs > 0, cs, 1.0)
    reg = cm[tau_min:W_]
    if not len(reg):
        return None, 1.0
    below = np.nonzero(reg < thr)[0]
    if len(below):
        tau = tau_min + int(below[0])
        while tau + 1 < W_ and cm[tau + 1] < cm[tau]:
            tau += 1
    else:
        tau = tau_min + int(np.argmin(reg))
    p = 0.0
    if 1 <= tau < W_:
        al, be, ga = cm[tau - 1], cm[tau], cm[tau + 1]
        den = al - 2 * be + ga
        if den > 0:
            p = float(np.clip(0.5 * (al - ga) / den, -1.0, 1.0))
    return tau + p, float(cm[tau])


def _yin(x, sr, fmin, fmax, i0, i1):
    """f0 of x[i0:i1] by YIN over frames -> (f0 or None, confidence 0..1, spread: the
    standard deviation of the frames' pitch in cents -- vibrato, drift)."""
    W_ = int(math.ceil(sr / fmin)) + 1
    tau_min = max(2, int(math.floor(sr / fmax)))
    if i1 - i0 < 2 * W_:                              # a short sound: fewer low notes are possible
        W_ = (i1 - i0) // 2
        if W_ <= tau_min + 2:
            return None, 0.0, 0.0
    hop = max(W_ // 2, 1)
    starts = list(range(i0, i1 - 2 * W_ + 1, hop))[:80]
    res = [_yin_frame(x[j:j + 2 * W_], W_, tau_min) for j in starts]
    res = [(t, c) for t, c in res if t]
    if not res:
        return None, 0.0, 0.0
    taus = np.array([t for t, _ in res])
    cms = np.array([c for _, c in res])
    for limit in (0.2, 0.4):
        ok = cms < limit
        if ok.sum() >= max(1, len(res) // 4):
            med = np.median(taus[ok])
            cents = 1200 * np.log2(med / taus[ok])
            spread = float(np.std(cents[np.abs(cents) < 300])) if ok.sum() > 2 else 0.0   # (octave slips aside)
            return float(sr / med), float(np.clip(1.0 - np.median(cms[ok]), 0.0, 1.0)), spread
    return None, float(np.clip(1.0 - np.median(cms), 0.0, 1.0)), 0.0


# ---- 3. ADSR ---------------------------------------------------------------------------------

D_GRID = np.geomspace(0.005, 60.0, 48)       # decay times (s, to 60 dB)
R_GRID = np.geomspace(0.005, 30.0, 48)       # release times


def _fit_dsr(y, dt, offset, d_grid, r_grid):
    """Least squares of the decay / sustain / release model on y (the envelope after
    the attack; frame j at time (j + offset) * dt after the attack's end).

    Model (synth.adsr_level, scaled by the peak level P): before the release start
    rho_r = (r + offset - 1/2) * dt (half a frame before frame r), P (S + (1 - S) e_j)
    with e_j = exp(-t_j / tau_d); from rho on,
    P L g_j with L = S + (1 - S) exp(-rho / tau_d), g_j = exp(-(t_j - rho) / tau_r).
    Linear in (u, v) = (P, P S): a 2 x 2 least-squares problem for every
    (tau_d, r, tau_r), 0 <= S <= 1 kept on the boundary. The sums over frames come
    from prefix sums (decay) and backward recursions (release), so the whole grid is
    one broadcast. (The peak is fitted because the RMS window rounds the envelope's
    own maximum off.) Returns (cost, D, r, R, S, P); the release starts at
    release_start(r, offset, dt)."""
    M = len(y)
    t = np.maximum((np.arange(M) + offset) * dt, 0.0)       # (a sound still rising at the end: no frame before the attack's end)
    td = d_grid / LN1000                                     # time constants
    tr = r_grid / LN1000
    # decay part, frames j < r: m = u e + v (1 - e)
    e = np.exp(-t[None, :] / td[:, None])                    # (Nd, M)
    f = 1.0 - e
    z = np.zeros((len(td), 1))

    def pre(a):
        return np.concatenate([z, np.cumsum(a, axis=1)], axis=1)[:, :, None]      # (Nd, M+1, 1)
    Dee, Def, Dff, Dye, Dyf = pre(e * e), pre(e * f), pre(f * f), pre(y[None, :] * e), pre(y[None, :] * f)
    # release part, frames j >= r (r = 0..M; r = M: no release in the data): m = (u a + v (1 - a)) g
    k1 = np.exp(-dt / tr)                                    # one frame of release
    k0 = np.exp(-0.5 * dt / tr)                              # first frame after the release start
    Sy = np.zeros((M + 1, len(tr)))
    Sg = np.zeros((M + 1, len(tr)))
    for j in range(M - 1, -1, -1):
        Sy[j] = y[j] * k0 + k1 * Sy[j + 1]
        Sg[j] = k0 * k0 + k1 * k1 * Sg[j + 1]
    Sy, Sg = Sy[None], Sg[None]
    rho = release_start(np.arange(M + 1), offset, dt)
    a = np.exp(-rho[None, :] / td[:, None])[:, :, None]      # decay level at the release start
    ab = 1.0 - a
    G11 = Dee + a * a * Sg
    G12 = Def + a * ab * Sg
    G22 = Dff + ab * ab * Sg
    b1 = Dye + a * Sy
    b2 = Dyf + ab * Sy
    det = G11 * G22 - G12 * G12
    ok = det > 1e-9 * np.maximum(G11 * G22, 1e-300)
    sdet = np.where(ok, det, 1.0)
    u = (G22 * b1 - G12 * b2) / sdet
    v = (G11 * b2 - G12 * b1) / sdet
    S = np.where(ok & (u > 0), v / np.where(u > 0, u, 1.0), 1.0)
    Sc = np.clip(S, 0.0, 1.0)
    fix = ~ok | ~(u > 0) | (S != Sc)                          # on the boundary: S fixed, u alone
    den = G11 + 2 * Sc * G12 + Sc * Sc * G22
    uc = (b1 + Sc * b2) / np.where(den > 0, den, 1.0)
    u = np.where(fix, uc, u)
    v = np.where(fix, Sc * uc, v)
    cost = float(y @ y) - 2 * (u * b1 + v * b2) + u * u * G11 + 2 * u * v * G12 + v * v * G22
    cost = np.where(u > 0, cost, np.inf)
    i, r, k = np.unravel_index(int(np.argmin(cost)), cost.shape)
    return float(cost[i, r, k]), float(d_grid[i]), int(r), float(r_grid[k]), float(Sc[i, r, k]), float(u[i, r, k])


def release_start(r, offset, dt):
    """When the release of _fit_dsr()'s index r starts, after the attack's end."""
    return np.maximum((np.asarray(r) + offset - 0.5) * dt, 0.0)


def _local_grid(grid, value, n=15):
    """A finer grid around `value`: one step of `grid` either side (log-spaced)."""
    step = float(grid[1] / grid[0]) if len(grid) > 1 else 1.2
    return np.geomspace(value / step, value * step, n)


def _smoothed(level, tau0, step, tk, win_s):
    """What the envelope (an RMS over win_s s) would show at times tk of a sound whose
    level on a fine time grid (tau0 + i * step; last axis) is `level`."""
    pw = level * level
    T = pw.shape[-1]
    c = np.concatenate([np.zeros(pw.shape[:-1] + (1,)), np.cumsum(pw, axis=-1)], axis=-1)
    i0 = np.clip(np.round((tk - win_s / 2 - tau0) / step).astype(int), 0, T)
    i1 = np.clip(np.round((tk + win_s / 2 - tau0) / step).astype(int), 0, T)
    i0 = np.maximum(i0, min(T, max(0, int(round(-tau0 / step)))))   # (windows cut by the start of the data)
    return np.sqrt(np.maximum(c[..., i1] - c[..., i0], 0.0) / np.maximum(i1 - i0, 1))


def _frames(env, dt, t_lo, t_hi):
    k = np.arange(max(0, int(math.ceil(t_lo / dt))), min(len(env) - 1, int(math.floor(t_hi / dt))) + 1)
    return k, k * dt


def _refine_attack(env, dt, win_s, onset, A, P, D, S):
    """A short attack, measured again. The envelope is an RMS over win_s seconds,
    which stretches an attack shorter than a few windows to about one window. So the
    same window is applied to the model -- a linear attack from `onset` over A, then
    the fitted decay -- and (onset, A) are chosen so the smoothed model matches the
    measured envelope best: a coarse grid, then a fine one. Returns (onset, A)."""
    step = max(1e-4, win_s / 100.0)                  # model time step (s): 100 per window
    t_lo = max(0.0, onset - 1.5 * win_s - 0.002)
    k, tk = _frames(env, dt, t_lo, onset + max(A, win_s) + 2.0 * win_s + 0.005)
    if len(k) < 4:
        return onset, A
    tau0 = max(0.0, t_lo - win_s)
    tau = tau0 + np.arange(int(math.ceil((tk[-1] + win_s - tau0) / step)) + 2) * step
    td = max(D, 1e-6) / LN1000
    A_c = np.geomspace(5e-4, max(1.5 * A, 2.0 * win_s, 2e-3), 40)
    on_c = onset + np.linspace(-0.5 * win_s, 1.0 * win_s, 41)
    for _pass in range(2):
        u = tau[None, None, :] - on_c[None, :, None]
        Ac = A_c[:, None, None]
        held = np.where(u < 0, 0.0, np.where(u < Ac, u / Ac, S + (1 - S) * np.exp(-np.maximum(u - Ac, 0) / td)))
        err = ((_smoothed(P * held, tau0, step, tk, win_s) - env[k]) ** 2).sum(axis=2)
        ia, io = np.unravel_index(int(np.argmin(err)), err.shape)
        A, onset = float(A_c[ia]), float(on_c[io])
        ra = float(A_c[1] / A_c[0])
        do = float(on_c[1] - on_c[0])
        A_c = np.geomspace(A / ra, A * ra, 21)
        on_c = onset + np.linspace(-do, do, 21)
    return onset, A


def _refine_release(env, dt, win_s, onset, A, P, D, S, gate, R):
    """A short release, measured again, as _refine_attack() does for the attack: the
    release start (gate) and time R under the same smoothing. Returns (gate, R)."""
    step = max(1e-4, win_s / 100.0)                  # model time step (s): 100 per window
    g = onset + gate                                   # release start in the region's time
    k, tk = _frames(env, dt, g - win_s - 0.002, g + min(0.8 * R, 6.0 * win_s) + win_s)
    if len(k) < 4:
        return gate, R
    tau0 = max(0.0, tk[0] - win_s)
    tau = tau0 + np.arange(int(math.ceil((tk[-1] + win_s - tau0) / step)) + 2) * step
    td = max(D, 1e-6) / LN1000
    held = S + (1 - S) * np.exp(-np.maximum(tau - onset - A, 0) / td)      # (the attack is long over)
    g_c = g + np.linspace(-win_s, win_s, 33)
    R_c = np.geomspace(R / 2.0, R * 2.0, 31)
    for _pass in range(2):
        gc = g_c[:, None, None]
        lvl_g = S + (1 - S) * np.exp(-np.maximum(gc - onset - A, 0) / td)
        rel = lvl_g * np.exp(-np.maximum(tau[None, None, :] - gc, 0) * LN1000 / R_c[None, :, None])
        level = np.where(tau[None, None, :] < gc, held[None, None, :], rel)
        err = ((_smoothed(P * level, tau0, step, tk, win_s) - env[k]) ** 2).sum(axis=2)
        ig, ir = np.unravel_index(int(np.argmin(err)), err.shape)
        g, R = float(g_c[ig]), float(R_c[ir])
        dg, rr = float(g_c[1] - g_c[0]), float(R_c[1] / R_c[0])
        g_c = g + np.linspace(-dg, dg, 21)
        R_c = np.geomspace(R / rr, R * rr, 21)
    return g - onset, R


def _adsr(env, dt, win_s=0.0):
    """ADSR of an envelope (1 = peak, frames every dt s from the region start; an RMS
    over win_s s). Returns the adsr dict (times relative to the onset; onset relative
    to the region)."""
    n = len(env)
    ip = int(np.argmax(env))
    t10 = _crossing(env, 0.1, 0, ip)
    t90 = _crossing(env, 0.9, int(t10) if t10 is not None else 0, ip)
    if t10 is None or t90 is None:
        t10 = t90 = float(ip)
    A = max(t90 - t10, 0.0) / 0.8 * dt
    onset = t10 * dt - 0.1 * A
    cut_start = bool(env[0] >= 0.1)                  # already loud in the first frame
    if onset < 0:                                      # the sound was already under way at the start
        onset = 0.0
        A = t90 * dt / 0.9

    def fit_rest(onset, A):
        """Decay, sustain, release (and the peak) on the envelope after the attack --
        from half a window after it: earlier frames still hold part of the attack."""
        att_end = onset + A
        ia = min(int(math.ceil((att_end + win_s / 2) / dt)), n - 1)
        y = env[ia:]
        q = max(1, int(math.ceil(len(y) / 400.0)))   # at most 400 frames
        m = len(y) // q
        yp = y[:m * q].reshape(m, q).mean(axis=1) if m else y[:1]
        q = q if m else 1
        off = (q - 1) / (2.0 * q) + (ia * dt - att_end) / (q * dt)
        dg, rg = D_GRID, R_GRID
        best = _fit_dsr(yp, q * dt, off, dg, rg)
        for _pass in range(2):                         # twice: a finer grid around the best
            dg, rg = _local_grid(dg, best[1]), _local_grid(rg, best[3])
            c2 = _fit_dsr(yp, q * dt, off, dg, rg)
            if c2[0] <= best[0]:
                best = c2
        return best, yp, q * dt, off

    (cost, D, r, R, S, P), yp, dtp, off = fit_rest(onset, A)
    if win_s > 0 and A < 4 * win_s and not cut_start:  # short attacks: undo the window's smoothing
        onset2, A2 = _refine_attack(env, dt, win_s, onset, A, P, D, S)
        if (onset2, A2) != (onset, A):
            onset, A = onset2, A2
            (cost, D, r, R, S, P), yp, dtp, off = fit_rest(onset, A)
    m = len(yp)
    rho = float(release_start(r, off, dtp))            # release start, after the attack's end
    tail = m * dtp + win_s / 2                         # data after the attack's end
    sustained = S >= 0.03
    if not sustained:
        S = 0.0
    if S >= 0.97:                                      # no visible decay
        D = 0.0
    level_at_gate = float(adsr_level(A + rho, A, D, S, R, A + rho + 1.0))
    # a release is measured only if the data shows the sound falling after the key-up (6 dB at
    # least): a fit that only saw the start of a fall would extrapolate any release time at all
    tail_level = float(np.mean(yp[-max(1, len(yp) // 20):]))
    release_measured = r < m and level_at_gate >= 0.03 and tail_level < 0.5 * P * level_at_gate
    D = min(D, 20.0)
    if release_measured:
        gate = A + rho
        if win_s > 0 and R < 8 * win_s:                # short releases: undo the window's smoothing
            gate, R = _refine_release(env, dt, win_s, onset, A, P, D, S, gate, R)
            level_at_gate = float(adsr_level(gate, A, D, S, R, gate + 1.0))
        complete = level_at_gate * math.exp(-(A + tail - gate) * LN1000 / max(R, 1e-6)) < 0.01
    else:
        R = DEFAULT_RELEASE
        if sustained:                                  # still sounding when the data ends
            gate = A + tail
            complete = False
        else:                                          # died away on its own
            gate = A + D
            complete = float(adsr_level(A + tail, A, D, 0.0, R, A + tail + 1)) < 0.01
    return {"attack": A, "decay": D, "sustain": S, "release": R, "gate": gate, "onset": onset,
            "sustained": bool(sustained), "releaseMeasured": bool(release_measured), "complete": bool(complete),
            "cutStart": cut_start, "peak": P, "fitError": math.sqrt(max(cost, 0.0) / max(m, 1))}


# ---- 4. harmonics -----------------------------------------------------------------------------

def _fit_partials(hs, fs, ws):
    """(f0, B) from partial numbers, frequencies and weights: (f/h)^2 = f0^2 (1 + B h^2).
    A stiff string fits it almost exactly; B is kept only when it does: when it halves the
    weighted RMS deviation (cents) of the partials from a harmonic series *and* leaves
    less than 5 cents -- partial frequencies blurred by other sounds (a note taken out of a
    mix) fit neither, and would otherwise pass for a stiff string."""
    hs, fs, ws = (np.asarray(v, dtype=np.float64) for v in (hs, fs, ws))
    f_h = float(np.sum(ws * fs / hs) / np.sum(ws))                      # the harmonic model
    if len(hs) >= 4 and len(np.unique(hs)) >= 4:
        X = np.stack([np.ones_like(hs), hs * hs], axis=1)
        sw = np.sqrt(ws)
        c, *_ = np.linalg.lstsq(X * sw[:, None], (fs / hs) ** 2 * sw, rcond=None)
        if c[0] > 0 and c[1] > 0:
            f_s, B = math.sqrt(c[0]), c[1] / c[0]
            rms = lambda pred: math.sqrt(float(np.sum(ws * (1200 * np.log2(fs / pred)) ** 2) / np.sum(ws)))   # noqa: E731
            r_h, r_s = rms(hs * f_h), rms(hs * f_s * np.sqrt(1 + B * hs * hs))
            if r_s < 0.5 * r_h and r_s < 5.0:
                return f_s, B
    return f_h, 0.0


def _harmonics(seg, sr, f0, max_h, fmax, spread=0.0):
    """Partials of a steady segment. Returns (columns, f0, B, (spectrum, Hz per bin), hnr dict).

    A partial's amplitude comes from its energy in a band around it (Parseval), not
    from the height of its peak: vibrato spreads the upper partials over many bins
    (h times the pitch deviation), which lowers their peaks but not their energy. The
    band is 3 main lobes of the Hann window either side, widened by the pitch spread
    measured by YIN; the noise floor (from the 20th percentile of the bins within
    half a harmonic spacing) is subtracted. A partial is present when its band holds
    10 dB more than the noise would. Its frequency is the power centroid of the band."""
    L = len(seg)
    w = np.hanning(L)
    N = _next_pow2(4 * L)
    R2 = np.abs(np.fft.rfft(seg * w, N)) ** 2
    scale = 4.0 / (N * float(np.sum(w * w)))          # band energy -> amplitude^2 of a sine
    X = np.sqrt(R2) * (2.0 / np.sum(w))               # (for drawing: a sine's amplitude at its peak)
    hz = sr / float(N)
    fk = np.arange(len(R2)) * hz
    H = int(min(max_h, math.floor(min(fmax, 0.48 * sr) / f0))) if f0 else 0
    lobe = 2.0 * sr / L                               # Hann main lobe half width (Hz)
    dev = 2 ** (math.sqrt(2) * spread / 1200.0) - 1   # peak pitch deviation (vibrato: depth = spread * sqrt 2)
    f0e, B = f0, 0.0
    found = []                                        # (h, f, amp) of partials present
    n_, fr, am, bands = [], [], [], []
    for h in range(1, H + 1):
        fp = h * f0e * math.sqrt(1 + B * h * h)
        half = min(0.45 * f0, 3 * lobe + 1.5 * h * f0 * dev)
        if fp + half >= sr / 2:
            break
        lo, hi = max(1, int(round((fp - half) / hz))), min(len(R2) - 1, int(round((fp + half) / hz)))
        wlo, whi = max(1, int((fp - 0.5 * f0) / hz)), min(len(R2) - 1, int((fp + 0.5 * f0) / hz))
        around = np.concatenate([R2[wlo:lo], R2[hi + 1:whi + 1]])
        if len(around) < 8:
            around = R2[wlo:whi + 1]
        noise_bin = float(np.percentile(around, 20)) / 0.223   # (20th percentile of noise power: 0.223 x its mean)
        band = R2[lo:hi + 1]
        e_noise = noise_bin * len(band)
        e_sig = float(band.sum()) - e_noise
        amp, f = 0.0, fp
        if e_sig > 10.0 * e_noise and e_sig > 0:
            amp = math.sqrt(e_sig * scale)
            p = np.maximum(band - noise_bin, 0.0)
            f = float(np.sum(fk[lo:hi + 1] * p) / np.sum(p))
        n_.append(h)
        fr.append(f)
        am.append(amp)
        bands.append((lo, hi))
        if amp > 0:
            found.append((h, f, amp))
        if h % 4 == 0 and len(found) >= 3 and spread < 5:   # predict the next ones better (stiff strings)
            top = max(a for _, _, a in found)
            rel = [(hh, ff, aa) for hh, ff, aa in found if aa >= top * 0.01]
            if len(rel) >= 3:
                f0n, Bn = _fit_partials([r[0] for r in rel], [r[1] for r in rel], [r[2] for r in rel])
                if abs(f0n / f0 - 1) < 0.03:
                    f0e, B = f0n, min(Bn, 1e-2)
    am = np.array(am)
    top = float(am.max()) if len(am) and am.max() > 0 else 0.0
    if top > 0:
        am[am < top * 1e-4] = 0.0                        # -80 dB: numerical dust, not a partial
    rel = [(hh, ff, aa) for hh, ff, aa in zip(n_, fr, am) if aa >= top * 0.01] if top > 0 else []
    if rel:
        f0n, Bn = _fit_partials([r[0] for r in rel], [r[1] for r in rel], [r[2] ** 2 for r in rel])
        if spread >= 5:                                  # a wavering pitch: no inharmonicity to see
            f0n = float(sum(r[1] / r[0] * r[2] ** 2 for r in rel) / sum(r[2] ** 2 for r in rel))
            Bn = 0.0
        if abs(f0n / f0 - 1) < 0.03:
            f0e, B = f0n, min(Bn, 1e-2)
    if B < 1e-6:
        B = 0.0
    # harmonics-to-noise: energy in the partials' bands vs the rest, from half the fundamental up
    hnr = None
    if top > 0:
        f_hi = min(sr / 2.0, (max(n_) + 0.5) * f0e)
        inband = (fk >= 0.5 * f0e) & (fk <= f_hi)
        harm = np.zeros(len(R2), bool)
        for (lo, hi), a in zip(bands, am):
            if a > 0:
                harm[lo:hi + 1] = True
        tot = float(R2[inband].sum())
        hp = float(R2[inband & harm].sum())
        noise = max(tot - hp, 0.0)
        hnr = {"hnr": 10 * math.log10(hp / noise) if noise > 0 and hp > 0 else 80.0,
               "noise": noise / tot if tot > 0 else 0.0,
               "residual": np.where(harm, np.nan, R2), "harmonicPower": hp}
    cols = {"n": n_, "freq": fr, "amp": list(am / top) if top > 0 else list(am)}
    return cols, f0e, B, (X, hz), hnr


NOISE_BANDS = 1000.0 * 2.0 ** (np.arange(-17, 14) / 3.0)      # third octaves, 20 Hz .. 20 kHz (31)


def noise_bands(P, hz, sr):
    """Third-octave band levels of a power spectrum P (bins may be NaN: left out, e.g. the
    partials' own bands; a band's power is scaled up for the bins it lost) -> (dB re the
    loudest band, total power). Bands above Nyquist (or empty) read -120 dB."""
    f = np.arange(len(P)) * hz
    lo, hi = NOISE_BANDS * 2 ** (-1 / 6.0), NOISE_BANDS * 2 ** (1 / 6.0)
    pw = np.zeros(len(NOISE_BANDS))
    for i, (a, b) in enumerate(zip(lo, hi)):
        m = (f >= a) & (f < b)
        if not m.any() or a >= sr / 2:
            continue
        v = P[m]
        ok = np.isfinite(v)
        if ok.sum() == 0:
            # every bin of the band is a partial's: the neighbours' level (interpolated below)
            pw[i] = np.nan
            continue
        pw[i] = float(v[ok].mean()) * m.sum()
    # bands lost to partials: the geometric mean of their neighbours
    for i in np.nonzero(np.isnan(pw))[0]:
        nb = [pw[j] for j in (i - 1, i + 1) if 0 <= j < len(pw) and np.isfinite(pw[j]) and pw[j] > 0]
        pw[i] = float(np.exp(np.mean(np.log(nb)))) if nb else 0.0
    total = float(pw.sum())
    top = pw.max() if pw.max() > 0 else 1.0
    db = np.where(pw > 0, 10 * np.log10(np.maximum(pw, 1e-30) / top), -120.0)
    return np.maximum(db, -120.0), total


def _display_spectrum(X, hz, sr, f_lo=20.0, points=480):
    """Magnitude spectrum in dB re its maximum on a log-frequency axis (max per bin)."""
    f_hi = min(sr / 2.0, 20000.0)
    edges = np.geomspace(f_lo, f_hi, points + 1)
    ref = float(X.max()) if X.max() > 0 else 1.0
    k = (edges / hz).astype(np.int64)
    out = np.empty(points)
    for i in range(points):
        a, b = k[i], max(k[i + 1], k[i] + 1)
        out[i] = X[min(a, len(X) - 1):min(b, len(X))].max() if a < len(X) else 0.0
    db = 20 * np.log10(np.maximum(out / ref, 1e-6))
    return {"f": np.sqrt(edges[:-1] * edges[1:]), "db": db}


def count_notes(env, dt, quiet_db=-24.0, loud_db=-12.0, min_gap=0.03):
    """Separate notes in an envelope: rises from below `quiet_db` to above `loud_db`
    (re its maximum) after at least `min_gap` s of quiet -> their start times (s)."""
    if not len(env) or env.max() <= 0:
        return []
    e = env / env.max()
    lo, hi = 10 ** (quiet_db / 20.0), 10 ** (loud_db / 20.0)
    starts, quiet_for, loud = [], min_gap, False
    for i, v in enumerate(e):
        if loud:
            if v < lo:
                loud, quiet_for = False, 0.0
        else:
            if v < lo:
                quiet_for += dt
            elif v > hi and quiet_for >= min_gap:
                loud = True
                starts.append(i * dt)
    return starts


# ---- the whole analysis ----------------------------------------------------------------------

def extract_timbre(source, sr=None, start=None, end=None, max_harmonics=40, fmin=30.0, fmax=4200.0,
                   max_seconds=20.0, name=None, overview=1200):
    """The timbre of a sound: a WAV path (or samples + `sr`), optionally only the part
    from `start` to `end` seconds. Without `end`, files longer than `max_seconds` are
    analysed over their first `max_seconds` (with a warning: choose a region).
    `fmin` / `fmax`: the pitch range searched (Hz). Returns the payload dict
    (to_json() serialises it)."""
    warnings = []
    if fmin < 10 or fmax <= fmin:
        raise ValueError("the pitch range needs 10 <= fmin < fmax")
    if isinstance(source, (str, os.PathLike)):
        path = os.fspath(source)
        info = W.wav_info(path)
        sr = info["sampleRate"]
        dur = info["duration"]
        t0 = 0.0 if start is None else min(max(float(start), 0.0), dur)
        if end is None and dur - t0 > max_seconds:
            t1 = t0 + max_seconds
            warnings.append(f"The file is {dur:.0f} s long: only {t0:.1f}-{t1:.1f} s was analysed. "
                            "Choose the part with one note (a region) for its timbre.")
        else:
            t1 = dur if end is None else min(max(float(end), t0), dur)
        x, _ = W.read_wav(path, t0, t1)
        mins, maxs = W.peaks(path, overview)
        key = file_md5(path)
        name = name or os.path.basename(path)
        if info["truncated"]:
            warnings.append("The file is shorter than its header says (an unfinished recording?): the samples present were used.")
        src = {"file": os.path.basename(path), "sampleRate": sr, "channels": info["channels"], "bits": info["bits"],
               "encoding": info["encoding"], "duration": dur, "frames": info["frames"]}
    else:
        if not sr:
            raise ValueError("samples need their sample rate (sr)")
        x = np.asarray(source, dtype=np.float32)
        if x.ndim == 1:
            x = x[:, None]
        dur = len(x) / float(sr)
        key = hashlib.md5(np.ascontiguousarray(x).tobytes()).hexdigest()
        cols = max(1, min(overview, len(x)))
        edges = (np.arange(cols + 1) * len(x)) // cols
        mono_all = x.mean(axis=1)
        mins = np.minimum.reduceat(mono_all, edges[:-1]) if len(x) else np.zeros(0)
        maxs = np.maximum.reduceat(mono_all, edges[:-1]) if len(x) else np.zeros(0)
        t0 = 0.0 if start is None else min(max(float(start), 0.0), dur)
        t1 = dur if end is None else min(max(float(end), t0), dur)
        x = x[int(round(t0 * sr)):int(round(t1 * sr))]
        name = name or "signal"
        src = {"file": None, "sampleRate": int(sr), "channels": int(x.shape[1]), "bits": 32, "encoding": "float",
               "duration": dur, "frames": int(round(dur * sr))}
    mono = x.astype(np.float64).mean(axis=1) if len(x) else np.zeros(0)
    if len(mono) < 0.02 * sr:
        raise TimbreError(f"{name}: the part analysed is too short ({len(mono) / sr * 1000:.0f} ms; at least 20 ms)")
    peak = float(np.max(np.abs(mono)))
    if peak < 1e-5:
        raise TimbreError(f"{name}: no sound in the part analysed (silence)")
    if np.max(np.abs(x)) >= 0.999:
        warnings.append("The recording clips (samples at full scale): the upper harmonics may be too strong.")

    # 1. pitch, over the loud part of the sound
    hop = max(1, int(round(sr / 1000.0)))
    tc, coarse = _rms_env(mono, sr, max(2, int(0.01 * sr)), hop)
    ip = int(np.argmax(coarse))
    loud = np.nonzero(coarse[ip:] < 0.3 * coarse[ip])[0]
    j1 = ip + (int(loud[0]) if len(loud) else len(coarse) - ip)
    i0, i1 = int(tc[ip] * sr), min(len(mono), int(tc[min(j1, len(tc) - 1)] * sr) + 1)
    i1 = min(max(i1, i0 + int(0.1 * sr)), len(mono), i0 + int(1.0 * sr))
    if i1 - i0 < int(0.1 * sr):                        # a short sound: the whole part
        i0, i1 = 0, len(mono)
    f0, conf, spread = _yin(mono, sr, fmin, min(fmax, 0.45 * sr), i0, i1)

    # 2. envelope: RMS over a whole number of periods (>= 3 ms), every ms; noise floor removed
    if f0:
        per = sr / f0
        win = int(round(per * max(1, math.ceil(0.003 * sr / per))))
    else:
        win = int(round(0.005 * sr))
    te, env = _rms_env(mono, sr, max(win, 2), hop)
    dt = hop / float(sr)
    floor = float(np.percentile(env, 5))
    if floor >= 0.1 * env.max():
        floor = 0.0
    env = np.sqrt(np.maximum(env * env - floor * floor, 0.0))
    level_peak = float(env.max())
    env_n = env / level_peak

    notes = count_notes(env_n, dt)
    if len(notes) > 1:
        warnings.append(f"The part analysed holds {len(notes)} notes (at {', '.join(f'{t0 + n:.1f}' for n in notes[:6])} s): "
                        "this is the timbre of the loudest. Choose a region with one note.")

    # 3. ADSR
    adsr = _adsr(env_n, dt, max(win, 2) / float(sr))
    if adsr["cutStart"]:
        warnings.append("The sound is already under way where the part analysed starts: the attack may be cut.")
    if not adsr["complete"]:
        warnings.append("The sound has not died away where the part analysed ends: its release is estimated.")

    # 4. harmonics, on the steady part
    on, A, D, gate = adsr["onset"], adsr["attack"], adsr["decay"], adsr["gate"]
    if adsr["sustained"]:
        w0 = on + A + min(0.3 * D, 0.5)
        w1 = on + gate if adsr["releaseMeasured"] else len(mono) / sr
        if w1 - w0 < 0.06:
            w0 = on + A
    else:
        w0 = on + A + 0.005
        w1 = on + A + min(max(0.25 * D, 0.06), 0.5)
    need = max(0.05, 16.0 / f0) if f0 else 0.05        # enough periods to resolve the partials
    if w1 - w0 > 1.0:                                   # at most 1 s, from the middle of the steady part
        mid = 0.5 * (w0 + w1)
        w0, w1 = mid - 0.5, mid + 0.5
    if w1 - w0 < need:
        w1 = w0 + need
    w0, w1 = max(0.0, w0), min(len(mono) / sr, w1)
    if w1 - w0 < need:
        w0 = max(0.0, w1 - need)
    seg = mono[int(w0 * sr):int(w1 * sr)]
    pitch, harm, feats = None, {"n": [], "freq": [], "amp": []}, {}
    noise = {"f": NOISE_BANDS, "db": np.full(len(NOISE_BANDS), -120.0), "level": -90.0}
    if f0:
        harm, f0r, B, (X, hz), hnr = _harmonics(seg, sr, f0, max_harmonics, 20000.0, spread)
        if not any(a > 0 for a in harm["amp"]):            # a pitch, but no partial stands out: noise after all
            f0, harm = None, {"n": [], "freq": [], "amp": []}
    if f0:
        midi = 69 + 12 * math.log2(f0r / 440.0)
        pitch = {"f0": f0r, "midi": midi, "note": note_name(midi), "cents": 100 * (midi - round(midi)),
                 "confidence": conf, "inharmonicity": B, "spread": spread}
        amp = np.array(harm["amp"])
        fr = np.array(harm["freq"])
        hn = np.array(harm["n"])
        if amp.sum() > 0:
            cen = float(np.sum(fr * amp) / np.sum(amp))
            odd, even = float(np.sum(amp[(hn % 2 == 1) & (hn >= 3)] ** 2)), float(np.sum(amp[hn % 2 == 0] ** 2))
            oe = None if odd == even == 0 else (60.0 if even == 0 else (-60.0 if odd == 0 else
                                                                        float(np.clip(10 * math.log10(odd / even), -60, 60))))
            feats = {"centroid": cen, "brightness": cen / f0r, "oddEven": oe,
                     "hnr": float(np.clip(hnr["hnr"], -20, 80)) if hnr else None, "noise": hnr["noise"] if hnr else None,
                     "partials": int((amp > 0).sum())}
        harm["db"] = [None if a <= 0 else 20 * math.log10(a) for a in harm["amp"]]
        if hnr:
            db, pn = noise_bands(hnr["residual"], hz, sr)
            noise = {"f": NOISE_BANDS, "db": db,
                     "level": float(np.clip(10 * math.log10(max(pn, 1e-30) / max(hnr["harmonicPower"], 1e-30)), -90, 30))}
    else:
        warnings.append("No pitch found: this sound is not a steady note (noise, a chord or a drum?). "
                        "Its envelope and spectrum are shown; it has no harmonics to play.")
        Lw = len(seg)
        w = np.hanning(Lw)
        N = _next_pow2(4 * Lw)
        X = np.abs(np.fft.rfft(seg * w, N)) * (2.0 / np.sum(w))
        hz = sr / float(N)
        f = np.arange(len(X)) * hz
        feats = {"centroid": float(np.sum(f * X) / np.sum(X)) if X.sum() > 0 else None, "brightness": None,
                 "oddEven": None, "hnr": None, "noise": None, "partials": 0}
        harm["db"] = []
        db, _pn = noise_bands(X * X, hz, sr)
        noise = {"f": NOISE_BANDS, "db": db, "level": 0.0}           # the sound is its noise
    rms = float(np.sqrt(np.mean(seg * seg))) if len(seg) else 0.0
    feats["level"] = 20 * math.log10(rms) if rms > 0 else -120.0
    spec = _display_spectrum(X, hz, sr)

    # envelope for drawing: at most 1500 points
    q = max(1, int(math.ceil(len(env_n) / 1500.0)))
    m = len(env_n) // q
    env_d = env_n[:m * q].reshape(m, q).mean(axis=1) if m else env_n
    out = {
        "format": FORMAT,
        "version": VERSION,
        "key": key,
        "name": name,
        "source": src,
        "region": {"start": t0, "end": t1, "whole": bool(t0 <= 0 and t1 >= dur - 1e-9)},
        "pitch": pitch,
        "harmonics": harm,
        "adsr": dict(adsr, onset=t0 + adsr["onset"]),     # onset: in the file's time
        "envelope": {"t0": t0 + q * dt / 2 - dt / 2, "dt": q * dt, "a": env_d, "floor": floor / level_peak,
                     "peakDb": 20 * math.log10(level_peak) if level_peak > 0 else -120.0},
        "spectrum": spec,
        "noise": noise,
        "features": feats,
        "wave": {"min": mins, "max": maxs, "dt": dur / max(len(mins), 1)},
        "analysis": {"window": [t0 + w0, t0 + w1], "maxHarmonics": int(max_harmonics), "fmin": float(fmin),
                     "fmax": float(fmax)},
        "warnings": warnings,
    }
    return out


# ---- JSON -------------------------------------------------------------------------------------

def _sig(x, digits):
    """Round to `digits` significant digits (None for NaN / inf)."""
    if x is None:
        return None
    x = float(x)
    if not math.isfinite(x):
        return None
    if x == 0:
        return 0.0
    return round(x, digits - 1 - int(math.floor(math.log10(abs(x)))))


def _fixed(x, places):
    if x is None:
        return None
    x = float(x)
    return round(x, places) if math.isfinite(x) else None


# numbers: significant digits, or fixed decimals where the scale is known
_ROUND = {
    ("source", "duration"): ("fixed", 6), ("region", "start"): ("fixed", 6), ("region", "end"): ("fixed", 6),
    ("pitch",): ("sig", 7), ("adsr",): ("sig", 5), ("features",): ("sig", 5),
    ("harmonics", "freq"): ("sig", 7), ("harmonics", "amp"): ("sig", 5), ("harmonics", "db"): ("fixed", 2),
    ("envelope", "a"): ("fixed", 4), ("envelope",): ("sig", 7), ("spectrum", "f"): ("sig", 5),
    ("spectrum", "db"): ("fixed", 1), ("wave", "min"): ("fixed", 4), ("wave", "max"): ("fixed", 4),
    ("noise", "f"): ("sig", 4), ("noise", "db"): ("fixed", 1), ("noise", "level"): ("fixed", 1), ("sweep",): ("sig", 4),
    ("wave",): ("sig", 7), ("analysis",): ("sig", 7),
}


def _clean(o, path=()):
    rule = _ROUND.get(path) or (_ROUND.get(path[:1]) if path else None)
    if isinstance(o, dict):
        return {k: _clean(v, path + (k,)) for k, v in o.items()}
    if isinstance(o, np.ndarray):
        o = o.tolist()
    if isinstance(o, (list, tuple)):
        return [_clean(v, path) for v in o]
    if isinstance(o, (bool, np.bool_)):
        return bool(o)
    if isinstance(o, (int, np.integer)):
        return int(o)
    if isinstance(o, (float, np.floating)):
        kind, n = rule or ("sig", 7)
        return _fixed(o, n) if kind == "fixed" else _sig(o, n)
    return o


def to_json(timbre, pretty=False, **extra):
    """The payload as JSON text (numbers rounded; NaN -> null). `extra` members
    (e.g. audio=...) are added at the end."""
    import json
    d = _clean(timbre)
    d.update(extra)
    if pretty:
        return json.dumps(d, indent=1, ensure_ascii=False)
    return json.dumps(d, separators=(",", ":"), ensure_ascii=False)
