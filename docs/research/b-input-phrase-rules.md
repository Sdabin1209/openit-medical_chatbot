# B 입력 문구 규칙: A 출력과 문진표로 B 입력을 다시 만드는 법

> **이 문서의 규칙 정리는 참고 자료일 뿐 명세가 아니다(Q80).** 모델 입력은 학습 데이터의 *모양*을 따르고 문자열은 따르지 않는다. 아래의 재현율과 조사·숫자 규칙은 학습 문구가 어떻게 생겼는지 보여 주는 자료이고, 서비스가 따라야 할 요구가 아니다. 서비스는 문구를 데이터에서 찾아 넣을 뿐 언어 처리를 하지 않는다(2026-11-29 바로잡는 설계).

학습 데이터(`NoneCommit/openit-dataset1118/`)를 줄 단위로 읽어 분석했다. B(상담 모델) 입력의 각 필드가 A(해석 모델) 출력, 세션의 저장 값, 문진표 데이터 중 무엇으로 정해지는지 정리했다. 문진표 데이터 파일이 담아야 할 것은 마지막 장에 모았다.

- 전제(제품 결정):
  - 다음 문항은 프레임워크가 정한다. A의 next_item은 쓰지 않는다.
  - 문항마다 질문 문구는 하나다. 그래서 `next.text`는 설명하지 않는다.
- 분석 스크립트는 `/tmp/openit-phrase/`에 있고 저장소에는 넣지 않았다. 검증은 `build.py`가 한다. train에서 문구 표를 배우고, 그 표로 train·val·test의 B 입력을 다시 만들어 정답과 비교한다.
- 숫자는 train 기준이다. val·test는 따로 적었다.

## 0. 결론

| split | A·B 짝 | 다시 만든 B 입력이 정답과 같음(`next.text` 제외) |
|---|---|---|
| train | 53,335 | 53,335 (100%) |
| val | 5,939 | 5,939 (100%) |
| test | 6,543 | 6,543 (100%) |

- train에서 배운 표만으로 val·test를 모두 재현했다. val·test에만 있는 문구나 조합은 없다.
- 예외는 하나다. REDIRECT가 CONFIRM 뒤에 올 때 `current` 값은 A 입력에 없어 직전 턴에서 가져와야 한다(6장). 이런 행은 train 812, val 102, test 93개다.
  - 이 중 boolean 칸 376행(train)은 저장 값을 뒤집으면 `current`가 나온다.
  - 나머지(숫자·선택지)는 직전 턴의 CONFIRM 출력이 있어야 한다.

## 1. 데이터 구조와 짝

- 모든 행의 system 문장은 A용 하나, B용 하나뿐이다. 모든 행이 `human_review=auto_only`다.
- 짝 맞추기:
  - A의 scenario_id는 모두 다르다(train 55,735개).
  - B는 54,086행에 id가 54,078개다. 겹치는 id는 `start_*` 6개뿐이다. START 행은 같은 id가 2~3번 나오고 `next.text`만 다르다.
- train에서 id를 공유하는 짝은 53,335개이고 모두 1:1이다.
  - B에만 있는 행: SKIP/LIMIT_REACHED 657행(`…_limit_skip_L_####_v#_bonly`), START 94행
  - A에만 있는 행: 2,400행(`c_{문항}_P21_followup_T_train####_v0`). NEXT 1,946행과 REASK/MISSING 454행이다. B 쪽 짝이 없다.
  - val은 짝 5,939, LIMIT 84, START 12, A에만 300이다. test는 짝 6,543, LIMIT 86, START 13, A에만 300이다.
- 직렬화: A·B의 user 내용과 A의 assistant 내용은 모두 `json.dumps(obj, ensure_ascii=False, sort_keys=True)`의 결과와 바이트 단위로 같다(모든 split의 모든 행).
  - 키는 중첩된 것까지 사전순이다.
  - 구분자는 기본값 `", "`·`": "`이다.
  - 서비스도 같은 방식으로 직렬화해야 학습 때와 같은 조건이 된다.
- `user_utterance`는 A 입력의 값을 그대로 쓴다.

## 2. topic

- **규칙:** 다음 순서로 고른 문항(이하 "topic 문항")의 주제 구절을 쓴다.
  1. targets가 있으면 `targets[0]`이 속한 문항
  2. 없으면 `values[0]`이 속한 문항
  3. 그것도 없으면 `question_id`
- 재현: train·val·test 100%다.
- 다른 후보와 비교(train):
  - `question_id`만 쓰면 47,364/53,335다. 지난 문항을 고친 CORRECT 4,097행과 지난 문항을 확인하는 CONFIRM 2,242행이 틀린다.
  - next_item을 쓰면 37,298이다.
- `values`에 문항이 여럿 섞인 행은 134개(train)다. 예: Q4 답과 Q4_1.status, Q8_1·Q9_1·Q10의 0일. 이때도 첫 값의 문항을 쓰면 맞는다.
- 문항마다 구절은 하나다. 구절이 둘 이상인 문항은 **없다.**

