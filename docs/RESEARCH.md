# 탐색·개선 기록 (주간 예약 작업 "콘텐츠 고도화 탐색"이 갱신)

> 매주 탐색한 것(인기 Claude 스킬, 모션 인포그래픽 기법, Claude로 만드는 새 표현, 채널 성장 방법)을 기록하고,
> 쓸 만한 것은 아래 대기열에 넣어 한 주에 하나씩 구현한다. 외부 코드는 그대로 설치·실행하지 않고, 읽고 이해한 뒤 직접 구현한다.

## 12-13 탐색: 모션그래픽·매체 자료 (운영자 요청)
**진단:** 특집 영상은 화면의 72~87% 시간이 완전히 정지해 있었고(0.1초 간격 프레임 비교), 첫 프레임에 글자가 없었으며, 효과음이 없었다.

| 자료 | 확인한 것 | 근거 수준 | 적용 |
|---|---|---|---|
| [시각적 암시로 애니메이션 차트 몰입도 높이기](https://arxiv.org/abs/2009.03784) (Li 외 2020) | 결과를 미리 암시(대상 윤곽, 나머지 흐리게)하면 재미 6.54 vs 4.13, 집중 6.17 vs 3.71(7점). 답을 직접 알려 주기보다 은근한 암시를 선호, 과하면 부담 | 약함: 12명, 유의성 검정 없음 | 미공개 카드는 윤곽과 '?', 지난 카드는 흐리게, 1위 공개 전 자막 숨김 |
| [TikTok 데이터 영상 50편 분석](https://onlinejournalismblog.com/2026/08/10/how-data-journalism-is-done-on-tiktok-six-key-takeaways-from-watching-50-videos/) (2026-08) | 차트가 있는 33편 중 29편이 움직임 사용(확대·차례로 공개·색 강조), 막대·선 위주, 복잡한 차트는 드묾 | 관찰만, 성과 수치 없음 | 막대·숫자 상승, 공개 순간 화면 확대, 자막 숫자 강조색 |
| 이징 가이드([Open Design](https://open-design.ai/blog/easing-for-motion-graphics/)) | 넘쳤다 돌아오는 움직임은 뜻이 허용할 때만 | 실무 조언 | 카드 등장에만, 8%로 제한 |
| '4초마다 화면 변화' 등 숏폼 시청 유지 수치 | 판매사 블로그의 자체 주장, 원자료 없음 | 근거로 쓰지 않음 | — |

**매체 자료 사용 조건:** Pixabay는 상업 이용·편집 가능(단독 재배포, 알아볼 수 있는 인물의 오해 소지 사용 금지). 공공누리 1유형은 출처 표시로 상업 이용·변형 가능. OpenStreetMap은 영상에 쓸 수 있고 화면과 설명란에 출처 필요, 타일 서버는 상업 이용 금지. 브이월드 항공사진·3D 건물은 이용 조건을 확인하지 못해 쓰지 않는다. 위키미디어 공용에는 '서울 영상' 분류가 없다.

**구현:** `pipeline/fx.py`. 구별 편은 구 사진(없으면 야경)과 위치 지도, 서울 전체 주제는 스톡 영상 또는 직접 그린 아파트 야경. 효과음 5종은 전부 직접 합성.

## 12-25 기획: 컨셉 주제 확장 (운영자 요청)

**성과에서 읽은 것 (12-24까지, YouTube 조회 0 표시 문제가 걸린 12-19·12-20 편과 피드에 안 실린 12-13 편 제외):**
- 구 리포트(단순 거래가 제시) 54편: YouTube 조회 중앙값 265회·평균 시청 비율 45%, TikTok 중앙값 0회. 컨셉 특집은 대부분 이보다 높다.
- 특집은 두 무리로 갈린다. **약 1,000회 무리**(1억 1,138 · 3D 10월분 1,049 · 예산 지도 1,014 · 84㎡ 1,007 · 강남 10억 1,005 · 비싼 동네 962 · 도봉 10억 962)와 **100~500회 무리**(1층 621 · 새 아파트 490 · 서울 밖 동네 476 · 3억 348 · 노원 10억 290 · 지방 동네 267 · 거래 많은 단지 239 · 퀴즈 236 · 같은 단지 가격 차이 97).
- 잘 된 편의 공통점: ① 내 돈·내 집에 대입되는 질문(예산, 10억, 국민평형) ② 서울 전체를 구끼리 견주는 구도 ③ 지도. '끝까지 본 조회' 비율도 지도형이 가장 높다(1억 40% · 예산 지도 35% · 3D 31%, 구 비교 22~28%). 평균 시청 비율은 예산 지도 102%·3D 70%.
- 약한 편의 공통점: 특정 단지 이름 나열(거래 많은 단지, 가격 차이, 퀴즈), 시청자와 먼 지역(지방).
- 1,000회 언저리에서 모두 멈춘다 — 첫 노출 묶음을 넘어 더 퍼진 편이 아직 없다. 다음 목표는 조회 수보다 '끝까지 본 비율'을 올려 이 선을 넘는 것.
- TikTok은 동네 순위형이 강하다(서울 밖 동네 368 · 1억 250 · 비싼 동네 202).

**방향:** 지도 + 내 돈 질문을 주력으로, 범위(수도권)·부동산 종류·거래 방식(전세·월세)으로 넓힌다. 사진·영상 자료는 쓸 수 있으면 넣는다(12-25부터 서울 전체 주제는 늘 스톡 영상을 먼저 시도, 수도권 편은 대표 지역 사진 → 스톡 영상 → 야경 순).

**주제 지도** (✅ 구현 · 🟡 자료만 있으면 바로 · ⬜ 수집부터 필요)
| 축 | 주제 | 상태 |
|---|---|---|
| 3D 지도 (서울) | 10억으로 가장 넓게 살 수 있는 구 (`map3d_space`) | ✅ 12-25 |
| | 아파트가 가장 많이 팔린 구 (`map3d_volume`) | ✅ 12-25 |
| | 1년 새 평당가가 가장 많이 오른 구 (`map3d_rise`) | ✅ 12-25, 1년 전 석 달 자료가 모이면 자동 시작(수집 기간 17개월로 늘림) |
| | 국민평형 84㎡ 값 지도, 신고가가 가장 많이 나온 구, 직거래 비중, 30년 넘은 아파트 비중 | 🟡 같은 장면에 값만 바꾸면 됨 |
| 수도권 (매매) | 10억으로 수도권 몇 평? 서울 보통과 같은 축척 평면 비교 (`capital_space`) | ✅ 12-25, 다음 서울 밖 수집 때 시·구 집계가 생기면 시작 |
| | 국민평형 84㎡ 서울 vs 경기·인천 (`capital_84`) | ✅ 12-25, 위와 같음 |
| | 서울 ○○구 값이면 경기 어디? (같은 값 짝짓기), 경기·인천 3D 지도, 서울에서 멀어질수록 얼마나 싸지나, 신도시끼리(분당·판교·동탄·광교·일산·송도) 국민평형 비교 | 🟡 시·구 집계로 가능 (3D 지도는 경기·인천 경계 자료 추가 필요) |
| 전세·월세 | 5억 전세로 가장 넓은 구 (`map3d_jeonse`), 전세가율 (`map3d_jeonse_ratio`), 월세 비중 (`map3d_wolse`) — 3D 지도 | ✅ 12-25 |
| | 월세 100만원으로 살 수 있는 곳, 1년 새 월세가 늘어난 구, 같은 단지 매매가 vs 전세가 단지별 비교 | 🟡 수집 코드 있음, 집계 항목·지난해 기간 추가 필요 |
| 다른 부동산 | 오피스텔 vs 아파트 같은 넓이 값, 빌라(연립·다세대) 3억으로 어디?, 오피스텔 월세 지도, 아파트·빌라·오피스텔 평당가 한눈에 | ⬜ 수집부터 (API 6종 12-25 승인) |
| 3D 건물 | 층별 가격 타워: 한 동을 3D로 세우고 층 구간 띠에 가격 차이를 칠함 (`floor_tower`) | ✅ 12-25 |
| | 돈 쌓기: 1억을 블록 하나로, 구별 국민평형 값을 블록 탑으로 (강남 탑 vs 도봉 탑) | 🟡 |
| | 같은 돈으로 사는 집을 3D 방 상자로 (평면 비교의 입체판) | 🟡 `plan.py` 확장 |
| 3D 지형 | 가격 지형도: 동 단위 평당가를 매끄러운 산 모양으로 (강남 봉우리, 한강 골짜기), 카메라가 능선을 따라 이동 | 🟡 동별 값 있음, 동 중심 좌표 필요(OSM) |
| | 실제 지형(산·강) 위에 가격 올리기: 한강·산을 낮은 입체로 깔아 위치를 알아보기 쉽게 | ⬜ 지형 자료(공개 DEM) 확인 필요 |

**순서:** ① 3D 지도 3편·수도권 2편 게시와 성과 확인(대기열에 자동 편성) ② 층별 가격 타워(3D 건물 첫 편) ③ 전월세 수집 → 전세 주제 ④ 가격 지형도 ⑤ 다른 부동산 종류(운영자 활용신청 뒤).

## 대기열 (위에서부터 구현 — 번호는 식별용, 순서는 표의 위아래)
| # | 아이디어 | 기대 효과 | 상태 |
|---|---|---|---|
| 1 | ~~3D 타임랩스 월 1회 자동 게시 연결~~ | 만든 형식을 실제 채널에 투입 | 완료 (11-16) |
| 14 | ~~예산 지도 숏츠 "N억이면 서울 어느 구?": 구별 전용 59·84㎡ 중위가로 예산 구간(예: 6·9·12·15억)마다 살 수 있는 구를 이미 저장한 구 경계 지도에 색칠, 구간을 차례로 넘김. 블로그 글도 함께 | 검색·공유가 많은 '내 예산' 질문형, 기존 구별 글과 다른 각도 (11-18 콘텐츠 다양화 탐색)~~ | 완료 (11-30, 숏츠만 — 블로그 글은 보류) |
| 15 | ~~퀴즈형 "이 단지 얼마에 팔렸을까?": 단지명·면적·층·연식을 먼저 보여주고 3초 카운트다운 뒤 실거래가 공개~~ | 정답 공개까지 시청 지속, 댓글 참여 유도 | 완료 (12-07) |
| 2 | 결론형 제목 + 강조 외 회색 처리: 장면 머리글을 "무엇이 결론인지" 문장으로, 막대·선은 이번 달·대상만 색, 나머지는 회색 (motion.py) | 숏폼 차트 이해도·시청 지속 | 대기 |
| 3 | 템플릿 반복 회피: 영상마다 데이터에서 뽑은 '이번 달 특이점' 1문장(최고가 경신 건수, 소형 비중 변화 등 facts 기반)과 장면 순서 변주 | YouTube '비진정성(반복) 콘텐츠' 수익화 기준 대비 | 대기 |
| 4 | 주간 "서울 전체 요약" 글과 숏츠 (구별 순위 — 막대 경주는 길어 숏폼엔 상위 5개·선 차트 위주) | 구 단위 외 검색어 확보 | 대기 |
| 5 | 단지 페이지(complex) 발행 확대와 내부 링크 강화 + 페이지마다 고유 문장 비율 확보 (템플릿 문장 60% 이상이면 애드센스 '가치 낮은 콘텐츠' 위험) | 롱테일 검색 유입, 애드센스 심사 대비 | 일부 완료 (12-21 구 안 비교 자료·비슷한 단지 링크). 남은 것: 본문 문장 자체의 변주, 글끼리 겹치는 문장 비율 측정 |
| 6 | Google 서치 콘솔 등록 후 검색어·클릭 수를 성과 학습(learn.py)에 연결 → 블로그 제목·설명 개선 | 블로그 성과도 학습 고리에 포함 | 대기 (등록 필요) |
| 7 | YouTube Analytics(시청 지속률) 권한 추가 → 장면별 이탈 지점 학습 | 조회수보다 정밀한 평가 | 대기 (사용자 동의 1회 필요) |
| 8 | 무료 영상 소스(Pexels·Pixabay API) 연결 | 영상 배경 | Pixabay 완료, Pexels 키 발급 중단으로 대기 |
| 9 | 월 1회 3~5분 가로형 '서울 월간 요약' 영상 (구별 순위·타임랩스·거래량을 이어 붙임, 해설 내레이션) | 2027-02부터 YPP 진입 기준이 쇼츠 2천만 회/90일 또는 시청 8천 시간으로 올라감 → 쇼츠만으로는 수익화가 멀어 긴 영상 시청 시간 경로 확보 | 대기 (검토) |
| 10 | ~~3D 타임랩스 강조 구 이름표가 가려질 때 옆에 지시선(리더 라인)으로 이름 표시~~ (완료 12-25) | 상위 3개 구 중 이름이 안 보이는 경우 해소(11-16 샘플에서 3위 성동구 이름표 생략) | 대기 |
| 11 | ~~자막 시각을 음성과 정확히 맞춤: edge-tts의 낱말 경계 이벤트로 구절 시작 시각을 받고, gTTS 대체 음성일 때만 글자 수 비례~~ | 자막이 말보다 늦던 문제 해소 → 가독성 | 완료 (12-14) |
| 12 | HyperFrames(HTML→MP4) 시험: 장면 1종을 HTML·CSS로 만들어 렌더 시간·화질·Actions 동작을 비교, 좋으면 실험 변수(renderer=html)로 학습 고리에 투입 | 글꼴·레이아웃·애니메이션 표현력 향상, Claude가 HTML을 잘 다룸 | 대기 (시험) |
| 13 | ~~FFmpeg 음량 맞춤(-14 LUFS)~~ (장면 전환 xfade는 특집 연출 fx v2가 대신해 제외) | 영상마다 음량이 고르게 | 완료 (12-14) |
| 25 | ~~층별 가격 타워(3D 건물)~~ (완료 12-25, `floor_tower`) | 3D를 지도 밖으로 — 12-25 운영자 요청 | 완료 |
| 26 | 가격 지형도(3D 지형): 동 단위 평당가를 산 모양 표면으로, 카메라 이동 | 12-25 운영자 요청 | 대기 |
| 27 | 수도권 확장 2차: 같은 값 짝짓기(서울 ○○구 = 경기 어디), 신도시 비교, 경기·인천 3D 지도 | 12-25 운영자 요청 | 대기 (capital_* 첫 성과 뒤) |
| 28 | 다른 부동산 종류(오피스텔·연립다세대·단독/다가구) 수집과 주제 | 12-25 운영자 요청 | 대기 — 매매·전월세 API 6종 12-25 승인(파이프라인 키의 계정) |
| 16 | 구 대결(VS): 비슷한 두 구를 중위가·거래량·신축 비중·신고가 건수 4라운드로 비교하고 라운드 승패 표시 | 같은 데이터로 새 형식, 두 구 검색어 동시 확보 | 대기 |
| 17 | '숨은 변수' 월 순환 시리즈: 층(저층·고층 가격 차), 연식(신축·구축 차), 평당가 순위, 직거래 비중, 해제(취소) 거래 비율을 한 달에 하나씩 서울 전체로 | 지금 수집 중인 칸(층·건축연도·거래유형·해제 여부)만으로 가능, 템플릿 반복 회피 | 대기 |
| 18 | 법정동 단위 순위·글: 구 안의 동별 평당가·거래량 표 | 동 이름 롱테일 검색어 | 대기 |
| 19 | 전년 같은 달 비교: 13개월치가 쌓였으니 '1년 전 같은 달보다' 비교 형식 추가(계절 영향 제거) | 전월 비교만의 단조로움 해소, 신뢰도 | 대기 |
| 20 | ~~전월세 자료 추가~~ (완료 12-25, `pipeline/rent.py`) | 세입자 관심층 | 완료 — 특집 3종. 월세 전환 흐름은 지난해 자료 수집 뒤 |
| 21 | 도로·건물 윤곽 확대: OpenStreetMap 데이터를 내려받아 서울→구→동으로 다가가는 지도 장면 (타일 서버는 쓰지 않음, 출처 표시) | 위치를 한눈에, 실사 항공사진 없이 '다가가는' 느낌 | 대기 (12-27 연출 측정 뒤) |
| 23 | ~~장면 사이 무음 줄이기: 음성 파일 끝 무음(약 0.85초)을 0.25초만 남김~~ | 늘어지는 구간 제거 → 시청 지속 | 완료 (12-28, `[shorts] tail_silence`) |
| 24 | ~~TikTok의 AI 생성 콘텐츠 표시 규정 확인: 합성 내레이션이 대상이면 업로드 때 표시 켜기~~ | 인스타그램과 같은 추천 제외 위험 예방 | 완료 (12-21 공식 글 확인: 일반 합성 음성은 표시 의무 없음, 표시해도 노출 영향 없음 → 지금처럼 표시 유지) |

## 구현 완료
| 날짜 | 내용 |
|---|---|
| 2026-12-28 | (대기열 23) 장면 사이 무음 줄이기: `tts.trim_tail`. edge 음성은 문장 끝에 0.84~0.86초 무음이 붙음(12-28 재측정, 앞 무음 0.2초) → 말이 끝난 뒤 0.25초만 남기고 자름(앞부분은 그대로라 자막 낱말 시각 유지). 구 리포트·관점 특집 모두 적용(3D 타임랩스는 한 줄 내레이션이라 제외), `[shorts] tail_silence = 0` 이면 꺼짐, 자르기에 실패하면 원래 음성. 84㎡ 특집 실데이터 렌더 33.5초 → 29.4초(4.2초·12% 단축), 프레임 12장 정상(카드 공개·자막·출처), 음량 -13.9 LUFS. 테스트 2개 추가(86개 통과) |
| 2026-12-25 | (대기열 20) 전월세 수집 `rent.py`와 3D 지도 특집 3종. 8~10월 새 계약 25,738건(갱신 25,361건 제외). 거의 모두 월세인 임대 전용 건물 25곳 제외 — 중랑구 월세 비중이 한 건물 732건 때문에 86.5%로 나와 발견. 결과: 5억 전세 도봉 27.1평~강남 12.0평, 전세가율 도봉 63.9%~강남 40.2%, 월세 비중 종로 69.2%~양천 46.5% |
| 2026-12-25 | (대기열 25, 운영자 요청) 3D 건물 첫 편 `floor_tower`: `pipeline/tower.py` 가 아파트 한 동을 3D로 그리고 `curiosity.TowerScene` 이 1층부터 층 구간마다 가격 차이 색을 칠해 올라감(옆에 이름표·지시선, 마무리에 한 바퀴 회전). 값은 같은 단지·같은 면적 묶음(4건 이상) 중간값 대비 차이의 층 구간별 중간값. 8~10월: 1층 -5.4%, 2~4층 -1.1%, 5층 이상은 0.0~+0.4% |
| 2026-12-25 | (대기열 10 + 운영자 요청) 3D 지도 이름표 지시선: 강조한 구의 이름이 다른 이름과 겹치거나 앞 기둥에 가려지면 빈자리로 옮기고 선으로 이음(가려진 곳에서 선이 멈춤). 성동구가 강남 뒤에 가려 빠지던 문제 해소 |
| 2026-12-25 | (운영자 요청) 3D 지도 특집 `map3d_space`·`map3d_volume`·`map3d_rise`: `timelapse3d.Relief` + `curiosity.Map3DScene`. 이름을 가린 완성 지도로 시작 → 아래쪽 절반 → 가운데 → 3위 → 2위 → 1위 순으로 구가 솟음, 새 구가 앞 기둥에 가려지면 가려지지 않을 때까지만 지도를 돌림, 마무리에 한 바퀴 회전 |
| 2026-12-25 | (운영자 요청) 수도권 비교 `capital_space`(같은 축척 평면 비교)·`capital_84`: `nation.py` 가 시·구 단위 평당가·국민평형 값을 함께 저장. 배경은 사진·영상 우선 |
| 2026-12-21 | (대기열 5 일부) 블로그 단지 글에 '○○구 안에서 비교': `pipeline/peers.py`. 같은 면적대·최근 6개월 거래만으로 이 단지의 평당 중간값을 동·구와 비교, 구 안 순위, 같은 면적의 앞선 6개월 대비 중간값, 평당 가격이 가까운 단지 5곳(글이 있으면 링크). 사이트를 만들 때 DB에서 계산해 이미 쓴 글에도 모두 붙고 Claude를 부르지 않음. 일괄 매각 제외, 거래가 적으면 해당 항목 생략. 실데이터 빌드 279편 3초(차트 제외), 단지 글 221편 모두 표시(순위 218·기간 비교 220편, 단지 사이 링크 464개). 한 편은 수치를 SQL로 따로 계산해 일치 확인, PC·휴대폰 화면 확인, 테스트 3개 추가(72개 통과) |
| 2026-12-14 | Instagram AI 표시: 릴스를 게시할 때 `is_ai_generated=true`를 넣고, 게시 뒤 표시가 붙었는지 실행 기록에 남김(`pipeline/instagram.py`). 실제 게시로는 아직 확인 전 — 12-15 01:00 실행에서 확인 |
| 2026-12-14 | (대기열 11) 자막을 실제 말소리에 맞춤: `tts.cue_times`. 지금까지는 글자 수 비례라 실데이터 3편에서 자막이 말과 최대 약 1초 어긋났음(대체로 늦음). 음성 서버가 낱말을 겹치거나 조사를 빼고 돌려주는 경우도 위치를 찾아 맞춤. 대체 음성(gTTS)이거나 글과 맞지 않으면 예전 방식. '준공.'처럼 짧은 끝말만 따로 뜨던 자막은 앞 구절에 붙임 |
| 2026-12-14 | (대기열 13) 음량 맞춤: `render.level`. 최근 특집 3편이 -16.9·-17.7·-17.5 LUFS → 새 렌더 3편 모두 -14.0, 최고점 -2.2dB 이하(깨짐 없음). 말소리와 효과음 비율은 그대로, 특집·구 리포트·3D 모두 같게 적용해 형식 비교에 영향 없음. 특집 3편(같은 집 가격 차이 40.5초·가격 퀴즈 52.1초·강남구 편 31.5초) 실제 렌더와 프레임 확인, 테스트 3개 추가(66개 통과) |
| 2026-12-13 | (대기열 22, 운영자 요청) 같은 축척 평면 비교 장면: `pipeline/plan.py` + `PlanScene`. '10억으로 몇 평?'에서 구마다 평면이 실제 비율대로 커지고 강남구 크기가 점선으로 남음, 첫 화면에 가장 작은·가장 큰 평면, 구별 편은 서울 보통 크기와 비교. 1m 눈금과 같은 크기 침대(1.5×2m)로 크기를 느끼게 함. 면적만 자료이고 방 배치는 예시임을 화면·설명란에 표시. 24개 구(종로구는 자료 부족) 자료 계산, 전체 렌더 32초, 테스트 1개 추가(63개 통과) |
| 2026-12-07 | (대기열 15) 가격 퀴즈 숏츠: 호기심 특집 새 주제 `price_quiz` "이 아파트, 얼마에 팔렸을까?". 3개월 거래 10건 넘는 이름 있는 단지 중 싼·중간·비싼 단지 3곳(서로 다른 구), 단지마다 가장 많이 거래된 면적의 가격 중간값에 가장 가까운 실제 계약 1건. 문제 장면: 단지명·구·동·면적·층·준공연도 → 가격 칸 '?' → 말이 끝나면 3초 카운트다운(큰 숫자 3·2·1 + 줄어드는 막대, 자막 숨김) → 정답 장면에서 가격이 커지며 공개, 계약 연월. 마무리는 정답 3개 모음 + 댓글 질문. 숫자는 DB 계산값만(check 통과). 첫 렌더 63.4초로 한도(58초) 초과 → 문제 문장을 '문제 1. 도봉구 한양2, 35㎡ 13층, 1988년 준공.'으로 줄여 52.1초. 2026년 8~10월 실데이터 렌더·프레임 확인(한양2 2억 5,000만원 · 금천현대 6억 4,700만원 · 잠실 주공5단지 39억 2,700만원). 주제 순서 맨 앞(다음 특집 차례). 특집이 길이 초과·숫자 검사로 실패하면 그 주제를 건너뛰고 다음 주제로(이전엔 그날 특집 없이 오류). 테스트 1개 추가(55개 통과) |
| 2026-11-30 | (대기열 14) 예산 지도 숏츠: 호기심 특집 새 주제 `budget_map` "국민평형 84㎡, 예산 얼마면 서울 어디까지?". 구별 전용 80~86㎡ 거래 가격 중간값(3개월, 거래 10건 이상인 구)이 7·10·15·20억 이하인 구를 실제 구 경계 지도에 구간마다 더해 칠하고(새로 들어온 구는 흰 테두리·서서히 칠함), 마지막에 20억 넘는 구. 숫자는 DB 계산값만(check 통과), 화면·설명에 OpenStreetMap(ODbL) 출처. 구 이름표는 무게중심 대신 구 안쪽에서 경계와 가장 먼 점에 두고 구 색 테두리를 둘러 경계선을 덮음(처음엔 '종로구성북구'가 붙고 구로·양천 이름이 경계를 넘었음). 2026년 7~9월 실데이터 렌더 40.9초·프레임 확인(7억 이하 도봉구 1곳 6억 1,800만원 → 20억 넘는 곳 4개 구, 강남구 29억 7,000만원). 주제 순서에서 '1억' 다음(다음 특집 차례). 테스트 1개 추가(49개 통과) |
| 2026-11-17 | (사용자 요청) 3D 타임랩스 지도를 타일 도식에서 실제 구 경계로 교체: OpenStreetMap Nominatim으로 25개 구 경계를 한 번 받아 저장(ODbL, 화면·설명 출처 표기), 경계를 높이만큼 세운 입체 지도. 구 단위·삼각형 단위 정렬은 오목·가는 조각 때문에 가림 오류 → 0.2 단위 격자 칸으로 잘라 칸·조각 중심 순서로 그려 해결. 21.5초 렌더 약 2분 |
| 2026-11-16 | 3D 타임랩스 월 1회 자동 게시 연결: `timelapse3d.produce_monthly` (끝 달이 바뀌는 달에 한 편, slug `seoul-3d-YYYYMM`), 고정 틀 대본(facts의 기간·top1·low1·거래 건수만, 숫자 검사), 무료 TTS 내레이션 합성, videos 표에 넣어 기존 YouTube·Instagram·TikTok 흐름이 게시. 글이 없는 영상은 Instagram 설명 링크를 블로그 첫 화면으로. `config.toml [shorts] timelapse_monthly` 로 끄고 켬. 샘플 23.2초 렌더·프레임 확인, 테스트 1개 추가 |
| 2026-11-15 | 서울 25개 구 3D 타임랩스 렌더러 `pipeline/timelapse3d.py` (구 위치 타일 지도 + 직접 등각 투영, 12개월 재생, 카메라 회전, 상위 3개 구 강조, 가려지는 이름표 자동 생략, 21.5초). 아직 자동 게시에는 연결 안 함 → 대기열 1번 |
| 2026-11-15 | 모션 인포그래픽 렌더러(카운트업, 막대·선·순위 애니메이션, 구절 자막, 진행 막대, 테마 4종) |
| 2026-11-15 | 공개 사진 수급(위키미디어 공용, CC0/PD/CC BY만, 출처 자동 표기) |
| 2026-11-15 | 성과 수집 → 실험 가중치·교훈 → 다음 대본 반영 학습 고리 |

## 탐색 기록
(주간 작업이 날짜별로 추가: 출처 URL, 요약, 우리 콘텐츠 적용 가능성, 결정)

### 2026-12-28 (7회차)
지난주 구현 성과: 블로그 단지 글 '구 안에서 비교'(12-21)는 12-22 배포 확인, 측정일(01-11, 서치 콘솔 색인·노출)이 아직이라 판단하지 않음. 되돌릴 근거 없음 → 유지. 12-27에 관점 편성·연출 측정이 끝나 그 뒤로 미뤄 둔 대기열 23(무음 줄이기)을 구현 — 모든 형식에 똑같이 적용돼 진행 중인 형식 비교(01-03 구별 편 2:1, 01-08 3D 지도·같은 날 비교)를 흔들지 않음.

| 분야 | 출처 | 한 줄 요약 | 적용 방법 | 결정 |
|---|---|---|---|---|
| a. Claude 스킬 | https://autoae.online/blog/claude-infographic-video (12-23, 판매사 글) · https://claudemarketplaces.com/best/skills/ai-media | (검색 요약 기준) 여전히 Remotion 기반 카운트업·막대 인포그래픽 스킬과 AI 영상 생성 스킬이 상위. 새 범주 없음 | 우리 렌더러에 이미 있는 기능 | 기각(설치), 참고 |
| b. 모션 기법 | https://onlinejournalismblog.com/2026/08/10/how-data-journalism-is-done-on-tiktok-six-key-takeaways-from-watching-50-videos/ · https://www.animaticmedia.com/the-lab/short-form-content-engine | (재확인) 숏폼 데이터 영상은 단순 차트 + 확대·차례 공개·색 강조. 대행사 글은 조회 수보다 '평균 시청 비율'을 보라고 함(근거 수치 없음) | 우리도 '끝까지 본 비율'을 목표로 둠(12-25 기획). 장면 사이 빈 시간 줄이기(대기열 23)가 같은 방향 | 채택(구현) |
| c. 코드 표현 | https://github.com/Leonxlnx/watershed/wiki · https://drops.dagstuhl.de/storage/00lipics/lipics-vol367-socg2026/LIPIcs.SoCG.2026.101/LIPIcs.SoCG.2026.101.pdf | (검색 요약 기준) Python+ModernGL로 절차적 지형을 실시간 렌더해 공중 촬영처럼 만든 영상, 보로노이+노이즈 지형(SoCG 2026, Blender) | 가격 지형도(대기열 26)의 카메라 능선 이동 참고. GPU·Blender 없이 지금처럼 직접 투영으로 | 참고 → 대기열 26 |
| d. 정책 | https://www.tubefilter.com/2026/08/10/youtube-partner-program-ad-eligibility-requirements-shorts/ | 12월 새 쇼츠 정책은 찾지 못함. 2027-02 YPP 기준 상향 그대로 | 대기열 9 근거 유지 | 참고 |
| d. 애드센스 | https://www.seroundtable.com/google-adsense-unifying-policies-adsense-for-search-publishers-42573.html · https://ppc.land/google-drops-fixed-ad-limits-from-adsense-search-rules-in-january/ | AdSense for Search(사이트 검색창 광고) 정책을 2027-01-17에 하나로 합침. 10월에는 동영상 광고 위치 규정 일부 삭제 | 우리는 검색 광고·동영상 광고를 쓸 계획이 없어 해당 없음 | 해당 없음 |
| d. 운영 | https://stackinfluence.com/blog/december-2026-social-media-news-and-updates-for-creators | (검색 요약 기준) 12월 소식: Instagram AI 표시 규정(12-02, 이미 대응)·TikTok 댓글 검색. 공식 알고리즘 개편 발표는 없음 | 현 방식 유지 | 참고 |

### 2026-12-21 (6회차)
지난주 구현 성과: Instagram AI 표시는 12-15·12-19·12-20 게시 로그에서 켜진 것을 확인(조회 권한이 없어 추천 효과는 모름). 자막 맞춤·음량은 측정일(12-27) 전이고, 적용 뒤 특집 조회가 997·97·957회로 엇갈려 아직 판단하지 않음. 되돌릴 근거 없음 → 유지. 영상 형식은 12-27 측정이 끝날 때까지 바꾸지 않고 이번 주는 블로그를 고침.

| 분야 | 출처 | 한 줄 요약 | 적용 방법 | 결정 |
|---|---|---|---|---|
| a. Claude 스킬 | https://top-agent-skills.com/top-skills-for-data-analytics · https://claudeskills.info/best/ | (검색 요약 기준) 데이터 시각화·인포그래픽·Remotion·HyperFrames·claude-seo가 상위. 설치 수는 사이트마다 다름. 새 범주 없음 | 우리 렌더러에 필요한 새 기능 없음 | 기각(설치), 참고 |
| b. 모션 기법 | https://www.rescroll.ai/blog/do-motion-graphics-increase-retention-2026 · https://yulingyun.com/wp-content/uploads/2026/08/s12650-020-00644-z.pdf | (검색 요약 기준) 모션그래픽이 시청 지속을 높인다는 공개 비교 연구는 찾지 못함. 2020년 논문은 숏폼에 데이터 그래픽을 넣는 설계 지침 20개(효과 측정 아님) | 외부 수치를 믿기보다 우리 실험(12-27 측정)으로 판단 | 참고 |
| c. 코드 표현 | https://github.com/lovesickness111/ai-history-map-video · https://github.com/souravbhadra/maplapse | (검색 요약 기준) Blender를 화면 없이 돌려 만드는 3D 지도 타임랩스, GeoPandas 지도 애니메이션 | Blender는 설치가 무거워 매일 실행에 부담, 지도는 이미 직접 그림 | 기각 |
| d. 정책 | https://www.tiktok.com/creator-academy/en/article/ai-generated-content-label (공식, 2026-09-26 갱신, 본문 확인) | 실존 인물로 들리지 않는 일반 합성 음성 내레이션은 AI 표시가 필요 없음. 표시해도 노출에 영향 없음 | 이미 업로드 때 표시를 켜고 있음 → 그대로 | 확인 완료(대기열 24) |
| d. 블로그 SEO | https://status.search.google.com/products/rGHU1u87FJnkP6W2GwMi/history (공식) | 12월 스팸 업데이트는 12-09, 12월 코어 업데이트는 12-18에 끝남(미국 태평양 시각) | 서치 콘솔 비교는 업데이트 완료 1주 뒤인 12-26 이후 값으로 | 참고 |
| d. 블로그 SEO | https://dev.to/hexisteme/google-cant-fetch-your-github-pages-sitemap-but-bing-can-a-diagnosis-and-workaround-playbook-512k (개인 글) | GitHub Pages 사이트맵이 '가져올 수 없음'에 머무는 같은 사례(25일). 색인된 글은 모두 링크를 타고 발견됨. 재제출은 도움이 안 되고, 중심 페이지 색인 요청과 내부 링크가 효과 있었다고 함 | 단지 글끼리 링크·글마다 다른 자료 추가(이번 구현). 다음 서치 콘솔 확인 때 사이트맵 재제출 대신 홈·구 페이지 색인 요청 | 채택(구현) |
| d. 정책 | https://www.socialmediatoday.com/news/youtube-announces-changes-to-creator-monetization/827515/ | (검색 요약 기준) 2027-02-01 YouTube 수익화 기준 상향은 기존에 적은 내용과 같음. 쇼츠·릴스·틱톡의 12월 새 정책과 애드센스 변경은 찾지 못함 | 대기열 9 근거 유지 | 참고 |

### 2026-12-14 (5회차)
지난주 구현 성과: 가격 퀴즈(12-08 게시) YouTube 234회(채널 중앙값 273)·평균 시청 비율 85.8%·TikTok 83회(12-13 기록) → 조회는 중앙값보다 조금 낮고 시청 비율은 높음. 첫 화면을 이미 고쳤으므로(12-08) 되돌리지 않고 다음 퀴즈로 다시 봄.

| 분야 | 출처 | 한 줄 요약 | 적용 방법 | 결정 |
|---|---|---|---|---|
| d. 정책 | https://transparency.meta.com/enforcement/taking-action/transparency-for-ai-generated-media (Meta 공식, 12-02 갱신) · https://developers.facebook.com/docs/instagram-platform/instagram-graph-api/reference/ig-user/media | **12-02부터 사실적인 AI 영상·음성에 표시가 없으면 탐색·릴스 추천·피드 추천에서 빠지고, 반복되면 계정 전체가 추천에서 빠질 수 있음.** 표시한 게시물은 추천 대상 그대로. 만화·애니메이션 화면은 대상 아님. 게시 API에 `is_ai_generated`가 있고 게시할 때만 넣을 수 있음 | 화면은 그래픽이라 대상이 아니지만 내레이션이 사람처럼 들리는 합성 음성이라 대상으로 봄(Meta가 합성 내레이션을 콕 집어 말하지는 않음 — 우리 해석). 표시해도 불이익이 없어 넣는 쪽이 안전 | 채택(구현) |
| d. 정책 | https://support.google.com/youtube/answer/14328491 | YouTube는 '사실처럼 보이는' AI 콘텐츠만 표시 요구. 예시는 실존 인물·장소·사건 조작이고, 일반 합성 내레이션은 언급 없음. 표시해도 노출·수익에 불이익 없음 | API의 `containsSyntheticMedia`로 넣을 수 있으나 요구 대상인지 불분명 | 보류 (규정이 분명해지면 적용) |
| d. 정책 | https://support.tiktok.com/en/using-tiktok/creating-videos/ai-generated-content | 공식 도움말 본문을 불러오지 못함 | — | 대기열 24 |
| d. 블로그 SEO | https://ppc.land/googles-december-spam-update-one-week-on-its-dashboard-two-on-linkedin/ · https://www.searchenginejournal.com/google-december-2026-core-update/ | Google 12월 스팸 업데이트 12-08 시작(1~2주, 모든 언어, 대상 유형은 밝히지 않음). 12월 코어 업데이트는 예고만 됐고 시작은 확인 못 함 | 12-18 색인 확인 때 이 두 업데이트 기간임을 함께 고려. 글 고유성 원칙(대기열 5) 유지 | 참고 |
| d. 정책 | https://techcrunch.com/2026/07/20/youtube-clarifies-policies-around-ai-slop-and-upsetting-videos/ | YouTube 쇼츠·애드센스의 12월 새 정책은 찾지 못함(7월 반복 콘텐츠 기준 그대로) | 현 방식 유지 | 참고 |
| a. Claude 스킬 | https://autoae.online/blog/claude-motion-graphics-skills · https://towardsdatascience.com/storytelling-viz-skill/ | 여전히 Remotion·HyperFrames·차트 안내 스킬 위주, 새 범주 없음 | 대기열 12(HyperFrames 시험) 외 추가 없음 | 기각(설치), 참고 |
| b. 모션 기법 | https://evanpeck.github.io/files/papers/2025-chi-datavideos.pdf · https://doi.org/10.1145/3772318.3791466 | 검색 요약 기준: 데이터 영상이 정지 그림보다 이해도를 높이지는 않았다는 2025 연구. 배경음악 효과를 다룬 2026 연구는 본문을 열지 못해 결과를 모름 | 움직임은 이해가 아니라 시선·지속용으로 보고 숫자는 크게 유지. 배경음악은 근거가 없어 넣지 않음 | 참고 |
| c. 코드 표현 | https://towardsdatascience.com/how-to-generate-gifs-from-3d-models-with-python/ · https://www.remotion.dev/prompts/travel-route-on-map-with-3d-landmarks | 파이썬 3D(PyVista) 프레임 합성, Remotion+Mapbox 지도 이동 | 이미 직접 투영으로 3D 지도를 그리고 있고, Mapbox는 계정·키가 필요 | 기각 |

### 2026-12-07 (4회차)
지난주 구현 성과: 예산 지도(12-04 게시) YouTube 960회(구 리포트 중앙값 239의 약 4배)·평균 시청 비율 101.6%(반복 시청)·TikTok 154회 → 유지.

| 분야 | 출처 | 한 줄 요약 | 적용 방법 | 결정 |
|---|---|---|---|---|
| a. Claude 스킬 | https://firecrawl.dev/blog/best-claude-code-skills · https://claudeskills.info/best/video-skills/ · https://www.tella.com/blog/best-claude-code-skills | 10~12월 새 목록도 Remotion·Clipify·자동 줌 등 그대로. 영상 스킬 166개를 설치 수로 묶은 목록이 생겼으나 대부분 편집(촬영 영상 자르기)용 | 우리처럼 데이터로 그리는 영상엔 새 범주 없음 | 기각(설치), 참고 |
| b. 모션 기법 | https://onlinejournalismblog.com/2026/08/10/how-data-journalism-is-done-on-tiktok-six-key-takeaways-from-watching-50-videos/ · https://arxiv.org/abs/2502.04801 | (재확인) 숏폼 데이터 영상은 단순 차트 + 움직임. CHI 2025 논문은 데이터 영상 구성 요소를 화면·움직임·이야기·소리 4가지로 나눔 — '소리'(효과음·음량)가 우리에게 가장 약한 부분 | 퀴즈 카운트다운에 효과음은 무료 CC0 음원 확보가 먼저라 이번엔 화면 타이머만. 음량 맞춤(대기열 13)의 근거 보강 | 참고 → 대기열 13 유지 |
| c. 코드 표현 | https://pypi.org/project/pymotion-studio/ · https://coolum001.github.io/mapanimate.html | 코드로 모션 그래픽(키프레임·이징 30종)을 만드는 파이썬 틀, matplotlib 지도 프레임 → MP4 | 우리 Pillow 렌더러(ease·_put)와 같은 방식. 새 패키지 설치 이득 없음 | 기각(설치), 참고 |
| d. 정책 | https://ppc.land/re-uploaded-shorts-lose-reach-as-youtube-favours-original-clips/ | YouTube가 다시 올린(재업로드) 쇼츠의 노출을 줄이고 원본을 우대(TeamYouTube 커뮤니티 공지, 시작일 불명확) | 우리 영상은 모두 새로 렌더. 같은 주제를 기간만 바꿔 다시 낸 1억 10월분이 1회였던 것과 같은 방향 → 주제 반복 금지 원칙 유지 | 참고(현 방식 유지) |
| d. 블로그 SEO | https://www.seroundtable.com/google-december-2026-core-update-preannounced-42615.html | Google 12월 코어 업데이트를 11-24에 미리 공지(처음 있는 일), 12월 중 시작. 11월 업데이트는 11-10~24 | 서치 콘솔 데이터가 쌓이는 중이라 업데이트 완료 뒤 1주 지나 비교. 단지 글 고유성 원칙(대기열 5) 유지 | 참고 |
| d. 애드센스 | (검색) | 12월 애드센스 정책 변경 발표는 찾지 못함 | — | 해당 없음 |

### 2026-11-30 (3회차)
| 분야 | 출처 | 한 줄 요약 | 적용 방법 | 결정 |
|---|---|---|---|---|
| a. Claude 스킬 | https://firecrawl.dev/blog/best-claude-code-skills · https://claudskills.com/skills/infographics/ · https://datawhalechina.github.io/easy-vibe/en/stage-3/core-skills/skills | 스킬이 수천 개로 늘었지만 영상·인포그래픽 쪽은 여전히 Remotion(React)·AntV 인포그래픽 계열. 새 범주는 없음 | 우리 Pillow 렌더러에 이미 같은 기능(막대 등장·카드·지도). 설치할 이유 없음 | 기각(설치), 참고 |
| b. 모션 기법 | https://onlinejournalismblog.com/2026/06/23/showing-charts-on-video-here-are-two-essential-techniques-to-make-them-effective/ · https://flourish.studio/blog/animated-charts/ | (재확인) 영상 차트는 색·글자 외에 '움직임'으로 시선을 끈다. 단계별로 칠해지는 지도(choropleth) 공개가 대표 예 | 예산 지도를 '구간마다 새로 들어온 구만 서서히 칠하고 흰 테두리'로 구현 | 채택(구현) |
| b. 모션 기법 | https://typito.com/blog/why-timers-in-trivia-videos-work-and-how-to-use-them-well/ · https://ghostshorts.com/blog/how-to-make-quiz-videos-for-tiktok-and-youtube-shorts-2026 | 퀴즈 숏폼: 화면에 타이머가 보이면 시청자가 '맞히기'에 들어감, 질문 하나·짧은 타이머·글자 공개 구조 (운영 글, 효과 수치 미검증) | 대기열 15(가격 퀴즈)에 카운트다운 막대 반영 | 대기열 15 보강 |
| c. 코드 표현 | https://basabu1.github.io/Map-Generation/ 등 | 절차적 지도 생성(노이즈·보로노이)은 게임 지형용이라 실데이터 콘텐츠와 무관 | — | 기각 |
| c. 코드 표현 | (직접 구현) | 지도 이름표 자리: 다각형을 조금씩 깎아 마지막에 남는 점(구 안쪽에서 경계와 가장 먼 점) — Pillow MinFilter 만으로 계산 | 예산 지도 이름표에 적용. 3D 타임랩스 이름표(대기열 10)에도 같은 방식 쓸 수 있음 | 채택(구현) |
| d. 정책 | https://www.tubefilter.com/2026/08/10/youtube-partner-program-ad-eligibility-requirements-shorts/ · https://www.newscaststudio.com/2026/08/10/youtube-partner-program-monetization-changes-2027/ | 11월 새 발표 없음. 2027-02-01 YPP 기준 상향(쇼츠 2천만 회/90일 또는 8천 시간), 기존 회원은 유지, 약관 동의 2027-01-31까지 | 대기열 9(월간 긴 영상) 근거 유지. 파트너 가입 전이라 약관 동의는 해당 없음 | 참고 |
| d. 블로그 SEO | https://www.seroundtable.com/google-november-2026-core-update-42504.html · https://seroundtable.com/google-november-2026-core-update-ranking-volatility-42543.html | Google 2026년 11월 코어 업데이트 11-10 시작(최대 2주). 대량 생성 콘텐츠를 겨냥한다는 공식 언급은 없음, 변동은 비교적 작음 | 서치 콘솔이 11-26 등록이라 비교 기준선 없음. 단지 글 고유성 원칙(대기열 5) 유지 | 참고 |
| d. 운영 | https://petapixel.com/2026/04/30/new-instagram-policies-target-reposted-content/ · https://www.socialpilot.co/blog/instagram-reels-algorithm | Instagram: 순위는 시청 시간·완주 → 공유(보내기) → 좋아요 순으로 변함없음. '독창성' 판정을 계정 단위(한 달 게시물)로 넓힘 — 남의 영상·음원 70% 이상 같으면 노출 제한 | 우리 영상은 모두 직접 렌더라 해당 없음. 공유를 부르는 '내 예산이면?' 질문형 마무리 유지 | 참고(현 방식 유지) |
| d. 운영 | https://keywordseverywhere.com/news/social-algorithm-updates/tiktok-algorithm/ | TikTok 2026 알고리즘 변화 주장은 대부분 블로그발이고 확인된 공식 변경은 없음(미국 합작법인 전환 관련만) | 현 방식(하루 두 번 1편씩) 유지 | 참고 |

### 2026-11-15 (1회차)
| 분야 | 출처 | 한 줄 요약 | 적용 방법 | 결정 |
|---|---|---|---|---|
| a. Claude 스킬 | https://www.tella.com/blog/best-claude-code-skills | 인기 스킬 목록: Remotion(React 영상), 자동 줌·자막(Clipify), B-roll 찾기, frontend-design 등 | Remotion은 Node/React 스택이라 Pillow+ffmpeg 구조와 맞지 않음. '단어 단위 자막', '천천히 미는 줌(Ken Burns)' 아이디어만 참고 | 기각(설치), 아이디어는 보류 |
| a. Claude 스킬 | https://claudemarketplaces.com/skills/antvis/chart-visualization-skills/infographic-creator | 글을 인포그래픽으로 바꾸는 스킬 (AntV) | 블로그 글 요약 인포그래픽 이미지 아이디어. 외부 코드 설치 없이 기존 charts.py로 가능 | 보류 |
| b. 모션 기법 | https://onlinejournalismblog.com/2026/06/23/showing-charts-on-video-here-are-two-essential-techniques-to-make-them-effective/ | 영상 차트의 두 원칙: 단순화(상위 3~5개, 강조 외 회색, 결론형 제목, 범례 대신 직접 표기)와 움직임(내레이션에 맞춰 단계적 공개, 선은 왼→오, 막대는 위로) | 3D 타임랩스에 상위 3개 강조·직접 수치 표기 적용. 기존 장면에는 결론형 제목·회색 처리 | 채택 → 대기열 2 |
| b. 모션 기법 | https://onlinejournalismblog.com/2026/08/10/how-data-journalism-is-done-on-tiktok-six-key-takeaways-from-watching-50-videos/ | 언론사 데이터 숏폼 50편 분석: 평균 84초, 선(15)·막대(11)·지도(4) 위주, 29/33이 애니메이션, 위성사진 같은 새 시도 | 우리 길이(58초 이하)와 차트 종류는 맞음. 사람 얼굴 출연은 우리 원칙(무인)과 맞지 않아 제외 | 참고(현 방식 유지) |
| c. 코드 표현 | https://python-graph-gallery.com/342-animation-on-3d-plot | matplotlib 3D 애니메이션 예시. 3D 막대는 blit가 잘 안 되고 느림 | matplotlib 대신 회전+등각 투영을 직접 계산해 Pillow로 그림 (2배 그린 뒤 축소) | 채택(구현 완료) |
| c. 코드 표현 | https://towardsdatascience.com/how-to-make-a-gif-map-using-python-geopandas-and-matplotlib-cd8827cefbc8 | 시간 변화 지도 애니메이션은 색 범위를 전 프레임에 고정해야 함 | 타임랩스의 색·높이 기준을 12개월 전체 최댓값으로 고정 | 채택(구현 완료) |
| d. 정책 | https://www.tubefilter.com/2026/07/13/youtube-inauthentic-content-monetization-policy-update/ | 2026-07-16 YouTube 수익화 기준 명확화: 템플릿처럼 보이고 연달아 보면 반복적인 영상, 슬라이드쇼, 해설 없는 영상은 수익화 제외. AI 사용 자체는 허용 | 매일 같은 형식의 구별 숏츠는 위험 요인 → 영상마다 고유한 관찰 문장·형식 변주 | 채택 → 대기열 3 |
| d. 운영 | https://outlierkit.com/blog/youtube-updates-july-2026 | 쇼츠 맞춤 썸네일은 파트너 프로그램 채널부터 열림, 데스크톱은 3개 후보 프레임 선택. 시청자 '채널 추천 안 함' 버튼 추가 | 아직 파트너 프로그램 전이라 해당 없음. 첫 프레임이 표지이므로 첫 프레임 품질 유지(타임랩스도 첫 프레임에 막대가 보이게 함) | 보류(파트너 가입 후) |
| d. 애드센스 | https://dev.to/morinaga/why-im-betting-sentence-uniqueness-beats-page-count-for-programmatic-adsense-approval-6n1 · https://snippetcloud-ai.lovable.app/blog/adsense-approval-checklist-developers-2026 | (비공식 경험담) 자동 생성 페이지는 문장 60% 이상이 같은 틀이면 '가치 낮은 콘텐츠'로 거절되기 쉬움, 글 수보다 고유성 | 단지 페이지 확대 시 고유 문장 비율 점검 규칙 추가 | 채택 → 대기열 5 |

비고: 숏폼에서 막대 경주는 20초 이상 집중이 필요해 불리하다는 의견(출처 신뢰도 낮음)이 있어 대기열 4는 상위 5개·선 차트 위주로 바꿨다.

### 2026-11-16 (2회차)
| 분야 | 출처 | 한 줄 요약 | 적용 방법 | 결정 |
|---|---|---|---|---|
| a. Claude 스킬 | https://claudemarketplaces.com/skills/antvis/infographic/infographic-creator · https://botmonster.com/ai/epicinfographics-skill-for-claude/ | 인포그래픽 스킬이 여럿(AntV, EpicInfographics 등). 공통은 '라벨+값' 구조 데이터 → 정해진 템플릿, 'AI 티 나는' 장식 줄이기 | 새 기능은 없음. 우리 charts.py·motion.py가 이미 같은 구조. 장식 최소화 원칙만 유지 | 기각(설치), 참고 |
| b. 모션 기법 | https://advids.co/insights/visualizing-data-accurately-best-practices-for-graphs-charts-and-infographics-in-motion | 애니메이션 차트의 흔한 왜곡 두 가지: 시간 왜곡(달마다 다른 속도), 3D 공간 오용(높이 착시) | 3D 타임랩스는 달마다 같은 간격(1.5초)이고, 화면 아래에 실제 수치(상위 3개)를 숫자로 함께 표기해 높이 착시를 보완 — 현 방식 유지 | 참고(이미 반영) |
| b. 모션 기법 | https://onlinejournalismblog.com/2026/08/10/how-data-journalism-is-done-on-tiktok-six-key-takeaways-from-watching-50-videos/ | (재확인) 숏폼 데이터 영상은 선(15)·막대(11) 위주, 복잡한 차트는 드묾 | 새 형식도 선·막대 위주로 | 참고 |
| c. 코드 표현 | https://open-design.ai/skills/map-animation/ · https://talks.osgeo.org/foss4g-2026/talk/UTMSUJ/ | 지도 애니메이션 스킬(카메라 이동·경로·이름표), Noodles.gl(FOSS4G 2026) | 실제 구 경계 지도는 공개 경계 데이터 라이선스 확인이 필요 → 지금은 타일 지도 유지. 이름표 겹침 해결(지시선)은 대기열 10 | 보류 |
| d. 정책 | https://ppc.land/youtube-doubles-monetization-thresholds-and-adds-a-rolling-shorts-test/ · https://www.tubefilter.com/2026/08/10/youtube-partner-program-ad-eligibility-requirements-shorts/ | 2027-02-01부터 YPP 진입: 구독자 1,000 + 시청 8,000시간/365일 또는 쇼츠 2천만 회/90일. 쇼츠 수익 풀은 90일 1천만 회를 계속 유지해야 지급 (공식 도움말로 재확인 필요) | 쇼츠만으로 수익화는 어려움 → 월 1회 긴 영상으로 시청 시간 경로 검토 | 채택 → 대기열 9 (검토) |
| d. 블로그 SEO | https://www.digitalapplied.com/blog/programmatic-seo-after-march-2026-surviving-scaled-content-ban · https://gsqi.com/marketing-blog/august-2026-google-spam-update-case-studies/ | 2026년 3월·8월·9월 업데이트에서 '대량 생성 콘텐츠 남용'이 주요 단속 대상. AI 사용 자체가 아니라 사용자에게 가치 없는 틀 반복 페이지가 대상 (대행사 블로그, 비공식) | 대기열 5(단지 페이지 고유 문장 비율)와 3(템플릿 반복 회피)의 근거 강화. 글 수 늘리기보다 구별 고유 관찰 우선 | 기존 대기열 강화 |

비고: 3D 타임랩스 대본은 Claude를 부르지 않는 고정 틀이다. 한 달에 한 편이라 반복 위험이 낮고, 숫자 오류 가능성을 없애는 쪽을 택했다.

### 2026-11-17 (사용자 요청 검토: HyperFrames·WhisperX·FFmpeg)
| 분야 | 출처 | 한 줄 요약 | 적용 방법 | 결정 |
|---|---|---|---|---|
| c. 코드 표현 | https://github.com/heygen-com/hyperframes | HeyGen의 HTML→MP4 렌더러(Apache 2.0, 무료). 헤드리스 크롬으로 프레임을 찍고 FFmpeg로 인코딩, GSAP·CSS·Lottie·Three.js 애니메이션 사용, Claude Code용 스킬 제공 | 지금 Pillow 렌더러를 바로 갈아엎지 않고 장면 1종으로 비교 시험 | 채택(시험) → 대기열 12 |
| c. 코드 표현 | https://arxiv.org/abs/2303.00747 · https://github.com/m-bain/whisperX | Whisper 받아쓰기 + wav2vec2 강제 정렬로 단어 단위 시각을 얻음 | 우리는 대본을 이미 알고 있어 받아쓰기가 필요 없음. PyTorch·모델 내려받기로 Actions가 수 분~수십 분 느려짐. 같은 효과를 edge-tts 경계 이벤트로 무료·즉시 얻을 수 있음 | 기각 → 대안을 대기열 11 |
| c. 코드 표현 | FFmpeg | 이미 모든 영상 인코딩·음성 합치기에 사용 중(imageio-ffmpeg) | 남은 활용: 음량 맞춤·전환 효과 | 이미 사용, 보강은 대기열 13 |

### 2026-11-18 (사용자 요청: 실거래가 콘텐츠 다양화 레퍼런스)
| 분야 | 출처 | 한 줄 요약 | 적용 방법 | 결정 |
|---|---|---|---|---|
| d. 운영 | https://onlinejournalismblog.com/2026/08/10/how-data-journalism-is-done-on-tiktok-six-key-takeaways-from-watching-50-videos/ | 틱톡 데이터 저널리즘 50편 분석: 90초 이내, 같은 목소리·틀 유지, 단순 차트 하나(선·막대), 확대·강조·숫자 애니메이션, 틀 안에서 변주 | 형식을 늘리되 색·목소리·제목 틀은 통일. 복잡한 차트(누적 영역 등)는 피함 | 채택(원칙) |
| d. 운영 | https://kbthink.com/realestate/basics/blog/260917.html | KB 칼럼 "3·5·7억 예산으로 어디까지": 예산 구간별 지도 핀 + 단지 목록 + 면적·연식 기준 | 우리는 구별 중위가로 예산 구간 색칠 지도(구 경계 이미 보유) | 채택 → 대기열 14 |
| d. 운영 | https://kbthink.com/realestate/basics/blog/250729.html | 같은 예산대 단지끼리 토너먼트로 비교하는 '월드컵' 형식 | 단지 대신 구 2개 비교 VS 형식으로 응용(주관 평가 없이 숫자 라운드만) | 채택 → 대기열 16 |
| d. 운영 | https://fluxnote.io/guides/guess-the-price-video-ad-for-real-estate-agents · https://theclose.com/news/news-youtube-shorts-ideas-real-estate-agents/ | '가격 맞히기'와 주간 시장 요약이 부동산 숏폼의 대표 형식(홍보성 글이라 효과 수치는 미검증) | 실거래가 공개 퀴즈, 정답은 DB 값 | 채택 → 대기열 15 |
| d. 운영 | https://www.khan.co.kr/article/202606082020005/ · 호갱노노 '신고가' 탭 | 언론·앱은 구별 신고가 비율, 초고가 단지 사례를 자주 다룸 | 신고가는 이미 사용 중. 비율 순위는 대기열 17 순환에 포함 가능 | 참고 |
| d. 운영 | https://www.data.go.kr/data/15126474/openapi.do | 국토교통부 아파트 전월세 실거래가 상세 API(LAWD_CD·DEAL_YMD, 매매와 같은 형식). 오피스텔 매매·전월세 API도 있음 | 전월세만 우선 추가(전세가율). 오피스텔은 니치가 흐려져 보류 | 채택 → 대기열 20 |
| d. 운영 | 리치고 앱 소개, 임장 영상 흐름 | 투자점수·학군 순위, 현장 임장 영상 | 투자 점수는 투자 권유 위험, 임장은 촬영 필요, 매물 호가 비교는 사이트 약관 문제 | 기각 |

### 2026-11-18 (사용자 요청: 사진·영상 자료 출처 확대)
원인 진단: 최근 숏츠 7편 중 5편이 배경 없음. ① 실험 변수 photo가 1/3 확률로 일부러 off ② 위키미디어에서 구별 조건(가로·1400px·허용 라이선스·인물 제외)을 통과하는 후보가 0~2개인 구가 많음 ③ Pexels 키 없음.
조치: off를 실험에서 빼고, 스톡 영상 → 구 사진 → 서울 공통 사진(Pixabay 사진 + 위키미디어 서울 풍경) 순으로 시도, 모두 실패할 때만 그라데이션.

| 분야 | 출처 | 한 줄 요약 | 적용 방법 | 결정 |
|---|---|---|---|---|
| 자료 | https://www.pexels.com/api/key/ | 11-18 확인: "New API key issuance is currently paused" 그대로 | 매일 점검이 계속 확인 | 보류 |
| 자료 | https://pixabay.com/api/docs/ | 기존 키로 사진 검색도 가능(가로·min_width·safesearch), 주소 영구 링크 금지·24시간 캐시 | 서울 공통 사진 후보로 사용, 매번 새로 검색해 내려받음, 인물 태그 제외 | 채택(구현) |
| 자료 | https://api.openverse.org/v1/images/ | 키 없이 CC0·PDM·BY 필터 검색 가능하나, 구 이름 검색 결과가 1~3건이고 대부분 위키미디어 중복. 익명 한도 낮음 | 이득 작음 | 보류 |
| 자료 | https://www.data.go.kr/en/data/15101753/openapi.do (한국관광공사 TourAPI) | 관광지 대표 사진과 공공누리 유형 제공, 구 단위 조회 가능. 다만 sigunguCode가 법정동 코드로 바뀌는 중이고 사진 크기 미확인 | 국문 관광정보 서비스 활용신청 후 구별 사진 후보로 추가 가능 | 채택(구현) — 11-18 활용신청 승인, 구 사진 후보에 공공누리 1유형만 추가. 법정동 코드(시도 11 + 시군구 3자리) 사용, 실제 응답은 11-19 실행 로그 '[assets]' 줄로 확인 |
| 자료 | https://mediahub.seoul.go.kr/archives/2006984 (서울역사아카이브) | 공공누리 1유형 사진 2.6만 건, 근현대·시정 사진 위주, API 없음 | 옛 사진이라 현재 시세 영상 배경엔 부적합 | 기각 |
| 자료 | https://api.coverr.co/docs · Mixkit | Coverr API는 로고 표기 요구·상업 이용 제한 문구, Mixkit은 API 없음 | — | 기각 |

