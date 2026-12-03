# IDEC CNN 가속기 RTL

IDEC 제출 RTL을 기능별 SystemVerilog 모듈로 분리했습니다. 합성 또는 상위 설계에 연결할 때 top module은 `cnn_accelerator_top`입니다. 배포본 루트를 기준으로 `rtl/sources.f`의 소스 순서와 include 경로를 적용합니다.

## 수정할 파일 찾기

| 기능 | 파일 |
|---|---|
| 외부 I/O를 코어에 연결 | `rtl/cnn_accelerator_top.v` |
| 단계 전환과 하위 모듈 연결 | `rtl/cnn_inference_core.sv` |
| 픽셀 수집, 7행 버퍼, Conv1 6×6 sliding window | `rtl/core/conv1_input_window.sv` |
| Conv1 양자화·max-pool·ReLU, Conv2 입력용 feature-map ring | `rtl/core/conv1_quantize_pool.sv` |
| Conv2 진행 제어, 2개 입력 채널 누산, 양자화·pooling | `rtl/core/conv2_accumulate_pool.sv` |
| 10개 FC 점수, argmax, 완료 pulse | `rtl/core/fc_score_argmax.sv` |
| Conv1·Conv2·FC의 요청 선택과 tag 구성 | `rtl/core/engine_request_scheduler.sv` |
| 공유 엔진의 pipeline 연결 | `rtl/engine/shared_shift_add_engine.sv` |
| P0–P2 입력 capture와 transform | `rtl/engine/input_tile_transform.sv` |
| P2–P3의 49-lane 병렬 처리와 lane별 비트폭 | `rtl/engine/shift_add_lane_array.sv`, `rtl/engine/lane_bit_widths.svh` |
| lane 공통의 signed shift-add와 weight 선택 | `rtl/engine/shift_add_lane.sv` |
| lane별 모델 계수 | `rtl/engine/conv_coefficient_table.svh`, `rtl/engine/fc_coefficient_table.svh` |
| P4–P6의 Conv inverse transform, FC reduction, 응답 | `rtl/engine/output_transform_reduce.sv` |
| 입력 파일·bias 포트 연결, 요청·점수·완료 검사 | `tb/tb_cnn_inference.sv`, `tb/cnn_test_weights.svh`, `tb/cnn_test_scoreboard.svh` |
| 공유 엔진과 제출 엔진의 cycle별 비교 | `tb/tb_shared_engine_equivalence.sv` |

편집할 엔진 RTL은 5,104줄에서 연결부 45줄과 기능별 블록으로 분리했습니다. 49개 lane은 같은 모듈을 인스턴스화합니다. 계수 파일의 24비트 항목은 `{signed12 coeff0, signed12 coeff1}`이고, 첫 번째 채널 또는 class 0 항목이 각 행의 최하위 word입니다.

## 인터페이스와 시점

`rst_n`은 active-low synchronous reset입니다. 이미지마다 reset을 적용한 다음, reset 해제 후 첫 rising edge는 priming에 사용합니다. 그 다음 rising edge부터 row-major 순서의 784개 unsigned 8-bit 픽셀을 연속 입력합니다. 입력 픽셀은 고정 타이밍으로 공급합니다.

공유 엔진은 한 cycle에 요청 하나를 받을 수 있습니다. `req_valid`를 샘플한 edge에서 6개 clock interval 뒤에 `rsp_valid`가 올라옵니다. `req_is_fc`가 FC와 Conv를 구분합니다. Conv의 `req_tag[15]`는 Conv1/Conv2, `[11:8]`과 `[7:4]`는 pooled row/column, `[3:2]`와 `[1:0]`은 출력/입력 채널입니다. FC는 `[3:0]`을 class로 사용합니다.

Conv1 요청을 우선하고, 필요한 Conv1 값이 ring에 기록되면 Conv2 요청을 발행합니다. Conv2의 48번째 pooled 값이 기록된 뒤 FC를 시작합니다. 마지막 FC 응답을 소비한 edge에서 `decision`이 갱신되고 `valid_out_6`가 한 cycle 동안 올라옵니다. 동일 점수에서는 먼저 처리한 낮은 class index가 선택됩니다.