| 문항 | topic | hold(문항 전체) |
|---|---|---|
| Q1.D01 | 뇌졸중(중풍) 진단을 받았는지와 지금 약을 먹는지 | 뇌졸중(중풍) |
| Q1.D02 | 심근경색이나 협심증 진단을 받았는지와 지금 약을 먹는지 | 심근경색이나 협심증 |
| Q1.D03 | 고혈압 진단을 받았는지와 지금 약을 먹는지 | 고혈압 |
| Q1.D04 | 당뇨병 진단을 받았는지와 지금 약을 먹는지 | 당뇨병 |
| Q1.D05 | 이상지질혈증 진단을 받았는지와 지금 약을 먹는지 | 이상지질혈증 |
| Q1.D06 | 폐결핵 진단을 받았는지와 지금 약을 먹는지 | 폐결핵 |
| Q1.D07 | 우울증 진단을 받았는지와 지금 약을 먹는지 | 우울증 |
| Q1.D08 | 조기정신증 진단을 받았는지와 지금 약을 먹는지 | 조기정신증 |
| Q1.D09 | C형간염 진단을 받았는지와 지금 약을 먹는지 | C형간염 |
| Q1.D10 | 만성폐쇄성폐질환 진단을 받았는지와 지금 약을 먹는지 | 만성폐쇄성폐질환 |
| Q1.D11 | 암이나 그 밖의 병 진단을 받았는지와 지금 약을 먹는지 | 암이나 그 밖의 병 |
| Q2.D01~D05 | 부모·형제자매 중 {질병}을 앓았거나 그 병으로 돌아가신 분이 있는지 | 가족 중 {질병} |
| Q3 | B형간염 바이러스 보유자인지 | B형간염 보유 여부 |
| Q4 | 일반담배를 평생 5갑(100개비) 이상 피운 적이 있는지 | 흡연 경험 |
| Q4_1 | 일반담배를 지금 피우는지, 피운 기간, 하루 개비 수, 끊은 지 얼마나 됐는지 | 일반담배 |
| Q5 | 가열담배(아이코스·글로 등)를 써 본 적이 있는지 | 가열담배 경험 |
| Q5_1 | 가열담배를 지금 쓰는지, 쓴 기간, 하루 개비 수, 끊은 지 얼마나 됐는지 | 가열담배 |
| Q6 | 액상형 전자담배를 써 본 적이 있는지 | 액상형 전자담배 경험 |
| Q6_1 | 최근 한 달 동안 액상형 전자담배를 쓴 날 수 | 액상형 전자담배 쓴 날 수 |
| Q7 | 지난 1년 동안 술을 얼마나 자주 마시는지(일주일·한 달·1년에 몇 번) | 술 마시는 횟수 |
| Q7_1 | 술 마시는 날 평소에 마시는 양 | 평소 마시는 양 |
| Q7_2 | 지난 1년 중 가장 많이 마신 날 하루에 마신 양 | 가장 많이 마신 날의 양 |
| Q8_1 | 숨이 많이 찰 정도로 힘든 운동을 일주일에 며칠 하는지 | 힘든 운동 하는 날 수 |
| Q8_2 | 숨이 많이 찰 정도로 힘든 운동을 하는 날 하루에 얼마나 하는지 | 힘든 운동 하는 시간 |
| Q9_1 | 숨이 약간 찰 정도의 운동을 일주일에 며칠 하는지 | 숨이 약간 차는 운동 하는 날 수 |
| Q9_2 | 숨이 약간 찰 정도의 운동을 하는 날 하루에 얼마나 하는지 | 숨이 약간 차는 운동 시간 |
| Q10 | 최근 1주일 동안 근력 운동을 한 날 수 | 근력 운동 한 날 수 |

- Q2의 {질병}은 D01부터 차례로 뇌졸중(중풍), 심근경색이나 협심증, 고혈압, 당뇨병, 암이나 그 밖의 병이다. 표에는 템플릿으로 줄였지만, 데이터 파일에는 문항마다 완성된 문장으로 넣는다.

## 3. known

### 3.1 어떤 값이 들어가나
- **규칙:** 이번 턴 A 출력의 `save=true` 값만 쓴다. 순서는 A 출력 순서이고, 구절은 `", "`로 잇는다. 재현: train·val·test 100%다.
- 위 규칙의 예외:
  - **CONFIRM이면 언제나 `""`이다.** 저장 값이 있어도 마찬가지다(train 628행). 예: 단위만 저장되고 양이 CONFLICT인 경우. 그 값은 previous/current로만 전한다.
  - **SKIP/LIMIT_REACHED면 언제나 `""`이다**(827행 모두).
