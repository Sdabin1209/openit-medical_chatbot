# vLLM 서빙과 토큰 예산 검증 노트 (openit 3단계용)

> **채택 값은 3단계 설계 §11을 따른다.** 아래 권장 중 몇은 설계 검토에서 바뀌었다. 채택 값은 SDK 시간 초과 읽기 60초·연결 5초(Task 5 판정), `--max-model-len` A 5120·B 4096(§11.1), B `max_tokens` 152(§11.8), `prompt_tokens` 경고 기준 4,320·3,944(§11.1), 형식 위반은 읽기 실패만(§11.8)이다. 정본은 `docs/superpowers/specs/2026-11-29-phase3-model-adapters-design.md` §11이다. 아래 조사 내용과 실측은 그대로 두었다.

- 조사일: 2026-11-29. 대상 버전은 **vLLM 0.34.0**(PyPI 최신, GitHub 릴리스 `v0.34.0` 2026-11-16 공개, prerelease 아님)과 **openai 3.60.0**(PyPI 최신)이다.
- 환경: 저장소 밖 `/tmp/vllm-probe/`. `.venv`에는 tokenizers 0.23.3, jinja2 3.1.6, openai 3.60.0, respx 0.23.1, starlette, uvicorn을, `vllm-venv`에는 `vllm==0.34.0`(torch 2.14.0+cu130, xgrammar 0.2.8, huggingface_hub 2.5.0, transformers 5.22.2)을 깔았다. Python은 모두 `-I`로 돌렸다. 스크립트는 `/tmp/vllm-probe/scripts/{measure,probe,think,order,fake}.py`에 있다.
- 실행 GPU는 이 PC의 **RTX 4070 SUPER(12 GB)**다. 24 GB GPU는 없어서, 두 서버를 한 GPU에 함께 띄우는 것은 실측하지 못했다(아래 4절은 산술값이다).
- 표기:
  - **(실행)** 위 스크립트나 실제 `vllm serve`로 확인했다.
  - **(소스)** 태그 `v0.34.0` 소스나 설치된 패키지 소스를 읽었다.
  - **(문서)** 공식 문서를 읽었다. vLLM 문서는 `v0.34.0` 태그의 `docs/`를 읽었고, docs.vllm.ai의 해당 페이지가 200으로 열리는 것도 확인했다.
  - **(미검증)** 확인하지 못했다.
- 출처 약칭:
  - `[vS:경로]` = https://github.com/vllm-project/vllm/blob/v0.34.0/경로
  - `[vD:경로]` = https://docs.vllm.ai/en/v0.34.0/경로
  - `[oS:경로]` = https://github.com/openai/openai-python/blob/v3.60.0/경로
  - `[HF-env]` = https://huggingface.co/docs/huggingface_hub/package_reference/environment_variables
  - `[tok]` = https://huggingface.co/docs/tokenizers/index

## 0. 모델 폴더에서 읽은 사실 (실행)

- A·B는 `chat_template.jinja`, `tokenizer.json`, `generation_config.json`이 바이트 단위로 같다(`cmp`). config.json도 같은 구조다. `Qwen3ForCausalLM`, 36층, KV 헤드 8, head_dim 128, `max_position_embeddings` 40960, `torch_dtype` bfloat16이다. `quantization_config.quant_method`는 `compressed-tensors`(W4A16, group 128, `lm_head` 제외)다.
- `generation_config.json`: `temperature 0.6, top_k 20, top_p 0.95, do_sample true, eos_token_id [151645, 151643]`.
- `model.safetensors`는 6,071,454,160 B다. vLLM 로그에는 "Checkpoint size: 5.65 GiB"로 나온다.
- 템플릿은 `add_generation_prompt`이고 `enable_thinking is false`일 때만 `<|im_start|>assistant\n<think>\n\n</think>\n\n`을 붙인다. 값을 넘기지 않으면 빈 think 블록이 없다. 이 템플릿은 생각 모드가 기본값이다.

## 1. 구조화 출력 (질문 1)

**전달 형식**
- 현재 형식은 두 가지다.
  - OpenAI 표준 `response_format={"type":"json_schema","json_schema":{"name":..,"schema":..}}`
  - vLLM 고유 `extra_body={"structured_outputs":{"json": schema}}`
  - 요청 모델은 둘을 모두 받는다. `ChatCompletionRequest.response_format`, `structured_outputs` 필드와 `structured_outputs_from_response_format()`가 둘을 합친다 [vS:vllm/entrypoints/openai/chat_completion/protocol.py] (소스).
