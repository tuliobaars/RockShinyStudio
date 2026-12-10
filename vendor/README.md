# vendor/

`demucs/` — [Demucs](https://github.com/adefossez/demucs) v4.1.0 (Hybrid Transformer Demucs),
by Alexandre Défossez / Meta Platforms, Inc., under the MIT license ([demucs/LICENSE](demucs/LICENSE)),
unmodified. RockShiny Studio (`rockshiny_studio/stems.py`) uses its model code to split songs
into stems (`htdemucs_ft`: drums, bass, vocals, other; `htdemucs_6s`: guitar, piano) when PyTorch and the
model's weights are there:

    pip install torch einops julius pyyaml tqdm
    # the weights: models/demucs/ in the project (htdemucs_ft: f7e0c4bc, d12395a8, 92cfc3b6,
    # 04573f0d .th files; htdemucs_6s: 5c90dfd2), or ROCKSHINY_DEMUCS_REPO; else Demucs downloads them
    python3 -m rockshiny_studio build --only songs --engine demucs Only the inference code is used (`apply`,
`pretrained`, `htdemucs`, …); the training code is here as it came.