- 다른 문항이나 state의 값은 넣지 않는다. 예외는 Q7.frequency의 기준 기간이다(3.3).
- 저장할 값이 없으면 `""`다. 키는 START를 빼고 언제나 있다.
- 행동별로 보면 다음과 같다.
  - REASK는 일부 칸이 저장되면 비지 않는다(1,458행). 예: "지금 약 먹음".
  - HOLD·SKIP·REDIRECT는 학습 데이터에서 A가 저장 값을 낸 적이 없다. 그래서 일반 규칙에 따라 `""`이다.
  - NEXT도 `values: []`이면(확인 질문에 "맞아요"라고 답한 P17_F2 등 620행) `""`이다.

### 3.2 칸별 구절
- boolean: 참/거짓 구절

| 칸 | true | false |
|---|---|---|
| Q1.*.diagnosed | 진단 받음 | 진단 안 받음 |
| Q1.*.on_medication | 지금 약 먹음 | 지금 약 안 먹음 |
| Q2.*.family_history | 앓은 분 있음 | 앓은 분 없음 |
| Q4.answer | 5갑 넘게 피운 적 있음 | 피운 적 없음 |
| Q5.answer, Q6.answer | 써 본 적 있음 | 써 본 적 없음 |
| Q7.does_not_drink | 지난 1년 술 안 마심 | 술 마심 |

- 선택지 코드:
  - Q3.answer: yes→보유자임, no→보유자 아님, unknown→보유 여부 모름
  - Q6_1.use_pattern: daily→최근 한 달 매일 씀, days_1_2→최근 한 달 1~2일 씀, days_3_9→최근 한 달 3~9일 씀, days_10_29→최근 한 달 10~29일 씀
  - Q4_1.status: current→지금 피움, former→끊음
  - Q5_1.status: current→지금 씀, former→끊음
- 숫자 템플릿(`{n}`은 숫자. x.5가 아니면 정수로 쓴다):

| 칸 | 템플릿 | 예 |
|---|---|---|
| Q4_1.total_years / Q5_1.total_years | 피운 기간 {n}년 / 쓴 기간 {n}년 | 피운 기간 20년 |
| Q4_1·Q5_1.daily_count | 하루 {n}개비 | 하루 3.5개비쯤 |
| Q4_1·Q5_1.years_since_quit | 끊은 지 {n}년, **0.5는 "반년"** | 끊은 지 반년(31행) |
| Q8_1.days, Q9_1.days | 일주일에 {n}일 | 일주일에 0일 |
| Q10.days | 최근 일주일 {n}일 | 최근 일주일 5일쯤 |
| Q8_2·Q9_2.duration_minutes | 하루 {시간} | 하루 1시간 30분 |

- 시간 변환: 60분 미만은 "{m}분"이다. 60분 이상은 "{h}시간"이고, 나머지가 있으면 "{h}시간 {m}분"이다. 60분 이상인 저장 값은 세 split을 합쳐 374개다.
- 두 칸을 묶어 한 구절로 쓰는 경우:
  - **Q7.frequency + Q7.unit** → "{기간} {n}번". 기간은 week→일주일에, month→한 달에, year→1년에다. 예: "1년에 10번", "일주일에 2.5번쯤"
    - 같은 출력에 unit이 없고 **state의 Q7.unit이 ANSWERED면 그 단위를 쓴다**(CORRECT 62행. 예: "일주일에 3번").
    - unit이 MISSING이면 "{n}번 (기준 기간은 아직 모름)"이다(34행).
    - unit만 저장되면 "{기간} 기준"이다. week→일주일 기준, month→한 달 기준, year→1년 기준.
  - **Q7_x[술].amount + unit** → "{술}{n}{단위}"
    - 술: soju 소주, beer 맥주, makgeolli 막걸리, wine 와인, spirits 양주(위스키 등)
    - 단위: glass 잔, bottle 병, can 캔, cc cc
    - 예: "맥주 2캔", "막걸리 2병, 맥주 1500cc"
    - amount만 있으면 "{술} {n} (단위는 아직 모름)"이다(219행).
    - unit만 있으면 "{술}, 단위 {단위} (양은 아직 모름)"이다(125행).
    - 술이 여러 종류면 A 출력 순서대로 `", "`로 잇는다(3,010행).
- 문항이 섞일 때(134행): 앞 구절과 문항이 바뀌는 첫 구절에만 "{문항 라벨}: "을 붙인다. 첫 값의 문항에는 붙이지 않는다.
  - 라벨은 hold(문항 전체) 라벨과 같다.
  - 예: "5갑 넘게 피운 적 있음, 일반담배: 끊음, 피운 기간 20년"
  - 예: "일주일에 0일, 숨이 약간 차는 운동 하는 날 수: 일주일에 0일쯤, 근력 운동 한 날 수: 최근 일주일 0일쯤"

### 3.3 precision
- `approximate`는 숫자 구절 끝에 "쯤"을 붙인다.
  - 대상: days 1,400, amount 2,369, frequency 225, duration 185, daily_count 185, total_years 103개
  - 술은 단위 뒤에 붙는다(예: "막걸리 3병쯤"). 횟수는 "번" 뒤에 붙는다.
