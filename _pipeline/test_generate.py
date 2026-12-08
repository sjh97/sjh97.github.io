"""uv run python test_generate.py — generate.py 의 순수 함수 빠른 점검."""
import tempfile
from pathlib import Path

import generate
from generate import PHONE, find_preview, norm_doi, norm_title


assert norm_doi("doi: 10.1002/adfm.202412901") == "10.1002/adfm.202412901"
assert norm_doi("doi.org/10.48550/arXiv.2610.41887") == "10.48550/arXiv.2610.41887"
assert norm_doi("https://dx.doi.org/10.1038/x/") == "10.1038/x"
assert norm_doi(float("nan")) is None

assert norm_title("From 2D to 3D: a view") == norm_title("from 2d to 3d A View")
line = "Phone: +82-10-1234-5678 / Email: a@b.kr"
assert PHONE.sub(" ", line).strip() == "Email: a@b.kr"
assert PHONE.sub(" ", "Email: a@b.kr").strip() == "Email: a@b.kr"
with tempfile.TemporaryDirectory() as d:
    generate.PREVIEW_DIR = Path(d)
    for n in ["Electrically.png", "Electrically Tunable.png", "adfm.202412901.jpg", "그림.png"]:
        (Path(d) / n).touch()
    assert find_preview(None, "Electrically Tunable Metasurfaces for Beam Splitting") == "Electrically Tunable.png"
    assert find_preview(None, "Electrically switchable dual-focus metalens") == "Electrically.png"
    assert find_preview("10.1002/adfm.202412901", "Investigating Static") == "adfm.202412901.jpg"
    assert find_preview("10.1/x", "Learning Nonlocal Interactions") is None   # 한글 파일명이 아무 논문에나 붙지 않음
print("ok")
