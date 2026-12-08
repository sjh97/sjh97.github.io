#!/usr/bin/env python3
"""
information.xlsx (CV 마스터 데이터) → al-folio 콘텐츠 자동 생성기.

생성물:
  _bibliography/papers.bib      (논문 — Publications 페이지)
  _data/cv_sections.yml         (CV 페이지: 학력/수상/장학금/학회/특허/강의/리뷰/언론)
  _data/socials.yml             (소셜 아이콘)
  _news/*.md                    (언론 보도·논문·학회 발표·소속 → 소식 피드)
  _pages/about.md               (자기소개 + 연구 관심사)

데이터 출처:
  - cache/information.xlsx       (OneDrive 에서 rclone 으로 동기화됨)
  - profile.yml                  (엑셀에 없는 사이트 전용 정보 — OneDrive 홈페이지/profile.yml 에서 동기화)
  - assets/img/publication_preview/  (논문 그림 — OneDrive 그림 폴더에서 동기화)

직접 실행:  uv run generate.py   (cache/information.xlsx 가 있어야 함)
보통은 update.sh 가 동기화 → 생성 → 커밋/푸시까지 처리합니다.
"""
from __future__ import annotations

import json
import re
import sys
import urllib.request
from pathlib import Path

import pandas as pd
import pymupdf
import yaml

HERE = Path(__file__).resolve().parent
REPO = HERE.parent
XLSX = HERE / "cache" / "information.xlsx"
PROFILE = HERE / "profile.yml"
PREVIEW_DIR = REPO / "assets" / "img" / "publication_preview"   # update.sh 가 OneDrive 그림 폴더를 여기로 동기화
TODAY = pd.Timestamp.today().normalize()

MONTHS = {m: i for i, m in enumerate(
    ["", "January", "February", "March", "April", "May", "June",
     "July", "August", "September", "October", "November", "December"], start=0)}


# ----------------------------------------------------------------------------- helpers
def clean(v):
    """NaN / 빈 문자열 → None, 그 외엔 strip 된 값."""
    if v is None:
        return None
    if isinstance(v, float) and pd.isna(v):
        return None
    try:
        if pd.isna(v):
            return None
    except (TypeError, ValueError):
        pass
    if isinstance(v, str):
        v = v.strip()
        return v or None
    return v


def as_int(v):
    v = clean(v)
    if v is None:
        return None
    try:
        return int(float(v))
    except (TypeError, ValueError):
        return str(v)


def split_names(v):
    """쉼표로 구분된 저자/발명자 문자열 → 정리된 이름 리스트."""
    v = clean(v)
    if not v:
        return []
    return [n.strip().rstrip("*†").strip() for n in str(v).split(",") if n.strip()]


def fmt_ym(v):
    v = clean(v)
    if v is None:
        return None
    try:
        return pd.to_datetime(v).strftime("%Y.%m")
    except (ValueError, TypeError):
        return str(v)


def bib_escape(s: str) -> str:
    """BibTeX 자유 텍스트 필드용 최소 이스케이프 (URL/DOI 에는 쓰지 말 것)."""
    return (str(s).replace("\\", "")
            .replace("&", r"\&").replace("%", r"\%")
            .replace("#", r"\#").replace("_", r"\_"))


def load_profile() -> dict:
    with open(PROFILE, encoding="utf-8") as f:
        return yaml.safe_load(f) or {}


def load_sheets() -> dict[str, pd.DataFrame]:
    if not XLSX.exists():
        sys.exit(f"[오류] {XLSX} 가 없습니다. 먼저 update.sh 로 OneDrive 에서 동기화하세요.")
    xl = pd.ExcelFile(XLSX)
    return {s: xl.parse(s) for s in xl.sheet_names}


# ----------------------------------------------------------------------------- bib
def make_bib_key(authors, year, title, used):
    surname = "anon"
    if authors:
        surname = re.sub(r"[^A-Za-z]", "", authors[0].split()[-1]).lower() or "anon"
    word = ""
    for tok in re.findall(r"[A-Za-z]+", title or ""):
        if len(tok) > 2:
            word = tok.lower()
            break
    base = f"{surname}{year or ''}{word}"
    key = base
    i = 0
    while key in used:
        i += 1
        key = base + chr(ord("a") + i)
    used.add(key)
    return key