- boolean과 선택지의 `approximate`는 **아무 표시도 하지 않는다.** 예: Q4.answer 93, diagnosed 116, does_not_drink 30, use_pattern 272개
- 저장된 값의 precision은 exact나 approximate뿐이다. `unspecified`는 저장되지 않은 null 값에만 나온다.
- unit과 years_since_quit에는 approximate가 없다.
- state에는 precision이 없다. 그래서 state에서 만든 구절(previous, 3.2의 기준 기간)에는 "쯤"이 없다.

## 4. ask

- **있는 행:** REASK 전부, CONFIRM 전부, 그리고 REASK·CONFIRM 뒤의 REDIRECT(6장)다. 그 밖의 행에는 키가 없다.
- **정하는 것:** 행동, reason, targets 칸 묶음(술 종류는 뺀 것), 그리고 술 문항에서는 같은 A 출력의 저장된 짝 칸 값이다.
  - 짝 칸 값이 state에서 온 행은 없다(술 MISSING ask 268행 모두 이번 출력의 save=true 값).
  - "3번이 … 기준인지"의 3도 이번 출력의 Q7.frequency다.
- 칸 묶음이 여럿이면 칸 순서(diagnosed, on_medication)대로 칸별 문구를 `", "`로 잇는다. A의 targets와 values는 언제나 문진표 칸 순서다.

**4.1 MISSING과 UNCLEAR_TARGET**: 두 reason은 같은 칸별 문구를 쓴다.

| 칸 | 문구 |
|---|---|
| Q1.*.diagnosed | {질병} 진단을 받은 적이 있는지 |
| Q1.*.on_medication | 지금 {질병} 약을 먹는지 |
| Q2.*.family_history | 가족 중에 {질병}을 앓은 분이 있는지 |
| Q3.answer | B형간염 보유자라고 들은 적이 있는지 (UNCLEAR_TARGET만) |
| Q4.answer / Q5.answer / Q6.answer | 담배를 피운 적이 있는지 / 가열담배를 피운 적이 있는지 / 액상형 전자담배를 쓴 적이 있는지 |
| Q4_1.total_years | 모두 몇 년 피웠는지 |
| Q4_1·Q5_1.years_since_quit | 끊은 지 몇 년 됐는지 |
| Q7.unit | **{n}번이** 일주일에·한 달에·1년에 중 어느 기준인지 |
| Q7_1[술].amount | 술 마시는 날 평소에 **{술}{을/를} 몇 {단위}** 마시는지 |
| Q7_2[술].amount | 가장 많이 마신 날 **{술}{을/를} 몇 {단위}** 마시는지 |
| Q7_x[술].unit | **{술} {n}{이/가}** 병·잔·캔 중 어느 단위인지 |

- {질병}은 Q1·Q2 hold 라벨에서 "가족 중 "을 뺀 것이다.
- 예: "지금 고혈압 약을 먹는지", "와인 3이 병·잔·캔 중 어느 단위인지", "막걸리 4가 …", "술 마시는 날 평소에 와인을 몇 잔 마시는지"
- 조사:
  - 을/를은 술 이름으로 정한다. 와인만 "을"이고 나머지는 "를"이다. "양주(위스키 등)를"도 "를"이다.
  - 이/가는 숫자를 읽은 소리로 정한다. 끝자리가 0·1·3·6·7·8이면 "이", 2·4·5·9와 x.5면 "가"다. 관측한 숫자는 0.5·1·1.5·2·3·4·5·6·7·10이고 모두 맞는다.

**4.2 reason별 문구**: targets 칸 하나에 대한 문구다.

| reason | 칸 | 문구 |
|---|---|---|
| VAGUE_QUANTITY, MISSING_NUMBER | Q8_1·Q9_1.days | 일주일에 며칠인지 숫자로 |
| 〃 | Q10.days | 최근 일주일 중 며칠인지 숫자로 |
| 〃 | Q7.frequency | 일주일이나 한 달에 몇 번인지 숫자로 |
| OUT_OF_RANGE | Q8_1·Q9_1·Q10.days | 일주일은 7일이니 일주일 중 며칠인지 다시 |
| 〃 | Q8_2·Q9_2.duration_minutes | 하루는 24시간이니 하루에 몇 시간·몇 분인지 다시 |
| 〃 | Q6_1.use_pattern | 한 달은 길어야 31일이니 최근 한 달 중 며칠인지 다시 |
| RANGE_SPANS_OPTIONS | Q6_1.use_pattern | 최근 한 달 동안 며칠 썼는지 하나의 숫자로 |
| INVALID_OPTION | Q3.answer | B형간염 보유자라고 들은 적이 있는지, 아닌지, 검사를 안 해 봐서 모르는지 |
| COUNT_EXCEEDS_DAYS | Q7.{frequency,unit} | 술을 마신 날을 기준으로 그 기간에 며칠(몇 번) 마시는지 |
| UNPARSED_VALUE | Q7.frequency | 마시는 횟수를 다시 |
| BEVERAGE_MISSING | Q7_x.{amount,unit}(술 없음) | 어떤 술이었는지 |
| OTHER_BEVERAGE | Q7_x.{amount,unit}(술 없음) | 그 술이 소주·맥주·막걸리·와인·양주 중 어떤 술과 비슷한지(도수를 알면 도수) |
| UNKNOWN_UNIT | Q7_x[술].unit | {술}{을/를} 병·잔·캔 같은 단위로 치면 얼마나인지 |
| CONFIRM / CONFLICT_WITH_PREVIOUS | 모든 칸 | 이번에 말한 값(current)이 맞는지, 아까 말한 값(previous)이 맞는지 |
| CONFIRM / CONFLICT_MAX_BELOW_USUAL | Q7_2[술].{amount,unit} | 가장 많이 마신 날의 양이 맞는지(평소보다 적게 나옴) |