- `guided_json`, `guided_regex`, `guided_choice`, `guided_grammar`, `guided_decoding_backend`, `guided_whitespace_pattern`은 **v0.12.0에서 제거되었다** [vD:features/structured_outputs/] (문서).
  - GitHub API로 확인했다. `v0.11.2`의 `vllm/entrypoints/openai/protocol.py`에는 `guided_json`이 10번 나오고, `v0.12.0`에는 한 번도 없다 (실행).
- **함정:** 0.34.0은 `guided_json`을 오류로 거절하지 않는다. 경고 로그만 남기고 **제약 없이 생성한다**(HTTP 200) [vS:vllm/entrypoints/serve/engine/protocol.py `_REMOVED_GUIDED_FIELDS`] (소스).
  - 실험으로 확인했다. `{"zzz":"qqq"}`만 허용하는 스키마를 `guided_json`으로 보내면 모델이 평소 A 출력을 낸다. 같은 스키마를 `structured_outputs`로 보내면 `{"zzz": "qqq"}`가 나온다. 서버 로그에는 "removed guided-decoding field(s) ['guided_json'], which are ignored; output will NOT be constrained"가 찍힌다 (실행).

**백엔드** [vS:vllm/config/structured_outputs.py], [vS:vllm/sampling_params.py] (소스)
- 선택지는 `auto`(기본), `xgrammar`, `guidance`, `outlines`, `lm-format-enforcer`다. `lm-format-enforcer`는 0.33.0부터 폐기 예정이고 0.35.0에서 제거된다.
- `auto`는 xgrammar로 먼저 검증한다. 거절되면 guidance로 넘어가고, guidance가 못 다루는 스키마(`patternProperties`)는 outlines로 넘어간다.
- 서버 플래그는 `--structured-outputs-config.backend <이름>`이다 [vD:features/structured_outputs/] (문서). 기동 로그에서 `StructuredOutputsConfig(backend='auto', ...)`를 확인했다 (실행).

**지원하지 않는 JSON Schema 기능**
- vLLM은 아래 기능이 있으면 xgrammar를 쓰지 않는다 [vS:vllm/v1/structured_output/backend_xgrammar.py `has_xgrammar_unsupported_json_features`] (소스).
  - 숫자의 `multipleOf`
  - 배열의 `uniqueItems`, `contains`, `minContains`, `maxContains`
  - 지원 목록 밖의 문자열 `format`
  - 문자열에서 `pattern`/`format`과 길이 제한을 함께 쓰는 경우
  - `propertyNames`나 `patternProperties`를 다른 키와 함께 쓰는 일부 조합
  - 두 갈래 이상인 `allOf`
- 질문에 나온 **enum, anyOf, 중첩 배열, additionalProperties는 이 목록에 없다**. 실제로 `enum` 행동, `value: anyOf[bool, number, string, null, array<array<int>>]`, `additionalProperties:false`를 넣은 A 스키마로 non-stream과 stream 모두 유효한 JSON을 받았다 (실행).
- **순서:** 출력 키는 스키마 `properties`에 적은 순서를 따른다. 따라서 스키마에는 키를 학습 데이터 순서대로 적어야 한다.
  - A train의 assistant JSON 55,735건은 모든 단계에서 키가 알파벳 순서다. 최상위 키는 `action, next_item, note, reason, targets, values`, values 항목의 키는 `key, precision, save, status, value`다.
  - 스키마를 `key, value, precision, ...` 순으로 쓰면 모델이 그 순서로 냈다. 알파벳 순으로 쓰면 학습과 같은 순서로 냈다 (실행).
- **공백:** 학습 출력은 `", "`와 `": "` 구분자를 쓴다. 기본 설정(`disable_any_whitespace=False`)으로 같은 모양이 나왔다 (실행). `disable_any_whitespace=True`는 구분자를 `(",", ":")`로 강제하므로 쓰지 않는다 [vS:vllm/v1/structured_output/backend_xgrammar.py] (소스).

