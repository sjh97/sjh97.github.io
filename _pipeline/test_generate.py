"""uv run python test_generate.py — generate.py 의 순수 함수 빠른 점검."""
from generate import PHONE, norm_doi, norm_title


assert norm_doi("doi: 10.1002/adfm.202412901") == "10.1002/adfm.202412901"
assert norm_doi("doi.org/10.48550/arXiv.2610.41887") == "10.48550/arXiv.2610.41887"
assert norm_doi("https://dx.doi.org/10.1038/x/") == "10.1038/x"
assert norm_doi(float("nan")) is None

assert norm_title("From 2D to 3D: a view") == norm_title("from 2d to 3d A View")
line = "Phone: +82-10-1234-5678 / Email: a@b.kr"
assert PHONE.sub(" ", line).strip() == "Email: a@b.kr"
assert PHONE.sub(" ", "Email: a@b.kr").strip() == "Email: a@b.kr"
print("ok")