- 학습된 (reason, 칸 묶음) 조합은 위 두 표가 전부다(train에 REASK·CONFIRM 키 124개).
- 학습되지 않은 조합의 예:
  - Q1.D01 UNCLEAR_TARGET
  - Q4_1.status·daily_count REASK
  - Q5_1.total_years REASK
  - Q3 MISSING
- 칸별 문구 표가 있으면 이런 조합도 기계적으로 만들 수 있다. 다만 학습되지 않은 모양이다(요구사항 Q64).

## 5. hold

- **있는 행:** HOLD·SKIP 전부(train 4,879행)와 SKIP/LIMIT_REACHED 전부(657행)다.
- **규칙:** topic 문항의 문항 전체 라벨(2장 표)을 쓴다. 단 하나의 예외가 있다.
  - targets가 status 하나뿐이면 Q4_1은 "일반담배 중 지금 피우는지", Q5_1은 "가열담배 중 지금 쓰는지"다(HOLD/UNCERTAIN 30·57행).
  - Q7.frequency 하나만 HOLD해도 "술 마시는 횟수"로 문항 라벨과 같다.
- LIMIT_REACHED에서는 언제나 문항 전체 라벨이다. 예: Q4_1이면 "일반담배" 21/21.
- 재현은 100%다.

## 6. previous / current

**CONFIRM**(train 4,215행, 100% 재현)

| reason | previous | current |
|---|---|---|
| CONFLICT_WITH_PREVIOUS | 대상 칸의 **저장 값**(state, ANSWERED)을 3장 규칙으로 렌더링한 것 | 이번 A 출력의 대상 칸 값(CONFLICT)을 렌더링한 것 |
| CONFLICT_MAX_BELOW_USUAL | "평소 " + **Q7_1의 같은 술** 저장 값(amount+unit) | Q7_2 대상 칸 값 |

- amount가 대상이면 렌더링에 같은 술의 unit을 함께 넣는다. 예: previous "소주 2잔", current "소주 4잔".
- Q7.frequency가 대상이면 기준 기간을 state의 Q7.unit에서 가져온다. 예: "한 달에 4번" / "한 달에 3번".
- "평소 맥주 4병"과 "맥주 2병"의 차이는 reason에서 온다. MAX_BELOW_USUAL만 Q7_1 값을 쓰고 "평소 "를 붙인다.
- previous와 current에는 "쯤"이 나온 적이 없다(0/4,215).

**REDIRECT가 이어 받는 경우**(4장 ask 포함)
- train 7,013개 REDIRECT 중 1,210행이 해당한다.
  - ask만 있는 행: 398
  - ask·previous·current가 있는 행: 812
- 모두 ASK_MEANING이다(P18_ask_back_M1, P17_confirm_reply_F5 계열). 직전 턴이 REASK나 CONFIRM이었다는 뜻이다.
- ask만 있는 398행:
  - A 입력 state에 지금 문항 칸이 `MISSING`(value null)으로 있다. 모두 Q1.*.on_medication이다.
  - ask는 그 칸의 4.1 문구다. 예: "지금 조기정신증 약을 먹는지".
  - REDIRECT 가운데 state에 MISSING·UNCLEAR가 있는 행은 정확히 이 398행이다. 그래서 **A 입력(state)만으로 재현된다**(train·val·test 398·43·46행 모두).
- ask·previous·current가 있는 812행:
  - state에는 저장 값(ANSWERED)만 있다.
  - ask는 CONFLICT_WITH_PREVIOUS 고정 문구다.
  - previous는 state에서 지금 문항 칸 하나를 렌더링한 것이다. 812/812가 칸 하나로만 맞는다.
  - **current는 A 입력에 없다.** CONFLICT 값은 저장되지 않으므로 state에 들어가지 않는다(state의 status는 ANSWERED·MISSING·UNCLEAR뿐이다).
    - boolean 칸 376행: 저장 값을 뒤집으면 current가 맞는다.
    - 숫자·선택지 칸 436행: 398행은 current_question 글에 숫자가 보인다. 9행은 글에도 없다. 29행은 숫자 없는 선택지 구절이다.
  - Q1처럼 칸이 둘인 문항에서는 어느 칸이 충돌했는지도 state만으로는 알 수 없다.
  - 그래서 **직전 턴의 CONFIRM 출력(대상 칸과 CONFLICT 값)을 세션에 남겨야 한다.**