def norm_doi(v):
    doi = clean(v)
    if not doi:
        return None
    doi = re.sub(r"(?i)^doi:\s*", "", str(doi).strip())               # "doi: 10.x" 접두 제거
    doi = re.sub(r"(?i)^\s*(https?://)?(dx\.)?doi\.org/", "", doi)      # "doi.org/10.x" 접두 제거
    return doi.strip().rstrip("/")


def find_preview(doi, title):
    """그림 폴더에서 파일명이 논문 제목의 앞부분(예: 'Locally resonant.png')이거나 DOI 뒷부분을 포함하는 그림.
    여러 개가 맞으면 가장 긴 파일명(= 더 구체적인 것)."""
    if not PREVIEW_DIR.is_dir():
        return None
    t, tail = norm_title(title), (doi or "").split("/", 1)[-1].lower()
    hits = [f for f in PREVIEW_DIR.iterdir()
            if (len(norm_title(f.stem)) >= 3 and t.startswith(norm_title(f.stem)))
            or (tail and tail in f.name.lower())]
    return max(hits, key=lambda f: len(f.stem)).name if hits else None


def norm_title(s) -> str:
    return re.sub(r"[^a-z0-9]", "", str(s).lower())


def load_scholar_ids() -> dict[str, str]:
    """_data/citations.yml (GitHub Action 이 주기적으로 갱신) → {정규화된 제목: scholar 논문 ID}."""
    p = REPO / "_data" / "citations.yml"
    if not p.exists():
        return {}
    papers = (yaml.safe_load(p.read_text(encoding="utf-8")) or {}).get("papers") or {}
    return {norm_title(v.get("title", "")): k.split(":")[-1] for k, v in papers.items()}


def build_bib(pub_df: pd.DataFrame, selected_dois: set[str], owner: str) -> str:
    used: set[str] = set()
    entries = []
    scholar_ids = load_scholar_ids()
    missing_fig, used_fig = [], []
    for _, row in pub_df.iterrows():
        title = clean(row.get("제목"))
        if not title:
            continue
        co_first = split_names(row.get("공동 1저자"))
        others = split_names(row.get("그외 저자"))
        corr = split_names(row.get("교신 저자"))
        # 공동 1저자가 2명 이상이면 각 이름에 * (테마가 위첨자로 표시, 본인 이름 강조도 유지됨)
        starred = [n + "*" for n in co_first] if len(co_first) > 1 else co_first
        authors = starred + others + corr
        year = as_int(row.get("연도"))
        journal = clean(row.get("저널명"))
        volume = as_int(row.get("Volume"))
        pages = clean(row.get("페이지"))
        doi = norm_doi(row.get("doi"))
        impact = clean(row.get("IF"))

        if pages:
            pages = re.sub(r"^(\d+)\s*-\s*(\d+)$", r"\1--\2", str(pages))

        key = make_bib_key(authors, year, title, used)

        info = []
        if impact is not None and str(impact) not in ("-", "Pending", "0"):
            try:
                info.append(f"IF {float(impact):g}")
            except (TypeError, ValueError):
                pass
        if len(co_first) > 1:
            info.append("* equal contribution")

        lines = [f"@article{{{key},"]
        lines.append("  bibtex_show = {true},")
        if journal:
            lines.append("  abbr        = {" + bib_escape(journal) + "},")  # 논문 왼쪽 배지
        preview = find_preview(doi, title)
        if preview:
            lines.append(f"  preview     = {{{preview}}},")
            used_fig.append(preview)
        else:
            missing_fig.append(" ".join(str(title).split()[:3]))
        sid = scholar_ids.get(norm_title(title))
        if sid:
            lines.append(f"  google_scholar_id = {{{sid}}},")
        lines.append("  title       = {" + "{" + bib_escape(title) + "}" + "},")
        if authors:
            lines.append("  author      = {" + " and ".join(authors) + "},")
        if journal:
            lines.append("  journal     = {" + bib_escape(journal) + "},")
        if volume is not None:
            lines.append(f"  volume      = {{{volume}}},")
        if pages:
            lines.append(f"  pages       = {{{pages}}},")
        if year is not None:
            lines.append(f"  year        = {{{year}}},")
        if doi:
            lines.append(f"  doi         = {{{doi}}},")   # 테마가 DOI 버튼을 만듦
            lines.append(f"  url         = {{https://doi.org/{doi}}},")
            if doi.lower().startswith("10.48550/arxiv."):
                lines.append(f"  arxiv       = {{{doi.split('.', 2)[-1]}}},")
        if info:
            lines.append("  additional_info = {<br><i>" + " · ".join(info) + "</i>},")
        # 대표 논문 = 본인이 (공동) 1저자인 논문 + profile.yml 의 selected_dois
        if (doi and doi in selected_dois) or owner in co_first:
            lines.append("  selected    = {true},")
        lines.append("}")
        entries.append("\n".join(lines))
    if missing_fig:
        print(f"   ℹ 그림 없는 논문 {len(missing_fig)}편 — 제목 앞부분을 파일명으로 그림 폴더에 두세요 (예: 'Locally resonant.png'): "
              + " / ".join(missing_fig))
    for f in sorted({f for f in used_fig if used_fig.count(f) > 1}):
        print(f"   ⚠ 그림 '{f}' 이 논문 여러 편에 붙었습니다 — 파일명에 제목 단어를 더 넣으세요.")
    return "---\n---\n\n" + "\n\n".join(entries) + "\n"