**스트리밍·max_tokens와 함께 쓰기** (실행)
- 스트리밍과 함께 쓸 수 있다. `stream=True`와 `response_format`을 함께 보내 95개 조각을 받았고, 이어 붙인 결과가 유효한 JSON이었다. 마지막 조각의 `finish_reason`은 `stop`이었다.
- `max_tokens=12`로 보내면 stream과 non-stream 모두 `finish_reason="length"`로 끝난다. 내용은 `'{"action": "NEXT", "next_item": "Q'`처럼 **중간에 잘린 JSON**이고 `json.loads`가 실패한다. 서버는 오류를 내지 않는다.
- SDK의 `client.chat.completions.parse()`는 이 경우 `openai.LengthFinishReasonError`를 던진다.
- `completion_tokens`에는 EOS(`<|im_end|>`)가 들어간다. 내용이 95토큰일 때 `completion_tokens`는 96이었다. 그래서 `max_tokens` 예산에는 EOS 1토큰이 포함된다.

## 2. enable_thinking=false 전달 (질문 2)

- 채팅 엔드포인트의 `chat_template_kwargs`는 **v0.5.1부터** 있다. PR #5709("Add template related params to request", 2024-07-02 병합)에서 들어왔다. GitHub API로 보면 `protocol.py`의 `chat_template_kwargs` 등장 횟수가 v0.5.0에서 0번, v0.5.1에서 1번이다 (실행).
- 0.34.0에서는 이 값이 템플릿 렌더러로 넘어간다 [vS:vllm/entrypoints/openai/chat_completion/protocol.py `build_chat_params`] (소스).
- Qwen3 문서의 예시는 `extra_body={"chat_template_kwargs": {"enable_thinking": False}}`다 [vD:features/reasoning_outputs/] (문서).
- **실측:** A train 첫 레코드의 `prompt_tokens`를 비교했다 (실행).
  - `extra_body`로 넘기면 서버 값이 **613**이고, 로컬 jinja2 렌더 + tokenizers 결과(613)와 같다.
  - 넘기지 않으면 609다. 빈 think 블록 4토큰이 빠진다.
  - 이 결과로 두 가지를 확인했다. 서버가 모델 폴더의 `chat_template.jinja`를 쓴다. 아래 5절의 측정 방법도 서버와 일치한다.
- 서버 쪽 기본값으로 `--default-chat-template-kwargs '{"enable_thinking": false}'`를 줄 수 있다. 요청에 값이 있으면 요청 값이 이긴다 (`vllm serve --help=all`, [vS:vllm/renderers/params.py `with_defaults`]) (실행·소스).
- `reasoning_effort`를 보내면서 kwargs에 `enable_thinking`이 없으면, vLLM이 `enable_thinking`을 자동으로 정한다(같은 `build_chat_params`) (소스). 그래서 `reasoning_effort`는 보내지 않는다.

## 3. 생성 설정 (질문 3)

- `--generation-config`의 기본값은 `"auto"`다. 이때 모델 경로의 `generation_config.json`을 읽는다. `"vllm"`이면 읽지 않고, 폴더 경로를 주면 그 폴더의 파일을 읽는다 [vS:vllm/config/model.py `get_diff_sampling_param`] (소스, `--help` 문구).
- 적용하는 필드는 `repetition_penalty, presence_penalty, frequency_penalty, temperature, top_k, top_p, min_p, max_new_tokens(→max_tokens), skip_special_tokens`다. `do_sample`은 목록에 없다. `--override-generation-config`로 덮어쓸 수 있다 (소스).
- `eos_token_id`가 리스트이면 기본 EOS 말고 나머지 값(151643)을 stop 토큰에 더한다 [vS:vllm/sampling_params.py `update_from_generation_config`] (소스).
- 기동 로그(실행): `Default vLLM sampling parameters have been overridden by the model's generation_config.json: {'temperature': 0.6, 'top_k': 20, 'top_p': 0.95}`.
- 우선순위는 **요청 값 → 서버 기본값(generation_config) → OpenAI 기본값(temperature 1.0, top_p 1.0, top_k 0)**이다 [vS:…/chat_completion/protocol.py `to_sampling_params`, 주석 "Priority: user -> server default -> OpenAI default"] (소스).
- 요청에서 `temperature`를 빼면(SDK에 인자를 주지 않으면) 폴더 값 0.6이 쓰인다. 소스와 로그로 확인했다. 샘플링 결과로 0.6이 실제로 걸렸는지 통계적으로 재지는 않았다 (미검증).