- 다턴 사슬이 있는지 확인했다.
  - scenario_id 모양은 `c_{문항}_P{nn}_{계열}[_{하위}]_{일련번호}_v{k}`다. 턴 번호가 없다.
  - 같은 일련번호의 `_v0~_v3`는 A 출력이 같고 환자 말만 다른 바꿔 말하기 변형이다. 9,094개 묶음 모두 A 출력이 같고 말이 모두 다르다.
  - A의 current_question이 데이터의 어떤 B 출력과 글자 그대로 같은 행은 31,009/53,335(58%)다.
    - REDIRECT/prev는 812행 중 791행이 그렇다. 그러나 맞는 B 행은 **다른 시나리오**, 흔히 다른 문항의 P06_conflict CONFIRM이다. 예: `c_Q1.D03_P17…`의 current_question이 `c_Q1.D01_P06_conflict_0191_v0`의 B 출력과 같다.
    - 곧 current_question은 B 출력 모음에서 빌려 온 것이다. 시나리오가 다턴 사슬을 이루지 않는다.
  - 결론: 학습 데이터는 한 턴짜리 표본이다. "직전 턴"은 데이터 안에서 따라갈 수 없다.
- 서비스 규칙(권장):
  - REASK·CONFIRM을 보낸 B 입력의 `ask`·`previous`·`current`를 세션에 "되묻는 중" 상태로 둔다.
  - 그 문항에 대해 REDIRECT가 나오면 그 값을 그대로 다시 넣는다.
  - 다른 행동이 나오면 지운다.
  - REDIRECT의 다른 reason(OFF_TOPIC 등)이 REASK·CONFIRM 뒤에 온 예는 데이터에 없다. 이 경우는 학습되지 않은 모양이다.

## 7. note

- A의 `note`를 그대로 복사한다. 나오는 곳은 REDIRECT/OUT_OF_SCHEMA뿐이다(train 1,216행, 100%). 예: "고양이 알레르기".
- A에 note가 없으면 B에도 키가 없다.

## 8. reason

- A의 `reason`을 그대로 복사한다. A에 없으면 B에도 키가 없다(NEXT, CORRECT, START). 재현은 100%다.
- A의 reason 22종은 모두 B에도 나온다. **B에만 있는 것은 LIMIT_REACHED 하나다.**
- SKIP/LIMIT_REACHED B 입력의 모양(train 657, val 84, test 86행 모두 같다):
```json
{"action": "SKIP", "hold": "<topic 문항 전체 라벨>", "known": "", "next": {"question_id": "<다음 문항>", "text": "<질문 문구>", "type": "NEXT"}, "reason": "LIMIT_REACHED", "topic": "<건너뛰는 문항의 topic>", "user_utterance": "<이번 턴 환자 말>"}
```
- 이 모양의 특징:
  - `next.type`은 언제나 NEXT다. END인 예는 없다. 요구사항대로 END면 B를 부르지 않는다.
  - `known`은 언제나 `""`이다.
  - ask·previous·current·targets는 없다.

## 9. next.type

| 행동 | type |
|---|---|
| NEXT, CORRECT, HOLD, SKIP(LIMIT 포함), START | 다음 문항이 END면 `END`, 아니면 `NEXT` |
| REASK, CONFIRM, REDIRECT | `SAME`(END인 예는 없다) |

- END는 `{"type": "END"}`만 쓴다. question_id와 text가 없다. train에서 NEXT 1,209, CORRECT 1,069, SKIP 121, HOLD 57행이다.
- SAME일 때 question_id는 다음과 같다.
  - REASK·CONFIRM: 대상 칸의 문항이다. CONFIRM은 2,242행이 지난 문항이다.
  - REDIRECT: `question_id`다.
- 데이터에서는 `next.question_id`가 A의 next_item과 100% 같다. 서비스에서는 프레임워크가 정한다.

## 10. START

- B에만 있다. train 94, val 12, test 13행이다.
- 모양: `{"action": "START", "next": {"question_id": "Q1.D01", "text": "...", "type": "NEXT"}, "topic": "<Q1.D01 topic>"}`
- known, user_utterance, reason은 없다. topic은 첫 문항의 topic 구절이다.

## 11. A 입력(서비스가 만드는 쪽)