def positions(data):
    """Education 시트 → 소속 목록 (뉴스, about 부제목용)."""
    out = []
    for _, r in data.get("Education", pd.DataFrame()).iterrows():
        start = pd.to_datetime(r.get("시작연도"), errors="coerce")
        if pd.isna(start):
            continue
        deg = clean(r.get("학위")) or ""
        visit = "visiting" in deg.lower()
        out.append({"degree": deg, "visit": visit,
                    "role": deg if visit else f"{deg} Student",
                    "dept": clean(r.get("학과")) or "", "inst": clean(r.get("소속")) or "",
                    "advisor": clean(r.get("지도교수")), "start": start,
                    "end": pd.to_datetime(r.get("졸업연도"), errors="coerce")})
    return out


# ----------------------------------------------------------------------------- cv sections
def sec(title, items, note=None):
    s = {"title": title, "items": items}
    if note:
        s["note"] = note
    return s


def build_cv_sections(data, profile) -> dict:
    sections = []

    # Education
    if "Education" in data:
        df = data["Education"].copy()
        df["_present"] = df["졸업연도"].isna()
        df = df.sort_values(by=["_present", "시작연도"], ascending=[False, False])
        degrees, visits = [], []
        for _, r in df.iterrows():
            start = fmt_ym(r.get("시작연도")) or ""
            end = fmt_ym(r.get("졸업연도")) or "Present"
            degree = clean(r.get("학위")) or ""
            dept = clean(r.get("학과")) or ""
            inst = clean(r.get("소속")) or ""
            country = clean(r.get("국가"))
            advisor = clean(r.get("지도교수"))
            is_visit = "visiting" in degree.lower()
            main = f"**{degree}**, {dept}, {inst}" if is_visit else f"**{degree}** in {dept}, {inst}"
            if country:
                main += f" ({country})"
            item = {"date": f"{start} – {end}", "main": main}
            if advisor:
                item["sub"] = f"{'Host' if is_visit else 'Advisor'}: {advisor}"
            (visits if is_visit else degrees).append(item)
        sections.append(sec("Education", degrees))
        if visits:
            sections.append(sec("Research Experience", visits))

    # Skills (profile.yml)
    skills = profile.get("skills") or []
    if skills:
        items = [{"main": f"**{s.get('category','')}** — {s.get('items','')}"} for s in skills]
        sections.append(sec("Skills", items))

    # Awards & Scholarship
    if "Award & Scholarship" in data:
        df = data["Award & Scholarship"].copy().sort_values(by="연도", ascending=False)
        awards, scholarships = [], []
        for _, r in df.iterrows():
            cls = clean(r.get("구분"))
            name = clean(r.get("수상명/장학금명")) or ""
            inst = clean(r.get("기관"))
            country = clean(r.get("국가"))
            year = as_int(r.get("연도"))
            end_year = as_int(r.get("연도끝"))
            amount = clean(r.get("장학금 금액"))
            tail = ", ".join(x for x in [inst, country] if x)
            main = f"**{name}**" + (f", {tail}" if tail else "")
            if cls == "장학금":
                date = f"{year} – {end_year}" if end_year else f"{year}"
                if amount:
                    main += f" ({amount})"
                scholarships.append({"date": date, "main": main})
            else:
                awards.append({"date": f"{year}", "main": main})
        if awards:
            sections.append(sec("Awards & Honors", awards))
        if scholarships:
            sections.append(sec("Scholarships", scholarships))

    # Conferences
    confs = conference_rows(data)
    if confs:
        items = []
        for r, pres in confs:
            loc = ", ".join(x for x in [clean(r.get("도시")), clean(r.get("국가"))] if x)
            item = {"date": f"{clean(r.get('월')) or ''} {as_int(r.get('연도'))}".strip(),
                    "main": (clean(r.get("학회명")) or "") + (f", {loc}" if loc else "")}
            if pres:
                item["sub"] = "<br>".join(
                    (f"**[{k[0].upper()}]** " if k else "") + f"*{t}*" for k, t in pres)
            items.append(item)
        sections.append(sec("Conference Presentations", items, note="[O]: Oral, [P]: Poster"))

    # Patents
    if "Patent" in data:
        df = data["Patent"].copy().sort_values(by="출원(등록)일자", ascending=False)
        items = []
        for _, r in df.iterrows():
            invs = split_names(r.get("전체발명자명"))
            invs = ["**Jehyeon Shin**" if n == "Jehyeon Shin" else n for n in invs]
            title = clean(r.get("특허명")) or ""
            number = clean(r.get("출원(등록)번호")) or ""
            date = fmt_ym(r.get("출원(등록)일자")) or ""
            status = "Pending" if clean(r.get("출원/등록")) == "출원" else "Registered"
            loc = "Domestic" if clean(r.get("국내/국제")) == "Korea" else "International"
            numlabel = "Application No." if status == "Pending" else "Registration No."
            sub = f"{', '.join(invs)} · {numlabel} {number} · {loc}, {status}"
            items.append({"date": date, "main": title, "sub": sub})
        sections.append(sec("Patents", items))

    # Teaching
    if "TA" in data:
        df = data["TA"].copy().sort_values(by="학기", ascending=False)
        items = []
        for _, r in df.iterrows():
            sem = clean(r.get("학기")) or ""
            code = clean(r.get("학수번호")) or ""
            course = clean(r.get("교과목명")) or ""
            items.append({"date": str(sem),
                          "main": f"{course} ({code})",
                          "sub": "Teaching Assistant"})
        sections.append(sec("Teaching", items))

    # Peer Review
    if "Peer review" in data:
        df = data["Peer review"]
        counts: dict[str, int] = {}
        for _, r in df.iterrows():
            journal = clean(r.get("저널명"))
            status = clean(r.get("ORCID"))
            if not journal:
                continue
            counts.setdefault(journal, 0)
            if status and str(status).lower() == "verified":
                counts[journal] += 1
        items = []
        for journal, n in sorted(counts.items(), key=lambda x: (-x[1], x[0])):
            plural = "s" if n != 1 else ""
            items.append({"main": f"**{journal}** — {n} review{plural}"})
        if items:
            sections.append(sec("Professional Service", items,
                                note="Journal peer review (verified by ORCID)"))

    # Press & Broadcast
    press_groups = group_press(data)
    if press_groups:
        items = []
        for desc, outlets, d in press_groups:
            links = ", ".join(f"[{name}]({url})" if url else name for name, url in outlets)
            items.append({"date": d.strftime("%Y.%m") if d is not None else "",
                          "main": f'"{desc}"', "sub": links})
        sections.append(sec("Press & Broadcast", items))

    return {"sections": sections}