## 4. compressed-tensors W4A16 서빙과 한 GPU에 두 서버 (질문 4)

**플래그**
- 별도 플래그가 필요 없다. `quantization=None`이면 config.json의 `quantization_config`를 읽는다 [vS:vllm/config/model.py] (소스). llm-compressor 문서도 `LLM("./…-W4A16-G128")`처럼 경로만 준다 [vD:features/quantization/llm_compressor/int4/] (문서).
- 실행 로그(실행): `quantization=compressed-tensors`, `Using MarlinLinearKernel for CompressedTensorsWNA16`, `Model loading took 5.68 GiB`.

**실측 메모리 (RTX 4070 SUPER, 총 11.99 GiB)** (실행)
- 조건은 `--max-model-len 2048 --gpu-memory-utilization 0.75`이고 나머지는 기본값이다. 이 GPU에서 기본값은 `max_num_seqs` 256, `max_num_batched_tokens` 2048이다 [vS:vllm/engine/arg_utils.py] (소스).
- 결과:
  - 가중치와 non-torch 5.91 GiB
  - 최대 활성화 1.14 GiB
  - CUDA graph 0.60 GiB
  - KV를 빼면 인스턴스당 **약 7.65 GiB**
- KV는 `152 blocks (1.34 GiB)`, `GPU KV cache size: 9,728 tokens`였다. 블록당 64토큰이다.
- 9,728 × 147,456 B = 1.336 GiB이므로 토큰당 **144 KiB**와 맞는다. 토큰당 KV는 2(K,V) × 36 × 8 × 128 × 2 B(bf16) = 147,456 B다.
- 시퀀스 하나의 최대 KV는 A(2048)가 288 MiB, B(1024)가 144 MiB다.

**`--gpu-memory-utilization` 의미** [vS:vllm/config/cache.py], [vS:vllm/v1/worker/utils.py `request_memory`] (소스)
- 이 값은 **인스턴스별** 상한이다. 예산은 `총 메모리 × 값`이다. 문서 문구는 "두 인스턴스면 각각 0.5"다.
- 0.34.0은 CUDA에서 extensible KV cache가 기본이다. 이때 이 값을 **비워 두면 1.0**이 된다.
- 문서는 GPU를 다른 프로세스와 나눠 쓸 때 값을 명시하라고 한다. 다른 프로세스에는 vLLM 시작 뒤에 메모리를 잡는 프로세스도 포함된다.
- 한 GPU에 두 서버를 띄우면 **반드시 명시**해야 한다. `--kv-cache-memory-bytes`를 주면 utilization을 무시하고 extensible 모드도 끈다.

**24 GB에 두 서버를 띄울 때의 산술** (미검증: 24 GB에서 동시 기동은 실측하지 못했다. 카드마다 vLLM이 보는 총 메모리 T가 다르다)
- 인스턴스당 KV는 `u×T − 7.65 GiB`다.
- T≈23.5 GiB, u=0.45이면:
  - 예산은 10.6 GiB이고, KV는 약 2.9 GiB(약 21,000토큰)다.
  - A는 2048토큰 시퀀스 약 10개, B는 1024토큰 시퀀스 약 20개를 동시에 담는다.
  - 두 서버를 합쳐 0.90이고, 남는 약 2.3 GiB는 드라이버와 기타 몫이다.
- B는 `max_model_len`이 작아도 활성화와 CUDA graph 크기가 `max_num_batched_tokens`와 `max_num_seqs`에 따라 정해진다. 그래서 고정비가 A와 비슷하다고 본다 (미검증).

## 5. 측정: 학습 데이터 토큰 길이 (실행: measure.py)

- 방법:
  - jsonl을 한 줄씩 스트리밍했다.
  - `tokenizers.Tokenizer.from_file(tokenizer.json)`에 `add_special_tokens=False`를 썼다. 이 토크나이저는 post-processor가 ByteLevel이라 BOS를 붙이지 않는다 [tok].
  - 템플릿은 `chat_template.jinja`를 jinja2 `ImmutableSandboxedEnvironment(trim_blocks=True, lstrip_blocks=True)`로 렌더했다. 프롬프트는 `messages[:2]`와 `add_generation_prompt=True, enable_thinking=False`로 만들었다.
  - 백분위는 nearest-rank 방식이다.
  - 모든 레코드는 system/user/assistant 세 개로 되어 있다.
