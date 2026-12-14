"""
rockshiny_studio -- RockShiny Studio's Python side (numpy; FFmpeg for compressed audio;
PyTorch for Demucs, optional): songs taken apart into stems that add up to them, sampler
presets made of their own notes, the standard instruments of the library modelled and
recorded note by note, riffs.

  from rockshiny_studio import load_audio, decompose, extract_timbre, separate_stems
  a = decompose("song.mp3")                       # lanes (stems): bass, chords, lead, drums... + presets, tempo
  st = separate_stems("song.mp3", engine="demucs")   # stems only (Demucs, or engine="dsp": numpy)
  t = extract_timbre("cello-A2.wav")              # one note: pitch, harmonics (FFT), ADSR, noise
  x, sr = load_audio("song.m4a", mono=True)       # any audio file (FFmpeg decodes it)

Modules: audio_io (audio in / out: MP3, M4A, WAV ...), wav (WAV without FFmpeg), timbre
(measuring one sound), separate (STFT, HPSS, multi-pitch, comb isolation), instruments
(notes and drum hits in a mix), stems (stems that add up to the song: Demucs or numpy),
decompose (a song -> lanes + presets), sampler (sampler presets; the reference sampler),
stdlib + stdlib_extra (the standard instruments), riffs + riff_library (riffs and licks;
a song's beat and riffs), build (the library),
jobs + server (taking songs apart for the page), presets + synth (the measured-timbre model:
a sound's harmonics and envelope played by an additive synth), cli (python3 -m rockshiny_studio).
"""
from .wav import WavError, peaks, read_wav, wav_info, write_wav
from .synth import adsr_level, harmonic_amps, partial_levels, render, render_preset, shaped_noise, spectral_envelope, tone
from .timbre import FORMAT, VERSION, TimbreError, extract_timbre, file_md5, note_name, to_json

VERSION = "0.5.0"
__all__ = ["WavError", "TimbreError", "FORMAT", "VERSION", "read_wav", "write_wav", "wav_info", "peaks",
           "extract_timbre", "to_json", "file_md5", "note_name", "adsr_level", "harmonic_amps", "partial_levels",
           "spectral_envelope", "render", "render_preset", "shaped_noise", "tone", "extract_instruments", "preset_from_timbre",
           "load_audio", "encode_mp3", "audio_info", "decompose", "sampler_preset", "render_sampler", "separate_stems"]
__version__ = VERSION


def __getattr__(name):                     # (heavier modules, imported when asked for)
    if name == "extract_instruments":
        from .instruments import extract_instruments
        return extract_instruments
    if name == "preset_from_timbre":
        from .presets import preset_from_timbre
        return preset_from_timbre
    if name in ("load_audio", "encode_mp3", "audio_info"):
        from . import audio_io
        return getattr(audio_io, name)
    if name == "separate_stems":
        from .stems import separate
        return separate
    if name == "decompose":
        from .decompose import decompose
        return decompose
    if name in ("sampler_preset", "render_sampler"):
        from . import sampler
        return getattr(sampler, name)
    raise AttributeError(name)