# ----------------------------------------------------------------------------- press / news
def group_press(data):
    """Press & Broadcast → [(대표설명, [(영문매체, url), ...], 최신 보도일 Timestamp|None), ...] 최신순."""
    if "Press & Broadcast" not in data:
        return []
    df = data["Press & Broadcast"].copy()
    df = df.dropna(subset=["대표설명"])
    df["_d"] = pd.to_datetime(df["보도게재일자"], errors="coerce")
    groups: dict[str, dict] = {}
    for _, r in df.iterrows():
        key = clean(r.get("대표설명"))
        if not key:
            continue
        outlet = clean(r.get("보도 및 게재처 (영문)")) or clean(r.get("보도 및 게재처")) or ""
        url = clean(r.get("URL"))
        d = r.get("_d")
        g = groups.setdefault(key, {"outlets": {}, "dates": []})
        if outlet:
            g["outlets"][outlet] = url  # 중복 매체는 마지막 URL 유지
        if pd.notna(d):
            g["dates"].append(d)
    out = [(desc, sorted(g["outlets"].items()), max(g["dates"]) if g["dates"] else None)
           for desc, g in groups.items()]
    out.sort(key=lambda x: (x[2] is not None, x[2]), reverse=True)
    return out


def conference_rows(data):
    """Conference 시트 → [(row, [(종류, 제목), ...]), ...] 최신순, 발표는 Oral 먼저.
    발표1, 발표2, ... 와 바로 오른쪽 '종류' 열을 짝지음 (generate CV.ipynb 와 동일)."""
    if "Conference" not in data:
        return []
    df = data["Conference"].copy()
    df["_m"] = df["월"].map(lambda x: MONTHS.get(str(clean(x)), 0))
    df = df.sort_values(by=["연도", "_m"], ascending=[False, False])
    cols = list(df.columns)
    pairs = [(c, cols[cols.index(c) + 1]) for c in cols
             if re.fullmatch(r"발표\d+", str(c)) and cols.index(c) + 1 < len(cols)]
    out = []
    for _, r in df.iterrows():
        pres = []
        for tcol, kcol in pairs:
            title = clean(re.sub(r"_x000[BbDdAa]_|\s+", " ", str(clean(r.get(tcol)) or "")))
            if title:
                pres.append((str(clean(r.get(kcol)) or ""), title))
        pres.sort(key=lambda x: 0 if x[0].lower() == "oral" else 1)
        out.append((r, pres))
    return out


