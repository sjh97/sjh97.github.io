# CV → 홈페이지 자동화 파이프라인

OneDrive 의 **`information.xlsx`** 한 곳만 관리하면, 이 파이프라인이 al-folio 홈페이지
( https://sjh97.github.io ) 콘텐츠를 자동으로 만들어 배포합니다.

```
information.xlsx (OneDrive)            ┌─ _bibliography/papers.bib   (Publications)
        │  rclone 동기화               ├─ _data/cv_sections.yml      (CV 페이지)
        ▼                              ├─ _news/*.md                 (소식: 논문·학회·소속·언론)
  generate.py  ──────────────────────▶├─ _data/socials.yml          (소셜 아이콘)
        ▲                              └─ _pages/about.md            (자기소개)
   profile.yml + 논문 그림 (OneDrive 홈페이지/ 폴더)
        │  git push → GitHub Actions 자동 빌드/배포
        ▼
   https://sjh97.github.io
```

## 평소 사용법 (코드 한 줄 안 침)

1. OneDrive `바탕 화면/rholab/CV 관리/information.xlsx` 에서 정보 추가/수정 (평소 CV 만들 때처럼).
2. 터미널에서:
   ```bash
   cd ~/sjh97.github.io/_pipeline
   ./update.sh
   ```
   → OneDrive 동기화 → 콘텐츠 생성 → 커밋/푸시 → 1~3분 뒤 사이트 반영.

옵션:
- `./update.sh --no-push` : 푸시 없이 로컬 생성만 (검토용)
- `./update.sh --no-pull` : OneDrive 동기화 건너뛰고 생성만

---

## 어떤 정보를 주면 홈페이지가 채워지나?

### A. 엑셀(`information.xlsx`)에서 관리 — 자동 반영 (지금 그대로 쓰면 됨)
| 시트 | 홈페이지 위치 | 핵심 컬럼 |
|------|---------------|-----------|
| **Publication** | Publications 페이지 + about 강조 + News | 제목, 공동1저자/그외저자/교신저자, 저널명, Volume, 페이지, 연도, doi, IF |
| **Education** | CV › Education / Research Experience(Visiting…) + about 부제목(현재 소속) + News | 학위, 학과, 소속, 국가, 시작연도, 졸업연도, 지도교수 |
| **Award & Scholarship** | CV › Awards / Scholarships + about(현재 장학금) | 구분(수상/장학금), 수상명, 기관, 국가, 연도, 연도끝, 금액 |
| **Conference** | CV › Conference Presentations + News | 학회명, 도시, 국가, 월, 연도, 발표N + 바로 오른쪽 종류(Oral/Poster) |
| **Patent** | CV › Patents | 특허명, 전체발명자명, 출원(등록)번호, 일자, 국내/국제, 출원/등록 |
| **Peer review** | CV › Professional Service | 저널명, ORCID(verified) |
| **TA** | CV › Teaching | 학기, 학수번호, 교과목명 |
| **Press & Broadcast** | 소식(News) + CV › Press | 대표설명, 보도및게재처(영문), URL, 보도게재일자 |

> 새 논문/수상/특허는 **엑셀에 한 줄만 추가**하면 끝.

### B. OneDrive `CV 관리/홈페이지/` 폴더 — 엑셀에 없는 사이트 전용 정보
- **`profile.yml`**: 자기소개(bio) · 연구 관심사 · Skills · 소셜 링크 · 추가로 강조할 논문 DOI.
  OneDrive 에 이 파일이 있으면 `update.sh` 가 `_pipeline/profile.yml` 로 가져옵니다 (없으면 repo 사본 사용).
  - 이름 밑 **부제목**은 엑셀 Education 의 현재 소속에서 자동 생성 (방문연구가 끝나면 자동으로 빠짐).
  - **Selected publications** 는 본인이 (공동) 1저자인 논문이 자동 포함.
- **`논문 그림/`**: 논문 썸네일. 파일명을 **논문 제목의 앞부분**으로 하면 자동 매칭
  (예: `Locally resonant.png`, 대소문자·띄어쓰기 무관). 첫 단어가 겹치는 논문은 단어를 더 넣으세요
  (`Electrically Tunable.png` / `Electrically switchable.png`). png/jpg/gif 가능.
  그림이 없는 논문 목록은 `update.sh` 실행 시 출력됩니다. OneDrive 에서 지우면 사이트에서도 지워짐.
  폴더 위치는 `update.sh` 맨 위 `FIG_REMOTE` 한 줄에서 바꿀 수 있습니다.

### C. 파일로 주면 되는 것
- **프로필 사진**: OneDrive `CV 관리/증명사진.jpg` 를 자동으로 가져옵니다. (바꾸려면 그 파일 교체)
- **PDF CV**: `CV 관리/CVs/` 의 최신 `Jehyeon_Shin_CV_*.pdf` 를 자동으로 가져와 CV 페이지 다운로드 버튼에 연결.
  홈페이지용 사본에서는 휴대폰 번호(`Phone: …`)를 지웁니다 (OneDrive 원본은 그대로).

### 자동으로 되는 것
- **인용수**: GitHub Action(`update-citations.yml`)이 주 3회 Google Scholar 인용수를 `_data/citations.yml` 에 커밋 →
  `generate.py` 가 제목으로 매칭해 논문마다 Scholar 배지를 붙입니다. (그래서 `update.sh` 는 푸시 전에 먼저 pull 합니다)
- **News**: 논문(게재일은 doi.org 에서 조회) · 학회 발표 · 새 소속 · 언론 보도. 수상/장학금은 엑셀에 연도만 있어 제외.

---

## 최초 1회 GitHub 설정 (배포 활성화)
1. 레포 **Settings → Actions → General → Workflow permissions** → **Read and write permissions** 선택 → Save.
2. `main` 브랜치에 한 번 push (또는 `./update.sh`). → Actions 가 빌드 후 `gh-pages` 브랜치 생성.
3. **Settings → Pages → Source**: *Deploy from a branch* → **`gh-pages` / (root)** → Save.
4. 1~2분 뒤 https://sjh97.github.io 접속.

## 의존성
- `rclone` (OneDrive 리모트 `onedrive:` 가 이미 설정돼 있어야 함)
- `uv` (Python 의존성 자동 관리 — pandas/openpyxl/pyyaml)