- 출력 토큰은 '전체 렌더 − 프롬프트 렌더 − 마지막 `\n`'으로 셌다. 모든 레코드에서 정확히 '내용 단독 토큰 + 1(`<|im_end|>`)'이 나왔다.
- 서버 `prompt_tokens`와의 일치는 2절에서 확인했다.

| 모델·split | n | 프롬프트 max | 프롬프트 p99 | 출력(내용) max | 출력(내용) p99 | 출력+EOS max |
|---|---|---|---|---|---|---|
| A train | 55,735 | 765 | 717 | 202 | 181 | 203 |
| A val | 6,239 | **770** | 721 | 202 | 181 | 203 |
| A test | 6,843 | 750 | 720 | 202 | 181 | 203 |
| B train | 54,086 | **405** | 368 | **100** | 75 | 101 |
| B val | 6,035 | 405 | 367 | 99 | 75 | 100 |
| B test | 6,642 | 400 | 368 | 92 | 75 | 93 |

- (a) B 출력의 전체 최대는 내용 기준 **100토큰**(train)이고 p99는 75다. **B max_tokens = ceil(1.5 × 100) = 150**이다.
  - vLLM은 EOS도 `max_tokens`로 센다(1절). 그래서 실제 내용 상한은 149토큰이고, 학습 최대보다 49토큰 여유가 있다.
  - EOS를 포함한 길이(101)로 계산하면 152가 된다.
- (b) 프롬프트 최대는 A가 **770**(p99 721), B가 **405**(p99 368)다.
- (c) A 출력 최대는 202토큰(EOS 포함 203)이다. **800은 약 4배 여유**라 안전하다.
- (d) 필요한 길이는 `프롬프트 최대 + 출력 상한`이다.
  - A는 770 + 800 = 1,570이므로 **`--max-model-len 2048`**을 권한다. 여유는 478토큰이다.
  - B는 405 + 150 = 555이므로 **`--max-model-len 1024`**를 권한다. 여유는 469토큰이다.
- 길이 초과 동작 (실행, [vS:vllm/entrypoints/serve/utils/api_utils.py `get_max_tokens`], [vS:vllm/renderers/params.py]):
  - `max_tokens > max_model_len`이면 400 `BadRequestError`다("max_tokens=5000 cannot be greater than max_model_len=2048").
  - 프롬프트 자체가 `max_model_len`을 넘어도 400이다.
  - **프롬프트 + max_tokens가 max_model_len을 넘기만 하면 오류 없이 max_tokens를 `max_model_len − 프롬프트`로 줄인다.** 613 + 2000 > 2048인 요청이 받아들여졌다.
  - 그래서 A 프롬프트가 1,248토큰을 넘거나 B 프롬프트가 874토큰을 넘으면 출력 상한이 조용히 줄어든다.

## 6. HF 리비전 고정, 토큰, 캐시, 오프라인, 로컬 경로 (질문 5)

- 리비전 플래그 [vS:vllm/config/model.py] (소스):
  - `--revision`은 브랜치, 태그, 커밋 해시를 받는다.
  - `--tokenizer-revision`을 비우면 `revision`과 같은 값이 된다(`if self.tokenizer_revision is None: self.tokenizer_revision = self.revision`).
  - `--code-revision`은 원격 코드용이고 우리와 관계없다.
- 토큰 [HF-env] (문서):
  - `HF_TOKEN` 환경 변수는 저장된 토큰보다 우선한다.
  - vLLM에도 `--hf-token`이 있다. 다만 프로세스 인자에 비밀값이 드러나므로 환경 변수를 쓰는 편이 낫다(판단).
- 캐시 [HF-env], [vD:deployment/docker/] (문서):
  - `HF_HOME`(기본 `~/.cache/huggingface`) 아래 `hub/`가 다운로드 캐시다.
  - 문서 예시는 `-v ~/.cache/huggingface:/root/.cache/huggingface` 마운트다.
  - 같은 문서는 `VLLM_CACHE_ROOT`(기본 `~/.cache/vllm`)도 볼륨으로 두라고 한다. 그래야 torch.compile 산출물을 다시 쓴다. 이번 실측의 기동 시간은 44초였고, 그중 컴파일이 18.8초였다.
