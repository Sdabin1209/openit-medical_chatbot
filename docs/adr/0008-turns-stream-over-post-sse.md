# 턴의 상담원 말은 턴을 보내는 POST의 응답에 SSE로 흘려보낸다

`POST /api/v1/sessions/{id}/turns`가 `text/event-stream`으로 답한다. 이벤트는 `waiting`, `token`, `done`, `error`이고 다시 연결(`Last-Event-ID`)은 없다. LLM 채팅 API의 업계 표준 꼴이다(OpenAI, Anthropic의 `stream`). 턴 하나가 연결 하나라서, 연결이 끊기면 그 턴을 취소해 버린다. 그래서 "환자 쪽 연결 끊김"(세지 않음, 턴을 통째로 버림, 요구사항 Q20·Q72)의 뜻이 분명하다. 잠금 실패(409)와 입력 오류(422)는 스트림이 시작되기 전에 HTTP 상태로 답한다. 대가는 브라우저 `EventSource`(GET만 됨)를 쓸 수 없다는 것이다. 웹 화면이 이 응답을 어떻게 받을지는 6단계가 정한다. `fetch` 스트림으로 받으면 되고, htmx SSE 확장을 꼭 써야 하면 6단계가 웹 전용 경로를 더한다. 같은 application 유스케이스를 부르므로 규칙은 바뀌지 않는다. ADR 0002의 "htmx(SSE 확장)"는 이 결정에 따라 6단계에서 다시 본다. 근거: 4단계 설계 §3.2, §15.1. 6단계에서 정했다: 웹 화면은 React이고 이 응답을 `fetch`로 읽는다. htmx와 웹 전용 스트림 형식은 없다([ADR 0013](0013-react-spa.md)).

## Considered Options

- 접수와 수신을 나눔(POST로 접수, GET으로 이벤트 수신): 턴이 연결과 떨어져 돌아 끊김의 뜻이 흐려지고, 받기 전 이벤트를 쌓아 두고 다시 보내는 상태가 더 생겨서 버렸다. 장점은 `EventSource`를 쓸 수 있다는 것뿐이었다.
