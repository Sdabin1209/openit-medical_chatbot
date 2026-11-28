# LangGraph 기능 검증 노트 (openit 2단계용)

- 조사일: 2026-11-28
- 환경: Python 3.12.3, `/tmp/lg-probe/venv`(저장소 밖), `uv pip install langgraph pydantic`, 실행은 `venv/bin/python -I`. 스크립트는 `/tmp/lg-probe/p1.py`~`p4.py`.
- 표기: **(실행)** 은 위 스크립트를 직접 돌려 얻은 결과, **(소스)** 는 설치된 langgraph 소스를 읽은 것, **(문서)** 는 공식 문서 페이지를 가져와 확인한 것이다. **(미검증)** 은 실행하지 못한 항목이다.
- 출처
  - 문서: https://docs.langchain.com/oss/python/langgraph/graph-api , https://docs.langchain.com/oss/python/langgraph/streaming
  - 소스: https://github.com/langchain-ai/langgraph/tree/main/libs/langgraph/langgraph 의 `graph/state.py`, `runtime.py`, `config.py`, `_internal/_config.py`, `warnings.py` (아래에서는 설치본 기준 경로로 표기)
- 문서 확인 한계: 문서 페이지는 요약 도구로 읽었다. 문서 문구를 그대로 인용한 곳은 없고, 동작 주장은 모두 실행 결과가 근거다.

## 1. 버전과 Python 요구사항 (실행)

```
langgraph 1.2.24            Requires-Python >=3.10
langgraph-checkpoint 4.3.2  Requires-Python >=3.10
langgraph-prebuilt 1.1.3
langgraph-sdk 0.4.14
langchain-core 1.8.5
pydantic 2.14.4
```

- 별도의 `langgraph-core` 배포판은 없다. 의존성은 `langchain-core, langgraph-checkpoint, langgraph-prebuilt, langgraph-sdk, pydantic>=2.7.4, xxhash` (`importlib.metadata.requires`).
- 체크포인터를 쓰지 않아도 `langgraph-checkpoint`는 필수 의존성으로 설치된다.
- `get_stream_writer()`는 async에서 Python 3.11 이상이어야 한다 (문서 + `config.py` docstring). 우리는 3.12이므로 문제없다.

## 2. 노드별 입력 스키마 (실행: p1.py)

`StateGraph.__init__(state_schema, context_schema=None, *, input_schema=None, output_schema=None)`,
`add_node(node, action=None, *, defer, metadata, input_schema, retry_policy, cache_policy, error_handler, destinations, timeout, trace_policy)` (소스 `graph/state.py`).

| 항목 | 결과 |
|---|---|
| `add_node(name, fn, input_schema=X)` | 존재한다. 노드는 `X` 인스턴스(TypedDict면 dict, Pydantic이면 모델)를 받는다. |
| 옛 `input=` | 아직 동작하지만 `LangGraphDeprecatedSinceV05` 경고가 난다. "Deprecated in LangGraph V0.5 to be removed in V2.0." |
| 함수 타입 어노테이션에서 추론 | 된다. `def n1(s: InA)`는 `input_schema` 없이도 `{'a': 1}`만 받았다(전체 상태에는 a,b,c,d가 있었음). |
| TypedDict 노드 입력 | 해당 키만 담긴 dict를 받는다. **값을 검증하지 않고, 키가 있는지도 보장하지 않는다.**. |
| Pydantic 노드 입력 | 노드 직전에 모델로 만들어 **검증·강제변환** 한다. 상태에 `'7'`이 있고 입력이 `a: int`면 노드는 `int 7`을 받는다. `'zz'`나 `None`이면 `ValidationError`. |
| 상태 채널 값 | 강제변환되지 않는다. `invoke({"a": "5"})` 결과 상태는 `'5'`로 남고(노드는 5를 봄), 노드가 반환한 값만 갱신된다. |
| 상태가 Pydantic일 때 | 노드가 `PIn`만 받고(`p1_type: PIn`, 필드 `a`만) `POut(b="hi")`를 반환해도 된다. 입력의 알 수 없는 키(`zzz`)는 조용히 무시된다. |
| 부분 dict 반환 | 된다. 반환한 키만 갱신, 나머지는 유지(`d: 'keep'` 유지됨). |
| 출력 전용 Pydantic 모델 반환 | 된다. TypedDict 상태에서 `NO(b="m")`를 반환해 `{'a':1,'b':'m'}`가 됐다. 기본값 필드는 덮어쓰지 않았다: 모델 `NO(b="new")`(a 기본 None) 반환 후 `a`는 `'keep'` 그대로 (p2.py). 명시적으로 설정한 필드만 쓰는 것으로 보인다(**소스 미확인**). |
| 상태에 없는 키 반환 | **오류 없이 버려진다.** `{"nope": 1}`을 반환해도 결과는 `{'a': 1}`. (p2.py에서도 `out`이 상태에 없어 사라졌다.) 오타를 못 잡으므로 테스트에서 반환 키를 검사해야 한다. |

