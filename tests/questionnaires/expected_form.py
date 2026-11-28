"""Item numbers and sentences of the 2026 national health screening form.

Copied from docs/research/national-screening-form-2026.md ([별지 제1호 서식]).
Q1 and Q2 are one numbered table each on the form; every disease row is its own
item here, numbered with the table's number and named by the disease (design §6).
The known differences from the form are in storage, branching and four added
fields (amount and unit for Q7_1 and Q7_2), not in item numbers, sentences or
choices (Q81). EXPECTED_ITEMS matches
the form exactly; EXPECTED_CHOICES does too, except for the two
beverage-unspecified unit fields noted there.
"""

# The sentence above each of the two disease tables.
Q1_SENTENCE = "다음과 같은 질병으로 진단을 받았거나, 현재 약물 치료 중이십니까?"
Q2_SENTENCE = "부모, 형제, 자매 중에 다음 질환을 앓았거나 해당 질환으로 사망한 경우가 있으십니까?"

Q1_DISEASES = (
    "뇌졸중(중풍)",
    "심근경색/협심증",
    "고혈압",
    "당뇨병",
    "이상지질혈증",
    "폐결핵",
    "우울증",
    "조기정신증",
    "C형간염",
    "만성폐쇄성폐질환",
    "기타(암포함)",
)

Q2_DISEASES = (
    "뇌졸중(중풍)",
    "심근경색/협심증",
    "고혈압",
    "당뇨병",
    "기타(암포함)",
)

# (item id, prefix, text) in questionnaire order.
EXPECTED_ITEMS: tuple[tuple[str, str, str], ...] = (
    *((f"Q1.D{n:02d}", "1", name) for n, name in enumerate(Q1_DISEASES, start=1)),
    *((f"Q2.D{n:02d}", "2", name) for n, name in enumerate(Q2_DISEASES, start=1)),
    ("Q3", "3", "B형간염 바이러스 보유자입니까?"),
    ("Q4", "4", "지금까지 평생 총 5갑(100개비) 이상의 일반담배(궐련)를 피운 적이 있습니까?"),
    ("Q4_1", "4-1", "현재 일반담배(궐련)을 피우십니까?"),
    (
        "Q5",
        "5",
        "지금까지 궐련형 전자담배(가열담배, 예) 아이코스, 글로, 릴 등)을 사용한 적 있습니까?",
    ),
    ("Q5_1", "5-1", "현재 궐련형 전자담배(가열담배) 사용하십니까?"),
    ("Q6", "6", "액상형 전자담배를 사용한 경험이 있습니까?"),
    ("Q6_1", "6-1", "최근 한 달 동안 액상형 전자담배를 사용한 경험이 있습니까?"),
    ("Q7", "7", "술을 마시는 횟수는 어느 정도입니까? (1개만 응답)"),
    ("Q7_1", "7-1", "술을 마시는 날은 보통 어느 정도 마십니까?"),
    ("Q7_2", "7-2", "하루 동안 가장 많이 마셨던 음주량은 어느 정도입니까?"),
    (
        "Q8_1",
        "8-1",
        "평소 1주일간, 숨이 많이 차게 만드는 고강도 신체활동을 며칠 하십니까?",
    ),
    (
        "Q8_2",
        "8-2",
        "평소 하루에 숨이 많이 차게 만드는 고강도 신체활동을 몇 시간 하십니까?",
    ),
    (
        "Q9_1",
        "9-1",
        "평소 1주일간, 숨이 약간 차게 만드는 중강도 신체활동을 며칠 하십니까?",
    ),
    (
        "Q9_2",
        "9-2",
        "평소 하루에 숨이 약간 차게 만드는 중강도 신체활동을 몇 시간 하십니까?",
    ),
    (
        "Q10",
        "10",
        "최근 1주일 동안 팔굽혀펴기, 윗몸일으키기, 아령, 역기, 철봉 등 근력 운동을 한 날은 "
        "며칠입니까?",
    ),
)

# Choice displays of every choice field, in the form's order. The form lists the
# beverage units as a table, so every beverage offers all four (Q81; correction
# design §9.2). Q7_1.unit and Q7_2.unit are not on the form: they are the
# beverage-unspecified fields the model names when it asks which drink, and they
# take the form's four units.
BEVERAGES = ("soju", "beer", "spirits", "makgeolli", "wine")
BEVERAGE_UNITS = ("잔", "병", "캔", "cc")
_SMOKING_STATUS = ("현재 피움", "과거에는 피웠으나 현재 피우지 않음")

EXPECTED_CHOICES: dict[str, tuple[str, ...]] = {
    "Q3.answer": ("예", "아니요", "모름"),
    "Q4_1.status": _SMOKING_STATUS,
    "Q5_1.status": _SMOKING_STATUS,
    "Q6_1.use_pattern": ("아니요", "월 1-2일", "월 3-9일", "월 10-29일", "매일"),
    "Q7.unit": ("일주일에", "한 달에", "1년에"),
    **{
        key: BEVERAGE_UNITS
        for item_id in ("Q7_1", "Q7_2")
        for key in (*(f"{item_id}[{b}].unit" for b in BEVERAGES), f"{item_id}.unit")
    },
}