- **current_question:** 직전 턴의 상담원 말(B 출력)이다. 첫 턴은 START에 대한 B 출력이다.
- **state:** `{칸 키: {"status", "value"}}`이다. 키는 사전순이고 precision은 없다. 들어가는 칸은 다음 세 가지다.
  1. **직전 문항과 참조 문항의 저장 값**
     - 모두 `status: "ANSWERED"`다. 고친 값도 ANSWERED다.
     - 저장된 칸만 넣는다. 일부 칸만 저장됐으면 그 칸만 넣는다. 예: former가 아닌 Q4_1에는 years_since_quit가 없다.
     - 저장 값이 없는 문항은 빠진다. 앞 문항을 SKIP한 뒤에는 state가 `{}`인 행이 많다.
  2. **지금 문항의 저장 값**(ANSWERED)
     - CORRECT·CONFIRM 판단에 쓴다. 예: Q10을 다시 말하면 Q10.days가 들어간다.
  3. **지금 문항에서 되묻는 중인 칸**(직전 턴 REASK의 대상 칸)
     - A가 준 status(MISSING 또는 UNCLEAR)와 `value: null`로 넣는다.
     - reason이 MISSING·UNCLEAR_TARGET·BEVERAGE_MISSING·MISSING_NUMBER면 대상 칸 status가 MISSING이다. 나머지 reason은 UNCLEAR다.
     - 술 칸은 술 종류가 붙은 키로만 나온다(`Q7_1[soju].amount`).
     - CONFLICT·UNKNOWN·REJECTED는 state에 나오지 않는다.
- 문항별로 직전 문항과 참조 문항이 무엇인지 정리했다. 아래 표의 집합만 쓴다는 규칙은 train·val·test 68,817행에서 100% 성립한다. 직전 문항은 적용되는 바로 앞 문항이다.

| 지금 문항 | 직전 문항(분기로 건너뛰면 그 앞) | 참조 문항 |
|---|---|---|
| Q1.D01 | 없음 | 없음 |
| Q1.D02~Q4, Q4_1, Q6_1, Q7_1, Q8_2 | 바로 앞 문항(Q1.D11→Q2.D01, Q2.D05→Q3 등) | 없음 |
| Q5 | Q4_1, 아니면 Q4 | **Q4** |
| Q5_1 | Q5 | **Q4_1** |
| Q6 | Q5_1, 아니면 Q5 | **Q5** |
| Q7 | Q6_1, 아니면 Q6 | 없음 |
| Q7_2 | Q7_1 | Q7_1(직전과 같음) |
| Q8_1 | Q7_2, 아니면 Q7(안 마심) | 없음 |
| Q9_1 | Q8_2, 아니면 Q8_1(0일) | **Q8_1** |
| Q9_2 | Q9_1 | **Q8_2** |
| Q10 | Q9_2, 아니면 Q9_1 | **Q9_1** |

- 참조 문항은 "아까랑 같아요"에 쓰는 짝 문항이다. 예: Q9_1 "그것도 마찬가지로 6일이에요" → state의 Q8_1.days. Q7_2는 MAX_BELOW_USUAL 판단에 Q7_1을 본다.
- 분기의 부모는 따로 넣지 않는다. 예: Q7_2에는 Q7이 없고, Q7에는 Q6_1이 있으면 Q6이 없다.

## 12. B 출력 길이(문자 수)

| split | 행 | 최대 | p99 | 평균 | 가장 긴 행동 |
|---|---|---|---|---|---|
| train | 54,086 | **139** | 101 | 62.7 | REDIRECT(ASK_HOW, `c_Q1.D05_P18_ask_back_M2_10005_v0`) |
| val | 6,035 | 133 | 102 | 63.1 | REDIRECT |
| test | 6,642 | 134 | 102 | 62.8 | REDIRECT |

- train의 행동별 최대: NEXT 126, HOLD 118, REASK 115, SKIP 113, CORRECT 105, START 96, CONFIRM 95, LIMIT_REACHED 81

## 13. 문진표 데이터 파일에 필요한 것

**13.1 구조 정보**(B 입력 문구의 바탕)
1. 문항 순서와 분기 조건: 직전 문항(적용되는 바로 앞 문항)을 정하는 데 쓴다.
2. 문항별 **참조 문항** 목록(11장 표): Q5→Q4, Q5_1→Q4_1, Q6→Q5, Q7_2→Q7_1, Q9_1→Q8_1, Q9_2→Q8_2, Q10→Q9_1
3. 문항별 칸 목록과 순서, 칸 종류(boolean, 정수/소수, 선택지 코드)
4. 술 문항은 술 종류 목록(soju, beer, makgeolli, wine, spirits)
5. 문항별 질문 문구 하나: `next.text`에 쓴다.

