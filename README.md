# PULSE · 49-lane Winograd CNN Accelerator

경북대학교 IDEC 2026 창의 회로설계 챌린지 디지털 시스템 설계 부문 · **경희 야호**

PULSE는 28×28 MNIST 숫자 분류를 위한 고정소수점 CNN 가속기입니다. 두 합성곱 계층과 FC가 하나의 **49-lane 시프트·덧셈 엔진**을 공유합니다. 대회 제공 Reference RTL 대비 **표준셀 면적 59.36% 절감**, **이미지당 처리 사이클 37.24% 단축**, **제공 이미지 1,000장 정확도 97.00% → 99.00%**를 달성했습니다.

[최신 SystemVerilog RTL](cnn_accelerator_rtl/rtl) · [실행 및 인터페이스](cnn_accelerator_rtl/README.md) · [검증 로그](cnn_accelerator_rtl/verification) · [합성 리포트](cnn_accelerator_rtl/original/synthesis)

## Reference 대비 결과

| 지표 | 대회 Reference | 제출 RTL (V28A) | 변화 |
| --- | ---: | ---: | ---: |
| 정확도 · 대회 제공 1,000장 | 97.00% | **99.00%** | +2.00%p |
| 표준셀 면적 | 24,394.47 µm² | **9,912.74 µm²** | −59.36% |
| 표준셀 수 | 253,709 | **89,619** | −64.68% |
| 이미지당 처리 사이클 | 1,332 | **836** | −37.24% |
| Worst setup slack · 목표 주기 750 ps | −1,096.64 ps | **+4.96 ps** | 합성 후 setup 제약 충족 |

합성 비교는 OpenROAD/ASAP7에서 목표 주기 750 ps와 입출력 지연 150 ps를 적용한 결과입니다. 836은 첫 픽셀 포착을 1로 포함한 수치이며, 첫 픽셀 포착부터 결과 출력까지의 상승 에지 간격은 835사이클입니다. 추가 MNIST 입력 8,920장에서는 93.08%를 기록했습니다. 근거는 최종 결과보고서 §3.6, §4.1과 [면적 리포트](cnn_accelerator_rtl/original/synthesis/area.rpt), [타이밍·전력 리포트](cnn_accelerator_rtl/original/synthesis/timing_power.rpt)입니다.

## 아키텍처

Reference는 Conv1·Conv2·FC에 독립 연산부를 두며, 특히 FC의 가중치 선택부터 48항 내적과 bias 가산까지 이어지는 경로가 주요 타이밍 병목이었습니다. PULSE는 연산부를 공유하고, 합성곱과 FC의 합산 경로를 파이프라인으로 나눴습니다.

```mermaid
flowchart TD
    input["28×28 픽셀 스트림"] --> window["7행 버퍼 · 6×6 윈도우"]
    window --> scheduler["Conv1 · Conv2 · FC 요청 스케줄러"]
    scheduler --> engine["49-lane 공유 파이프라인"]
    engine -->|Conv| pool["채널 합산 · 양자화 · MaxPool/ReLU"]
    pool -->|특징맵 재사용| scheduler
    engine -->|FC| argmax["FC 점수 · 스트리밍 argmax"]
    argmax --> output["클래스 ID · 출력 valid"]
```

- **Pool-Fused Decomposable Winograd (PFDW)** · 5×5 커널을 3×3, 3×2, 2×3, 2×2 블록으로 분해합니다. 입력·출력 채널 한 쌍과 2×2 출력 타일을 기준으로, 계수 곱 항을 직접 합성곱의 100개에서 49개로 줄입니다. 복원된 출력 4개는 MaxPool/ReLU를 거쳐 특징값 하나로 저장됩니다.
- **공유 엔진과 스트리밍 스케줄링** · Conv1·Conv2·FC가 P0–P6 파이프라인을 공유합니다. Conv1 입력 대기 중 필요한 Pool1 특징이 준비되면 Conv2 요청을 발행합니다. FC의 48항은 16→4→1 부분합으로 줄이고, 점수가 도착할 때마다 최댓값을 갱신합니다.
- **혼합정밀도와 고정 계수** · 설계 단계에서 PPO로 채널·정밀도·계수 표현을 탐색했습니다. Conv1 출력과 Conv2 입력을 3→2채널로 줄이고, 풀링 결과를 unsigned 8비트로 저장합니다. 추론 RTL은 고정 계수를 최대 두 개의 부호 있는 2의 거듭제곱 항으로 구현합니다.