경고 출력(전체): `input=` 사용 시에만 나왔다. 아래 권장 API만 쓴 p2~p4에서는 `warnings.simplefilter("always")` 상태에서 경고가 없었다.

## 3. 그래프 입력/출력 스키마 (실행: p2.py, p4.py)

`StateGraph(State, input_schema=GIn, output_schema=GOut)`:

- TypedDict, Pydantic 모두 `ainvoke`는 **항상 plain dict**를 반환한다. Pydantic 출력 스키마여도 모델이 아니라 `{'ans': 'HI'}` (실행).
- 출력은 `output_schema`의 필드만 담는다: `{'ans': 'HI'}` (내부 `secret`, `q` 제외).
- 입력 스키마에 없는 키(`secret`)를 넘겨도 오류 없이 무시된다. Pydantic 인스턴스(`PIn(q="hi")`)를 입력으로 넘기는 것도 된다.
- **주의:** `astream(stream_mode="values")` 는 출력 스키마로 거르지 않고 전체 상태를 낸다. 마지막 이벤트가 `{'x': 1, 'y': 5}`였고 같은 그래프의 `ainvoke`는 `{'y': 5}`였다 (p4.py). 마지막 `values`를 최종 결과로 쓰려면 직접 출력 필드만 고르자.
- `ainvoke(..., stream_mode=["custom","values"])`는 이벤트 **리스트**를 반환하고, 마지막 `('values', {...})`는 거른 최종 출력이었다 (p3.py D). 스트리밍 경로와 값이 다르다.

## 4. 포트 주입: context vs configurable (실행: p2.py)

- 현재 권장은 **`context_schema` + `Runtime[Ctx]`** 이다. 문서 `graph-api` "Runtime context" 절이 이 방식을 설명하고, 소스에서 `config_schema`는 `LangGraphDeprecatedSinceV10`("Please use `context_schema` instead")로 표시돼 있다. `Runtime`은 v0.6.0에 추가됐다(소스 docstring).
- 동작: `StateGraph(S, context_schema=Ports)`, 노드 `async def node(s, runtime: Runtime[Ports])`, 호출 `ainvoke(state, context=Ports(llm=llm))`. `runtime.context.llm`이 같은 인스턴스(`calls 1`)였다.
- 임의의 파이썬 객체(Protocol 구현체, 비동기 클라이언트)를 담을 수 있다. 직렬화가 필요 없다(체크포인터를 안 쓰므로 무관). 우리는 `@dataclass(frozen=True) class Ports` 로 확인했다.
- 파라미터 이름은 **반드시 `runtime`** 이어야 한다. `rt: Runtime[Ports]`로 쓰면 `TypeError: node2() missing 1 required positional argument: 'rt'`.
- `Runtime`과 좁은 노드 입력은 함께 쓸 수 있다 (`def node3(s: GIn, runtime: Runtime[Ports])`).
- 함정:
  - `context=`를 안 넘기면 `runtime.context`가 `None`이라 `AttributeError: 'NoneType' ... 'llm'`.
  - dict를 넘겨도(`context={"llm": llm}`) 노드에서 `runtime.context.llm`이 동작했다. 즉 dict가 `Ports` 인스턴스로 변환된 것으로 보인다(변환 규칙은 **소스 미확인**). 잘못된 필드를 넘겼을 때의 동작은 **미검증**이므로, 항상 `Ports(...)` 인스턴스를 넘긴다.
- 대안 `config["configurable"]["llm"]`도 동작했다 (`config` 파라미터 주입). 그러나 타입이 없는 dict이고 문서의 권장 경로가 아니다. `recursion_limit` 같은 실행 설정은 `configurable`이 아닌 최상위 config 키다 (문서).
- `ainvoke` 시그니처: `context: ContextT | None` 키워드 인자 (소스 `Pregel.astream`).

## 5. 노드 안에서 토큰 스트리밍 (실행: p3.py)

가짜 async LLM 포트가 토큰 5개를 200ms 간격으로 낸다. 노드는 `get_stream_writer()` 로 `{"type":"token","text":...}`를 쓴다.

```
== A: stream_mode=['custom','values']
[      3ms] caller got values: {'prompt': 'hi'}
[      3ms] caller got values: {'prompt': 'hi', 'n': 1}
   [    203ms] port yields '안녕'
[    203ms] caller got custom: {'type': 'token', 'text': '안녕'}
   [    404ms] port yields '하세요'
[    404ms] caller got custom: {'type': 'token', 'text': '하세요'}
   ... (604, 805ms 동일)
   [   1005ms] port yields '습니다'
   [   1005ms] node returning
[   1005ms] caller got custom: {'type': 'token', 'text': '습니다'}
[   1006ms] caller got values: {'prompt': 'hi', 'reply': '안녕하세요, 반갑습니다', 'n': 1}
```