**13.2 문구 표**
1. `topic[문항]`: 31개(2장 표)
2. `item_label[문항]`: 31개(2장 hold 열). hold와 known의 문항 전환 접두에 함께 쓴다.
3. `hold_override[(문항, 칸 묶음)]`: (Q4_1, {status}) → "일반담배 중 지금 피우는지", (Q5_1, {status}) → "가열담배 중 지금 쓰는지"
4. `known` 렌더링:
   - boolean 칸의 참/거짓 구절(3.2 표, 칸 종류 6개 × 2)
   - 선택지 코드 구절: Q3 3개, Q6_1 4개, Q4_1·Q5_1 status 2개씩
   - 숫자 칸 템플릿(`{n}` 자리 하나): total_years, daily_count, years_since_quit, days(Q8_1·Q9_1 / Q10), duration
   - 특수 숫자 구절: years_since_quit 0.5 → "반년"
   - Q7 기간 단위 구절: week·month·year 각각 "{기간}에" 꼴과 "{기간} 기준" 꼴
   - 빈 짝 구절: "(기준 기간은 아직 모름)", "(단위는 아직 모름)", "(양은 아직 모름)" 템플릿
   - 술 이름 5개, 술 단위 4개(glass 잔, bottle 병, can 캔, cc cc)
   - 근사 접미사 "쯤"과 그것을 붙이는 칸 종류(숫자만)
   - 구분자 `", "`, 문항 접두 `"{label}: "`
5. `ask` 표:
   - 칸별 기본 문구(4.1, MISSING·UNCLEAR_TARGET 공용, REDIRECT 이어 받기에도 사용)
   - (reason, 칸 묶음)별 문구(4.2)
   - CONFIRM reason별 고정 문구 2개
   - 술 이름별 목적격 조사(을/를) 표
6. CONFIRM 문구: MAX_BELOW_USUAL의 접두 "평소 "와 비교 대상 칸 대응(Q7_2[술].* → Q7_1[술].*)
7. LIMIT_REACHED를 쓰는 B 입력 모양: action SKIP, reason "LIMIT_REACHED", known ""

**13.3 표 조회만으로 안 되는 로직**(프레임워크 코드, 문진표에 묶이지 않는 일반 규칙)
1. **topic 문항 선택:** targets[0] → values[0] → question_id의 문항
2. **저장 값 거르기:** known에는 save=true만 쓴다. CONFIRM과 LIMIT_REACHED는 `""`로 고정한다.
3. **칸 짝 합치기(paired-field merge):** amount+unit, frequency+unit을 한 구절로 쓴다. 짝이 없으면 "아직 모름" 꼴로 쓴다.
4. **state 값으로 보충(state fallback):** Q7.frequency만 있을 때 기준 기간을 state의 Q7.unit에서 가져온다. CONFIRM의 previous는 state 저장 값으로 렌더링한다.
5. **숫자 꼴(number formatting):** x.5가 아니면 정수로 쓴다. 0.5년은 "반년"이다.
6. **분→시간 변환(duration formatting):** "{h}시간 {m}분"
7. **근사 접미사(precision suffix):** approximate인 숫자 구절에만 "쯤"을 붙인다. 술은 단위 뒤에 붙인다.
8. **문항 전환 접두(item-switch prefix):** values에 문항이 섞이면 문항이 바뀌는 첫 구절에만 라벨을 붙인다.
9. **ask에 값 끼워 넣기(value interpolation):** 같은 A 출력의 저장된 짝 칸 값을 넣는다. 횟수 {n}, 술 이름, 단위, 양이 그것이다.
10. **숫자 소리에 따른 조사(number-dependent particle):** "{n}이/가". 끝자리 0·1·3·6·7·8이면 "이", 나머지와 x.5면 "가"다.
11. **술 이름에 따른 조사(beverage-dependent particle):** 을/를. 표로 두면 조회로 바뀐다.
12. **칸 묶음별 문구 잇기(compose by field set):** 칸별 ask 문구를 칸 순서대로 `", "`로 잇는다.
13. **hold 라벨 선택:** override가 있으면 그것, 없으면 문항 라벨. LIMIT은 언제나 문항 라벨이다.
14. **next 모양:** 행동에서 type을 정한다. END는 `{"type": "END"}`만 쓴다.
15. **되묻는 중 상태 이어 받기(pending re-ask carry-over):** REASK·CONFIRM이 보낸 ask·previous·current를 세션에 둔다. 같은 문항의 REDIRECT에 다시 넣는다. CONFIRM의 current는 A 입력으로 다시 만들 수 없으므로 반드시 남긴다.
16. **A state 만들기:** 직전 문항(분기 반영), 참조 문항, 지금 문항의 저장 값은 ANSWERED로 넣는다. 지금 문항의 되묻는 중인 칸은 A가 준 status와 null로 넣는다.
17. **직렬화:** `sort_keys=True, ensure_ascii=False`, 기본 구분자

**13.4 남는 위험**
- 학습되지 않은 모양:
  - x.5가 아닌 소수
  - 0.5가 아닌 소수 연수(예: 1.5년. 반년 규칙을 어떻게 넓힐지 모른다)
  - 8·9로 끝나는 단위 묻기 숫자
  - unit의 approximate
  - REASK 뒤 REDIRECT가 ASK_MEANING이 아닌 경우
  - 4장 끝에 적은 (reason, 칸 묶음)
- 이런 경우 문구는 규칙으로 만들 수 있다. 그래도 모델이 학습한 모양이 아니다. 문구 표에 없는 (reason, 칸 묶음)은 요구사항 Q64에 따라 오류로 기록한다.