## 코드와 검증

| 진입점 | 내용 |
| --- | --- |
| [Top wrapper](cnn_accelerator_rtl/rtl/cnn_accelerator_top.v) · [추론 코어](cnn_accelerator_rtl/rtl/cnn_inference_core.sv) | 8비트 픽셀 입력, 단계 제어, 4비트 클래스와 출력 valid |
| [스케줄러](cnn_accelerator_rtl/rtl/core/engine_request_scheduler.sv) · [공유 엔진](cnn_accelerator_rtl/rtl/engine/shared_shift_add_engine.sv) | 계층별 요청·태그 처리, 입력 변환, 공통 lane, 출력 복원 및 FC reduction |
| [추론 테스트벤치](cnn_accelerator_rtl/tb/tb_cnn_inference.sv) · [엔진 비교 테스트벤치](cnn_accelerator_rtl/tb/tb_shared_engine_equivalence.sv) | 분류·FC 점수·사이클 검증, 원본 대비 엔진의 응답 및 내부 lane 비교 |
| [원본 제출 RTL](cnn_accelerator_rtl/original/rtl) · [V19 이전 실험](far_pfdw_v19/README_KO.md) | V28A 비교 기준과 별도의 FAR-PFDW 실험 이력 |

최신 코드는 V28A를 코어·스케줄러·공통 lane·변환 블록으로 나눈 SystemVerilog 버전입니다. Verilator 회귀에서 **이미지 예측 1,000/1,000건**, **FC 점수 10,000/10,000개**가 정수 기준값과 일치했고, 모든 이미지가 836사이클에 완료됐습니다. 엔진 단위에서는 원본과 응답 3,716개 및 P3 벡터 3,722개를 비교했습니다. [추론 로그](cnn_accelerator_rtl/verification/cnn_inference.log) · [엔진 비교 로그](cnn_accelerator_rtl/verification/engine_equivalence.log)

대회 제출 V28A의 ASAP7 게이트레벨 기능 시뮬레이션도 1,000장 예측과 836사이클을 확인했습니다. 위 ASIC 면적·타이밍은 제출 V28A 기준입니다. 최신 모듈화 RTL은 정수 기준값과의 기능 검증을 완료했으며, 재합성·STA·게이트레벨 검증은 후속 평가 항목입니다.

### 빠른 실행

Python 3.9+, Verilator 5.x(`--timing`), C++20 지원 컴파일러와 `make`가 필요합니다.

```bash
cd cnn_accelerator_rtl
python3 scripts/run_simulation.py rtl --images 10
python3 scripts/run_simulation.py rtl
python3 scripts/run_simulation.py engine
```

## 응용 확장 · DASH 영상 화질 분류

같은 공유 엔진을 MPEG-DASH 영상의 28×28 휘도 패치 4등급 분류에 적용했습니다. 원본 영상은 오프라인 SSIM 라벨 생성에 사용하고, 추론에는 압축 영상에서 가져온 휘도 패치를 입력합니다. 최종 결과보고서 §4.2 기준, 패치 4,800개와 학습 seed 3개 평균에서 Reference-DASH 68.03%, PPO 선택 설정 68.33%, 고정 경량화 설정 74.35%를 기록했습니다. PPO 선택 회로는 899 → 830사이클로 단축됐으며, 대표 입력 11개에서 RTL 및 게이트레벨 판정이 정수 기준값과 일치했습니다.

전성호([pancake-ho](https://github.com/pancake-ho))의 공개 기여는 [DASH 입력·정합·라벨링 코드](https://github.com/pancake-ho/idec-2026/tree/f371fd64841cecf32169fceb31b5e081d6bfbd48/adv_theme/src/dash_cnn/data), [V25-H 기반 DASH 초기 이식](https://github.com/pancake-ho/idec-2026/tree/f371fd64841cecf32169fceb31b5e081d6bfbd48/adv_theme/v25_dash), [영상 비교 데모](https://github.com/pancake-ho/idec-2026/tree/f371fd64841cecf32169fceb31b5e081d6bfbd48/adv_theme/dash_img/demo)에서 확인할 수 있습니다.