- **진짜 점진적이다.** 각 토큰이 포트가 낸 시각과 같은 ms(오차 1ms)에 호출자에 도착했고, 노드는 아직 실행 중이었다.
- 멀티 모드는 `(mode, data)` 튜플로 온다. 최종 상태는 마지막 `values` 이벤트에서 얻는다 (위 3절 주의: 출력 스키마로 안 걸러짐). `["custom","updates"]`도 되며 `updates`는 노드가 끝난 시점에 온다(`{'talk': {'reply': ...}}`).
- `stream_mode="custom"` 단독이면 이벤트가 데이터 그대로(`{'type':'token',...}`) 온다. 최종 상태는 못 얻는다.
- `ainvoke(..., stream_mode=[...])` 는 스트리밍하지 않고 끝난 뒤 이벤트 리스트를 한꺼번에 반환한다(출력 순서상 포트 로그가 먼저 찍힘).
- `runtime.stream_writer` 도 있다 (`Runtime` docstring: context, store, stream_writer, previous, execution_info). 이 경로는 **(미검증)**; 실행한 것은 `get_stream_writer()`뿐이다.
- `astream(..., version="v2")` 는 이벤트를 `{'type':'values'|'updates','ns':(),'data':...}` dict로 준다 (실행). 기본은 `'v1'`. v2의 안정성·문서 지위는 **(미검증)**.
- 문서 `streaming` "Custom data": `get_stream_writer`, `stream_mode="custom"`, 다중 모드 목록 지원, Python<3.11 async 제약.

## 6. 오류 (실행: p4.py)

- 노드가 던진 예외는 **원래 타입 그대로** 전파된다 (`ainvoke`, `astream` 모두). 커스텀 `DomainError`의 속성(`code=42`)도 보존된다. `__cause__`는 `None`, 대신 `__notes__`에 `"During task with name 'boom' and id '...'"` 가 붙는다.
- 앞 노드의 부분 결과: `ainvoke`는 예외만 던지고 상태를 주지 않는다. `astream`으로 보면 예외 전에 `('values', {'x': 0})`, `('updates', {'a': {'x': 1}})`, `('values', {'x': 1})` 를 받는다. 즉 부분 상태를 보려면 스트리밍으로 소비하며 직접 모아야 한다.
- 실패 노드가 이미 쓴 custom 이벤트도 예외 전에 전달된다 (`[{'t': 'partial'}]`).
- 체크포인터가 없어 예외 후 상태를 나중에 조회할 방법이 없다.
- 노드의 `error_handler=` 파라미터가 `add_node` 시그니처에 있으나 사용은 **(미검증)**.

## 7. 조건부 엣지와 END (실행: p4.py)

- `add_conditional_edges(START, router)` 에서 `router(state)`는 상태 필드를 읽는다. 반환 타입을 `Literal["hi","lo","__end__"]` 로 주면 경로 맵이 추론된다: x=50 → `route: hi`, x=3 → `lo`, x=-1 → END로 `{'x': -1}`.
- 명시 맵: `add_conditional_edges(START, r2, {"stop": END, "go": "hi"})` 동작.
- `END`를 직접 반환하는 라우터와 `["hi", END]` 목록 지정 동작. 라우터 인자에 좁은 TypedDict(`R`)를 어노테이션해도 문제없었다.
- **함정:** 라우터가 등록되지 않은 이름(`"nope"`)을 반환하면 예외 없이 **그래프가 그냥 끝난다**. 로깅만 한다: `wrote to unknown channel branch:to:nope, ignoring it.` 결과 `{'x': 1}`. 경로 맵/Literal을 명시하고 라우터 단위 테스트를 둔다.

## 8. 재귀 한도와 오버헤드 (실행: p4.py)

- 기본 `recursion_limit` = 10007 (`_internal/_config.py`, 환경변수 `LANGGRAPH_DEFAULT_RECURSION_LIMIT`). 설정은 `config={"recursion_limit": N}` (최상위 키).
- 초과 시 `GraphRecursionError`: "Recursion limit of 10 reached without hitting a stop condition."
- 직선 10노드 체인은 `recursion_limit=10`에서도 실패, **11부터 성공** (한도 ≥ 노드 수+1).
- 시간 (이 WSL2 머신, 빈 노드, 체크포인터 없음):