def pub_date(doi, year):
    """논문 온라인 게재일 (doi.org 메타데이터). 실패 시 arXiv ID 의 YYMM, 그래도 없으면 그 해 1월 1일."""
    try:
        req = urllib.request.Request(f"https://doi.org/{doi}",
                                     headers={"Accept": "application/vnd.citationstyles.csl+json"})
        with urllib.request.urlopen(req, timeout=15) as r:
            meta = json.load(r)
        parts = (meta.get("published-online") or meta.get("issued") or {}).get("date-parts", [[None]])[0]
        if len(parts) >= 2 and parts[0]:
            return pd.Timestamp(parts[0], parts[1], parts[2] if len(parts) > 2 else 1)
    except Exception:  # 네트워크/메타데이터 문제 → 아래 대체값
        pass
    m = re.search(r"arxiv\.(\d{2})(\d{2})\.", doi, re.I)
    if m:
        return pd.Timestamp(2000 + int(m[1]), int(m[2]), 1)
    return pd.Timestamp(int(year), 1, 1) if isinstance(year, int) else None


def slugify(s: str) -> str:
    s = re.sub(r"[^A-Za-z0-9]+", "-", s).strip("-").lower()
    return s[:60] or "item"


def write_news(data, owner):
    """엑셀 → _news/ 소식: 언론 보도, 논문 게재, 학회 발표, 새 소속(박사과정·방문연구).
    수상/장학금은 엑셀에 연도만 있어 제외. 미래 날짜 소식은 그 날짜가 지나야 사이트에 나타남 (Jekyll 기본)."""
    news_dir = REPO / "_news"
    for f in list(news_dir.glob("press-*.md")) + list(news_dir.glob("auto-*.md")):
        f.unlink()
    items = []  # (prefix, date, title|None, body)

    for desc, outlets, d in group_press(data):
        if d is not None:
            links = ", ".join(f"[{name}]({url})" if url else name for name, url in outlets)
            items.append(("press", d, f'Press coverage: "{desc}"',
                          f"Our work *{desc}* was featured in {links}."))

    if "Publication" in data:
        for _, r in data["Publication"].iterrows():
            title, doi = clean(r.get("제목")), norm_doi(r.get("doi"))
            if not title or not doi:
                continue
            journal = clean(r.get("저널명")) or ""
            d = pub_date(doi, as_int(r.get("연도")))
            if d is None:
                continue
            where = "New preprint on arXiv" if "arxiv" in journal.lower() else f"New paper in *{journal}*"
            first = " (co-first author)" if owner in split_names(r.get("공동 1저자")) else ""
            items.append(("auto", d, None, f"{where}{first}: [{title}](https://doi.org/{doi})"))

    for r, pres in conference_rows(data):
        month, year = MONTHS.get(str(clean(r.get("월"))), 0), as_int(r.get("연도"))
        if not pres or not month or not isinstance(year, int):
            continue
        loc = ", ".join(x for x in [clean(r.get("도시")), clean(r.get("국가"))] if x)
        talks = "; ".join(f"{k.lower() or 'talk'}: *{t}*" for k, t in pres)
        items.append(("auto", pd.Timestamp(year, month, 1), None,
                      f"**{clean(r.get('학회명'))}** ({loc}) — {talks}"))

    for p in positions(data):
        if not p["degree"].startswith("B."):
            who = f" ({'host' if p['visit'] else 'advisor'}: Prof. {p['advisor']})" if p["advisor"] else ""
            items.append(("auto", p["start"], None,
                          f"Started as **{p['role']}** at {p['dept']}, {p['inst']}{who}."))

    for prefix, d, title, body in items:
        fm = {"layout": "post", "date": d.date(), "inline": title is None,
              "related_posts": False}
        if title:
            fm["title"] = title
        slug = slugify(title.removeprefix("Press coverage: ") if title  # 기존 보도 URL 유지
                       else re.sub(r"\(https?://[^)]*\)|[*\[\]]", "", body))
        (news_dir / f"{prefix}-{d.strftime('%Y%m%d')}-{slug}.md").write_text(
            "---\n" + yaml.safe_dump(fm, allow_unicode=True, sort_keys=False, width=1000)
            + "---\n\n" + body + "\n", encoding="utf-8")
    return len(items)