- 오프라인 [HF-env] (문서):
  - `HF_HUB_OFFLINE=1`이면 Hub에 HTTP 요청을 보내지 않고 캐시만 본다.
  - vLLM은 `huggingface_hub.constants.HF_HUB_OFFLINE`를 보고 `local_files_only`를 켠다 [vS:vllm/transformers_utils/repo_utils.py] (소스).
- **커밋 해시와 오프라인** (실행):
  - 공개 소형 저장소 `hf-internal-testing/tiny-random-gpt2`를 `revision=<sha>`로 받아 확인했다.
  - 해시로 받으면 `refs/main`이 생기지 않는다.
  - 오프라인에서 `revision=<sha>`는 찾지만 `revision="main"`은 `LocalEntryNotFoundError`가 난다.
  - 그래서 오프라인으로 다시 띄울 때도 **같은 `--revision <sha>`를 계속 줘야 한다**. 비공개 저장소에서는 시험하지 않았다 (미검증).
- **로컬 경로:** `vllm serve /home/user/sdabin/models/merged_A_1118_w4a16`에 `HF_HUB_OFFLINE=1`을 주고 정상 기동했다. 이때 폴더의 템플릿과 생성 설정이 적용되었다 (실행). 로컬 경로에서는 `--revision`이 쓰이지 않는다.

## 7. AsyncOpenAI 스트리밍, 오류, 잘림 감지, 타임아웃, 재시도 (질문 6)

- 3.x SDK의 HTTP 계층은 **httpx2**다(`httpx`가 아님) [oS:README.md], [oS:src/openai/_constants.py] (문서·소스).
  - 기본값은 `DEFAULT_TIMEOUT = httpx2.Timeout(timeout=600, connect=5.0)`, `DEFAULT_MAX_RETRIES = 2`다.
- 오류 분류 [oS:README.md "Handling errors"] (문서):
  - 4xx·5xx 응답은 `APIStatusError`의 하위 클래스다(400 `BadRequestError` … ≥500 `InternalServerError`).
  - 연결 실패는 `APIConnectionError`이고, `APITimeoutError`는 그 하위 클래스다.
  - 스트림을 읽는 중의 read timeout은 `APITimeoutError`, 그 밖의 HTTP 실패는 `APIConnectionError`다. **스트림 소비는 자동 재시도하지 않는다.**
- 실행 결과 (실행):
  - 스트림 요청이라도 검증 오류는 첫 응답에서 `BadRequestError 400`으로 나온다.
  - 닫힌 포트에 보내면 `APIConnectionError`다.
  - `timeout=0.05`로 보내면 `APITimeoutError`이고, `isinstance(e, APIConnectionError)`는 True다.
- 스트림 도중 서버 오류 [oS:src/openai/_streaming.py] (소스):
  - vLLM은 스트림 안에 `data: {"error": {...}}`를 보낸다 [vS:vllm/entrypoints/openai/chat_completion/serving.py] (소스).
  - SDK는 이를 **`APIError`(상태 코드 없음)**로 던진다. HTTP 200이 이미 나간 뒤이기 때문이다.
  - 실제로 이 오류를 일으켜 보지는 않았다 (미검증).