| 측정 | 결과 |
|---|---|
| `ainvoke` 10노드 200회 | 중앙값 1.24ms, p95 2.00ms, 최소 0.99ms |
| 그래프 구성+`compile()` 10노드 50회 | 중앙값 0.46ms |
| 50개 동시 `ainvoke` | 합계 60.3ms |

- 턴마다 그래프를 새로 만들어도 비용은 ~0.5ms로 무시할 만하다. 컴파일된 그래프를 재사용해도 `context=`가 호출마다 따로라서 안전하다 (요청 간 상태 공유 없음은 위 동시 실행에서 결과 오류 없이 확인, 값 격리 자체의 검증은 **미검증**).
- 실제 LLM, 네트워크, 큰 상태에서의 오버헤드는 **미검증**.

## 9. 경고와 deprecation 요약

| API | 상태 |
|---|---|
| `StateGraph(..., input=)`, `output=` | deprecated(V0.5), 경고 `LangGraphDeprecatedSinceV05` (실행) |
| `add_node(..., input=)`, `retry=` | deprecated(V0.5) (소스) |
| `config_schema=` | deprecated(V10), `context_schema`로 대체 (소스) |
| `input_schema`, `output_schema`, `context_schema`, `Runtime`, `get_stream_writer`, `add_conditional_edges` | 경고 없음 (실행, `simplefilter("always")`) |

경고 stacklevel이 langgraph 내부(`state.py:770`)를 가리키는 경우가 있어, 테스트에서는 `-W error::DeprecationWarning`로 잡는 편이 낫다.

## openit 2단계에 대한 권장 사용법

1. 버전: `langgraph>=1.2,<2` 로 고정(조사 기준 1.2.24). 소스에서 deprecated 항목이 "V2.0에서 제거"로 표기되어 있다.
2. 그래프 상태: 내부 상태는 TypedDict(`total=False`) 하나. 노드 입력 검증이 필요한 경우만 노드 입력을 Pydantic으로 둔다. 상태 채널 자체는 검증되지 않는다는 점을 전제로 한다.
3. 노드 입력/출력: 도메인 모듈 함수의 파라미터 어노테이션(좁은 TypedDict/Pydantic)에 맡겨 추론시키되, 래퍼에서 `add_node(name, fn, input_schema=X)` 를 명시한다(추론이 조용히 바뀌는 것 방지). Pydantic 입력은 자동 검증·강제변환되는 이점이 있다. 출력은 부분 dict 또는 출력 필드만 가진 모델로 반환한다.
4. 상태에 없는 키는 조용히 버려지므로, 노드 단위 테스트에서 반환 키 ⊆ 상태 키를 검사한다.
5. 그래프 경계: `StateGraph(State, context_schema=Ports, input_schema=GIn, output_schema=GOut)`. `ainvoke`는 항상 plain dict이므로 호출 측에서 결과 모델로 다시 감싼다. 옛 `input=`/`output=`/`config_schema=` 는 쓰지 않는다.
6. 포트 주입: `@dataclass(frozen=True) class Ports` 에 Protocol 타입 필드를 두고 `context=Ports(...)` 로 넘긴다. 노드는 `runtime: Runtime[Ports]` (이름 고정). `configurable`은 쓰지 않는다. 컨텍스트 검증 동작은 미검증이므로 mypy(strict)로 타입을 보장한다. 도메인 순수 함수는 `Runtime`을 직접 받지 않고, 그래프 조립부의 얇은 어댑터가 `runtime.context.llm`을 꺼내 전달하는 구조도 가능하다(구조 선택은 **미검증** 설계안).
7. 토큰 스트리밍: 스트리밍 노드에서 `get_stream_writer()` 로 `{"type":"token","text":...}` 를 쓰고(Python 3.12라 OK), 호출자는 `astream(..., context=ports, stream_mode=["custom","values"])` 로 소비한다. 최종 결과는 마지막 `values`에서 출력 필드만 골라 쓴다(출력 스키마로 안 걸러진다). 토큰 이벤트는 `type` 키로 구분해 두자.
8. 오류: 도메인 예외는 원형 그대로 올라오므로 `except PhraseRenderError` 처럼 호출자가 직접 잡으면 된다. 부분 결과가 필요하면 `astream`의 `updates`를 호출자가 수집한다.
9. 라우팅: `add_conditional_edges(src, router)` 의 라우터 반환형을 `Literal[...]` 로 쓰고 `END`를 명시한다. 오타는 예외가 아니라 조용한 종료이므로 라우터를 단위 테스트한다.
10. 한도와 성능: 직선 N노드는 `recursion_limit >= N+1`. 기본 10007이므로 루프가 없다면 기본값을 두되 루프가 있는 경우만 명시한다. 10노드 `ainvoke` ~1.2ms라 턴마다 그래프를 컴파일해도 문제없다.