# ----------------------------------------------------------------------------- socials / about
def write_socials(profile):
    s = profile.get("socials") or {}
    allowed = ["email", "scholar_userid", "orcid_id",
               "github_username", "linkedin_username", "researchgate"]
    lines = ["# 자동 생성 파일 — _pipeline/profile.yml 의 socials 를 수정하세요.",
             "cv_pdf: /assets/pdf/cv.pdf"]  # rss_icon 은 값과 무관하게 키만 있어도 아이콘이 생겨 넣지 않음
    for k in allowed:
        v = clean(s.get(k))
        if v is not None:
            lines.append(f"{k}: {v}")
    (REPO / "_data" / "socials.yml").write_text("\n".join(lines) + "\n", encoding="utf-8")


def write_about(profile, data):
    s = profile.get("socials") or {}
    bio = str(profile.get("bio", "")).rstrip()
    interests = profile.get("research_interests") or []

    # 제목 밑 부제목 = 엑셀 Education 중 현재 소속 (기간이 끝나면 자동으로 빠짐)
    now = [p for p in positions(data) if p["start"] <= TODAY and (pd.isna(p["end"]) or p["end"] >= TODAY)]
    subtitle = "<br>".join(
        f"{p['role']}, {p['dept']}, {p['inst']}"
        + (f" ({'Host' if p['visit'] else 'Advisor'}: Prof. {p['advisor']})" if p["advisor"] else "")
        for p in sorted(now, key=lambda p: p["visit"]))

    # 사진 밑 바로가기 링크 (모바일에서 맨 아래까지 안 내려가도 되게)
    links = []
    if s.get("email"):
        links.append(f'<a href="mailto:{s["email"]}">Email</a>')
    links.append('<a href="/assets/pdf/cv.pdf">CV</a>')
    if s.get("scholar_userid"):
        links.append(f'<a href="https://scholar.google.com/citations?user={s["scholar_userid"]}">Scholar</a>')

    fm = {"layout": "about", "title": "about", "permalink": "/", "subtitle": subtitle,
          "profile": {"align": "right", "image": profile.get("photo", "prof_pic.jpg"),
                      "image_circular": False, "more_info": "<p>" + " · ".join(links) + "</p>"},
          "selected_papers": True, "social": True,
          "announcements": {"enabled": True, "scrollable": True, "limit": 5},
          "latest_posts": {"enabled": False}}

    body = bio + "\n"
    if interests:
        body += "\n**Research interests:** " + " · ".join(interests) + "\n"
    # 현재 받고 있는 장학금/펠로우십 (엑셀 Award & Scholarship, 연도 ≤ 올해 ≤ 연도끝)
    if "Award & Scholarship" in data:
        y = TODAY.year
        funds = [clean(r.get("수상명/장학금명")) for _, r in data["Award & Scholarship"].iterrows()
                 if clean(r.get("구분")) == "장학금"
                 and (as_int(r.get("연도")) or 0) <= y <= (as_int(r.get("연도끝")) or as_int(r.get("연도")) or 0)]
        if funds:
            body += "\n**Fellowships & scholarships:** " + " · ".join(funds) + "\n"
    # 휴대폰: 사진이 화면 전체 폭을 차지하지 않게 (테마 기본값은 576px 미만에서 100%)
    # 논문 배지: 저널 풀네임이 좁은 칸에서 줄바꿈되게 (테마 기본값 nowrap)
    body += ("\n<style>@media (max-width: 575.98px) { .profile { width: 55% !important; "
             "float: none !important; margin: 0 auto 1rem !important; text-align: center; } }\n"
             ".abbr .badge { white-space: normal; line-height: 1.3; }</style>\n")
    (REPO / "_pages" / "about.md").write_text(
        "---\n" + yaml.safe_dump(fm, allow_unicode=True, sort_keys=False, width=1000) + "---\n\n" + body,
        encoding="utf-8")