`w_*` 포트는 기존 연결 호환을 위해 포함되어 있습니다. 가속기는 RTL의 고정 계수로 연산하며 `b_1`, `b_2`, `b_fc`를 실제 bias 입력으로 사용합니다.

## 실행

Python 3.9 이상과 Verilator 5.x(`--timing`), C++20 지원 컴파일러와 `make`가 필요합니다. 이 디렉터리에서 실행하면 빌드와 로그가 `build/` 아래에 생깁니다.

```bash
python3 scripts/run_simulation.py rtl --images 10
python3 scripts/run_simulation.py rtl
python3 scripts/run_simulation.py original
python3 scripts/run_simulation.py engine
```

`rtl`은 wrapper까지 연결해 기준 예측값·FC 점수·요청 수·완료 cycle을 검사합니다. `original`은 제출 RTL을 별도로 빌드합니다. `engine`은 원본 엔진과 모듈화 엔진을 같은 clock에서 구동해서 응답과 49개 lane의 P3 결과를 비교합니다.

PyPI Verilator wheel의 GCC 설정에서 coroutine 또는 precompiled header 관련 빌드 오류가 발생하면 아래와 같이 플래그를 전달할 수 있습니다.

```bash
python3 scripts/run_simulation.py rtl \
  --verilator-arg=-CFLAGS --verilator-arg=-std=c++20 \
  --verilator-arg=-MAKEFLAGS --verilator-arg=CFG_CXXFLAGS_PCH_I=-include
```

Vivado 환경에서 `xvlog`, `xelab`, `xsim`이 PATH에 있으면 아래 명령으로 실행할 수 있습니다. Windows에서는 설치 환경에 맞게 `python3` 대신 `python`을 사용합니다.

```bash
python3 scripts/run_simulation.py rtl --sim xsim
python3 scripts/run_simulation.py engine --sim xsim
```

원본 V28A의 게이트레벨 검증을 재실행하려면 제출 ZIP의 ASAP7 합성 netlist를 `original/synthesis/submitted_gate_netlist.v`에 넣고 `python3 scripts/run_simulation.py gls --sim xsim`을 실행합니다. 테스트벤치와 ASAP7 기능 모델은 저장소에 포함되어 있습니다.

## 검증 결과

Verilator로 원본과 모듈화 RTL을 각각 실행했습니다. 로그는 [verification/](verification/)에 있습니다.

| 검사 | 확인 결과 |
|---|---|
| 이미지 예측 | 원본 및 모듈화 RTL 각각 기준 예측 1,000/1,000 일치 |
| FC 점수 | 원본 및 모듈화 RTL 각각 10,000/10,000 bit-exact 일치 |
| 이미지 완료 | 1,000개 모두 첫 픽셀 capture를 cycle 1로 셌을 때 cycle 836에서 완료. 두 edge 사이 간격은 835 cycles |
| 이미지당 요청 | Conv1 288개, Conv2 96개, FC 10개 |
| 제출 이미지 라벨 기준 정확도 | 원본 및 모듈화 RTL 모두 990/1,000 |
| 공유 엔진 비교 | 수락 3,726개 중 유효 응답 3,716개 일치. 처리 중 reset으로 10개 취소. P3 유효 벡터 3,722개의 49개 lane 일치 |

모듈화 RTL의 검증 범위는 위 벡터에 대한 Verilator 2-state 기능 시뮬레이션입니다. [original/synthesis/](original/synthesis/)의 면적·타이밍·전력 리포트는 원본 제출 V28A의 합성 결과입니다.

## 검증 자료

`original/rtl/`에는 제출 RTL을 기능별 파일명으로 보관합니다. [대회 입력 데이터](../../baseline/mnist/data)는 Reference와 공유합니다. [reference/](reference/)에는 예측·FC 점수 기준값이 들어 있습니다. 기본 테스트는 이 자료와 자체 엔진 비교 벡터를 사용합니다. 원본의 별도 엔진 oracle과 독립 입력 테스트벤치를 실행하려면 해당 실험의 입력 파일이 필요합니다.
