"""uv run python test_generate.py — generate.py 의 순수 함수 빠른 점검."""
from generate import norm_doi, norm_title, venue_abbr

assert venue_abbr("Advanced Functional Materials") == "AFM"
assert venue_abbr("ACS Applied Electronic Materials") == "ACS AEM"
assert venue_abbr("Light: Science & Applications") == "LSA"
assert venue_abbr("Current Opinion in Solid State and Materials Science") == "COSSMS"
assert venue_abbr("npj Nanophotonics") == "npj Nanophotonics"  # 짧으면 그대로

assert norm_doi("doi: 10.1002/adfm.202412901") == "10.1002/adfm.202412901"
assert norm_doi("doi.org/10.48550/arXiv.2610.41887") == "10.48550/arXiv.2610.41887"
assert norm_doi("https://dx.doi.org/10.1038/x/") == "10.1038/x"
assert norm_doi(float("nan")) is None

assert norm_title("From 2D to 3D: a view") == norm_title("from 2d to 3d A View")
print("ok")