# ----------------------------------------------------------------------------- PDF CV
PHONE = re.compile(r"\s*Phone:\s*[+\d][\d\s()+-]*\d\s*/?\s*")


def scrub_cv_pdf(owner):
    """홈페이지용 assets/pdf/cv.pdf 에서 휴대폰 번호를 실제로 지우고(같은 줄 나머지는 가운데 다시 씀),
    문서 작성자 정보를 'python-docx' → 본인 이름으로. OneDrive 원본 PDF 는 그대로 둠. 이미 처리된 파일이면 아무것도 안 함."""
    path = REPO / "assets" / "pdf" / "cv.pdf"
    if not path.exists():
        return False
    doc = pymupdf.open(path)
    changed = False
    for page in doc:
        redo = []
        for block in page.get_text("dict")["blocks"]:
            for line in block.get("lines", []):
                text = "".join(sp["text"] for sp in line["spans"])
                if not PHONE.search(text):
                    continue
                first = line["spans"][0]
                page.add_redact_annot(pymupdf.Rect(line["bbox"]))
                rest = PHONE.sub(" ", text).strip()
                if rest:
                    cx = (first["bbox"][0] + first["bbox"][2]) / 2  # 원래 줄이 가운데 정렬이었음
                    redo.append((rest, cx, first["origin"][1], first["size"]))
        if redo:
            page.apply_redactions(images=pymupdf.PDF_REDACT_IMAGE_NONE)
            for rest, cx, y, size in redo:  # Times-Roman = 원본 Times New Roman 과 같은 모양
                w = pymupdf.get_text_length(rest, fontname="tiro", fontsize=size)
                page.insert_text((cx - w / 2, y), rest, fontname="tiro", fontsize=size)
            changed = True
    meta = dict(doc.metadata)
    if meta.get("author") != owner:
        meta.update(author=owner, title=f"{owner} — Curriculum Vitae")
        doc.set_metadata({k: v for k, v in meta.items() if k not in ("format", "encryption")})
        changed = True
    if changed:
        tmp = path.with_suffix(".tmp.pdf")
        doc.save(tmp, garbage=3, deflate=True, no_new_id=True)
        doc.close()
        tmp.replace(path)
    return changed


# ----------------------------------------------------------------------------- main
def main():
    profile = load_profile()
    data = load_sheets()
    selected = {norm_doi(d) for d in (profile.get("selected_dois") or [])}
    owner = profile.get("name", "Jehyeon Shin")

    # 1) Publications → bib
    if "Publication" in data:
        bib = build_bib(data["Publication"], selected, owner)
        (REPO / "_bibliography" / "papers.bib").write_text(bib, encoding="utf-8")
        npub = bib.count("@article")
    else:
        npub = 0

    # 2) CV sections
    cv = build_cv_sections(data, profile)
    with open(REPO / "_data" / "cv_sections.yml", "w", encoding="utf-8") as f:
        f.write("# 자동 생성 파일 — information.xlsx / profile.yml 를 수정하세요.\n")
        yaml.safe_dump(cv, f, allow_unicode=True, sort_keys=False, width=1000)

    # 3) News (언론 보도 + 논문 + 학회 발표 + 소속)
    nnews = write_news(data, owner)

    # 4) socials + about
    write_socials(profile)
    write_about(profile, data)

    # 5) PDF CV 에서 휴대폰 번호 제거
    scrubbed = scrub_cv_pdf(owner)

    nsec = len(cv["sections"])
    print("✅ 생성 완료")
    print(f"   - papers.bib       : {npub} publications")
    print(f"   - cv_sections.yml  : {nsec} sections")
    print(f"   - _news            : {nnews} items")
    print(f"   - socials.yml, about.md")
    if scrubbed:
        print("   - cv.pdf           : 휴대폰 번호 제거")


if __name__ == "__main__":
    main()