- 잘림 감지 (실행): 조각마다 `choice.finish_reason`을 보고 마지막으로 받은 값을 쓴다. 값은 `stop` 또는 `length`다. `stream_options={"include_usage": True}`를 주면 끝에 `choices`가 빈 usage 조각이 하나 더 온다. 이 조각은 finish_reason 판정에서 빼야 한다.
- 타임아웃의 의미 (https://httpx2.pydantic.dev/advanced/timeouts/, 문서): read는 '데이터 조각 하나를 기다리는 최대 시간'이다. 스트림에서는 조각 사이의 공백에 걸리고, 전체 시간을 제한하지 않는다. 전체 시간을 제한하려면 서비스에서 `asyncio.timeout`으로 감싼다.
- 참고 속도 (실행): 4070 SUPER에서 A 800토큰을 강제(`ignore_eos`)한 생성은 10.6초가 걸렸다(약 75 tok/s, 단일 요청). 24 GB 카드의 속도는 측정하지 않았다 (미검증).

## 8. /health, /metrics (질문 7)

- `/health`는 엔진이 정상이면 200(본문 없음), `EngineDeadError`면 503이다 [vS:vllm/entrypoints/serve/instrumentator/health.py] (소스). 기동이 끝나기 전에는 포트가 열리지 않아 연결이 거부된다. 기동 중 폴링에서 확인했다 (실행).
- `/metrics`는 Prometheus 텍스트이고 이름 접두사가 `vllm:`이다 [vD:usage/metrics/] (문서). 실측에서 108개 이름이 보였다 (실행). 운영에 쓸 만한 것:
  - `vllm:num_requests_running`, `vllm:num_requests_waiting`
  - `vllm:kv_cache_usage_perc`, `vllm:num_preemptions_total`
  - `vllm:time_to_first_token_seconds`, `vllm:e2e_request_latency_seconds`
  - `vllm:request_success_total`, `vllm:generation_tokens_total`
- 그 밖에 `/version`(`{"version":"0.34.0"}`), `/v1/models`, `/load`, `/ping`도 200이었다 (실행). `/v1/chat/completions/render`는 기본 설정에서 403이었다 (실행). 원인은 조사하지 않았다.

## 9. 테스트용 가짜 OpenAI 호환 서버 (질문 8)

- **respx/httpx 목은 이 SDK를 가로채지 못한다** (실행). respx 0.23.1이 `httpx`만 패치하기 때문이다. `respx.mock` 안에서 SDK 요청을 보내면 `route.called == False`이고 `APIConnectionError`가 난다.
  - SDK 문서도 같은 말을 한다. 레거시 HTTPX만 패치하는 RESPX는 SDK 요청을 가로챌 수 없고, 목은 `httpx2.MockTransport`로 만들라고 한다 [oS:httpx2.md "Request mocking and tests"] (문서).
- **openai-responses**(pytest 플러그인)는 최신 0.13.1(2025-12-02)이 `openai<3.0`과 `respx<0.23`을 요구한다(PyPI 메타데이터). 그래서 openai 3.x와 함께 쓸 수 없다 (실행).
- **ASGI 앱을 `httpx2.ASGITransport`로 붙이는 방식**은 동작한다(`http_client=httpx2.AsyncClient(transport=httpx2.ASGITransport(app=app))`). 다만 응답을 모아서 한 번에 넘긴다. 0.05초 간격으로 보낸 조각 다섯 개가 모두 0.25초에 도착했다 (실행). 이 방식으로는 조각이 하나씩 오는 동작을 시험할 수 없다.
- **작은 Starlette ASGI 앱을 uvicorn으로 빈 포트에 띄우는 방식**에서는 조각이 0.05, 0.10, …, 0.26초에 하나씩 왔다. `finish_reason` `stop`과 `length`, 500 응답(`InternalServerError`)도 SDK 그대로 재현되었다 (실행, `fake.py`).
- 유지되는 목 서버 라이브러리(llmock, openai-mock, mockllm)는 PyPI에서 이름만 확인했다. 우리 요구(`response_format`, `chat_template_kwargs`, finish_reason 제어)에 맞는지는 평가하지 않았다 (미검증).
- **권장:** 시험 코드 안에 둔 작은 Starlette 앱을 pytest 픽스처에서 uvicorn으로 빈 포트에 띄운다. 의존성은 starlette와 uvicorn뿐이고 실제 소켓과 SSE를 그대로 쓴다. `httpx2.MockTransport`는 스트리밍이 필요 없는 단위 시험에만 쓴다.

## openit 3단계 권장 사항

1. **구조화 출력(A)**
   - `response_format={"type":"json_schema","json_schema":{"name":"a_output","schema":…}}`를 쓴다. `guided_json`은 절대 쓰지 않는다. 조용히 무시된다.
   - 스키마의 `properties`는 학습 순서(알파벳 순)로 적는다. 최상위는 `action, next_item, note, reason, targets, values`, 항목은 `key, precision, save, status, value`다.
   - enum, anyOf, additionalProperties:false, 중첩 배열은 쓸 수 있다. multipleOf, uniqueItems, 여러 갈래 allOf는 피한다.
   - 공백 옵션은 기본값으로 둔다.
   - 백엔드는 `--structured-outputs-config.backend xgrammar`로 고정한다. 그러면 지원하지 않는 기능이 들어갔을 때 다른 백엔드로 조용히 넘어가지 않고 요청이 실패한다. 이 플래그로 기동해 보지는 않았다. 플래그 이름은 문서에서 확인했다.
   - A는 non-stream으로 부른다. `finish_reason == "length"`이거나 Pydantic 읽기가 실패하면 형식 위반으로 보고 서비스 규칙대로 한 번 다시 부른다.
2. **enable_thinking**
   - 요청마다 `extra_body={"chat_template_kwargs": {"enable_thinking": False}}`를 보낸다. 서버에도 `--default-chat-template-kwargs '{"enable_thinking": false}'`를 안전망으로 둔다.
   - `reasoning_effort`와 `--reasoning-parser`는 쓰지 않는다.
   - 시험에서는 가짜 서버가 요청 본문의 이 키를 확인한다.
3. **생성 설정**
   - `--generation-config`는 기본값 `auto`로 두고 플래그를 주지 않는다.
   - 요청에 temperature, top_p, top_k를 **넣지 않는다**. 그러면 폴더 값 0.6, 0.95, 20이 쓰인다.
   - 기동 로그의 "overridden by the model's generation_config.json" 줄을 배포 점검 항목으로 둔다.
4. **서버 두 대(24 GB 한 장)**
   - 양자화 플래그는 주지 않는다.
   - 공통 플래그는 `--gpu-memory-utilization 0.45`다. 비워 두면 1.0이 되어 GPU를 혼자 차지한다.
   - A는 `--max-model-len 2048 --served-model-name openit-a`, B는 `--max-model-len 1024 --served-model-name openit-b`이고 포트를 따로 준다.
   - A의 `/health`가 200이 된 뒤에 B를 띄운다(compose `depends_on: condition: service_healthy`). 이 순서는 판단에 따른 것이고 실측하지 않았다 (미검증).
   - 배포한 카드에서 기동 로그의 `GPU KV cache size`를 확인한다. A가 2,048토큰 이상, B가 1,024토큰 이상이어야 한다.
5. **가중치**
   - `vllm serve <비공개 repo> --revision <커밋 sha>`로 띄운다. tokenizer revision은 같은 값으로 따라간다.
   - `HF_TOKEN`은 비밀값 환경 변수로 준다.
   - `HF_HOME`(예: `/data/hf`)과 `VLLM_CACHE_ROOT`는 영구 볼륨에 둔다.
   - 첫 배포에서는 온라인으로 받는다. 이후 재기동은 `HF_HUB_OFFLINE=1`과 같은 `--revision <sha>`로 한다.
   - 미리 받아 둔 경로를 쓸 때는 `vllm serve /path/to/folder`로 띄운다.
6. **클라이언트**
   - `AsyncOpenAI(base_url=…/v1, api_key=…, max_retries=0, timeout=httpx2.Timeout(30.0, connect=2.0))`로 만든다. 재시도는 서비스 규칙에만 맡긴다.
   - B 스트림은 `with_options(timeout=httpx2.Timeout(15.0, connect=2.0))`로 부르고, 전체 시간은 `asyncio.timeout`으로 감싼다. 위 초 단위 값은 4070 SUPER 실측(800토큰 10.6초)에서 잡은 판단이다.
   - 오류는 세 갈래로 나눈다. `APIStatusError`는 status_code를 기록하고, `APIConnectionError`(그 하위의 `APITimeoutError` 포함)는 연결 오류로, 스트림 중 `APIError`는 서버 내부 오류로 처리한다.
   - B는 마지막 `finish_reason`이 `length`이면 잘림으로 기록한다.
7. **토큰 예산**
   - A는 `max_tokens=800`, B는 `max_tokens=150`이다.
   - 서비스는 `usage.prompt_tokens`를 기록한다. A가 1,248, B가 874를 넘으면 경고한다. 그 이상에서는 vLLM이 출력 상한을 조용히 줄이기 때문이다.
8. **헬스·지표**
   - 준비 확인과 compose healthcheck는 `GET /health == 200`으로 한다. 503은 엔진 사망이다.
   - 스크레이핑은 `/metrics`로 하고, 대기열, KV 사용률, TTFT, e2e 지표를 본다.
9. **시험**
   - 모델 없이 끝에서 끝까지 도는 시험에는 Starlette와 uvicorn으로 만든 가짜 OpenAI 서버(빈 포트, SSE)를 쓴다.
   - 가짜 서버는 `stop`, `length`, 500, 스트림 중 오류를 스크립트로 낸다.
   - respx와 openai-responses는 쓰지 않는다. openai 3.x에서 동작하지 않는다.
