# PULSE · PPO-Guided Winograd CNN Accelerator

**경희 야호** · 경북대학교 IDEC 2026 창의 회로설계 챌린지 · 디지털 시스템 설계

PULSE는 28×28 MNIST CNN의 Conv1·Conv2·FC를 **하나의 49-lane 시프트·덧셈 엔진**으로 실행합니다. 대회 제공 Reference 대비 **표준셀 면적 59.36% 절감**, **이미지당 496사이클 단축**, **제공 1,000장 정확도 97.00% → 99.00%**를 달성했습니다. 이 구조를 DASH 영상 패치의 4등급 화질 분류로 확장했습니다.

[MNIST RTL](proposed/mnist/rtl/) · [DASH PPO 코드](proposed/dash/drl/) · [검증 자료](docs/) · [최종 포스터](#최종-발표-포스터)

## 저장소 구성

| 경로 | 확인할 내용 |
| --- | --- |
| [baseline/mnist](baseline/mnist/) | 대회 제공 Reference RTL·테스트벤치와 공통 평가 입력 |
| [baseline/dash](baseline/dash/) | 자유주제 초기 YAHO-DASH-B0 비교 설계, 학습 코드와 RTL |
| [proposed/mnist](proposed/mnist/) | 최신 모듈화 RTL, 대회 제출 V28A, 테스트벤치와 정수 기준값 |
| [proposed/dash](proposed/dash/) | PPO 설계 탐색, QAT·정수 모델, RTL 생성과 검증, 평가에 사용한 PPO-SHIFT RTL |
| [docs](docs/) | 최종 포스터, RTL 파형, PPO 탐색 결과, 보조 합성 비교 |

## MNIST · 대회 제출 결과

| 지표 | 대회 Reference | 제출 RTL V28A | 변화 |
| --- | ---: | ---: | ---: |
| 정확도 · 대회 제공 1,000장 | 97.00% | **99.00%** | +2.00%p |
| 표준셀 면적 | 24,394.47 µm² | **9,912.74 µm²** | −59.36% |
| 표준셀 수 | 253,709 | **89,619** | −64.68% |
| 이미지당 처리 사이클 | 1,332 | **836** | −37.24% |
| Worst setup slack · 목표 주기 750 ps | −1,096.64 ps | **+4.96 ps** | 합성 후 setup 제약 충족 |

면적·타이밍은 최종 결과보고서 §3.6·§4.1의 OpenROAD/ASAP7 합성 결과입니다. 목표 주기는 750 ps, 입출력 지연은 150 ps입니다. 836은 첫 픽셀 포착을 포함한 사이클 수입니다. 추가 MNIST 입력 8,920장에서의 정확도는 93.08%입니다. [면적 리포트](proposed/mnist/original/synthesis/area.rpt) · [타이밍 리포트](proposed/mnist/original/synthesis/timing_power.rpt)

![MNIST 입력 픽셀 784개에서 decision과 valid_out_6까지의 Vivado 파형](docs/assets/mnist-inference-waveform.png)

제출 V28A의 ASAP7 게이트레벨 기능 검증에서 1,000장의 예측 및 처리 사이클을 확인했습니다. 최신 모듈화 RTL의 Verilator 회귀에서는 **예측 1,000건과 FC 점수 10,000개**가 정수 기준값과 일치했습니다. [추론 로그](proposed/mnist/verification/cnn_inference.log) · [엔진 비교 로그](proposed/mnist/verification/engine_equivalence.log)

## 아키텍처

![최종 포스터의 PULSE 공유 연산 엔진 구조](docs/assets/pulse-architecture.png)

- **PFDW** · 5×5 커널을 3×3, 3×2, 2×3, 2×2 블록으로 분해합니다. 채널 한 쌍의 2×2 출력 타일을 계산할 때 계수 곱 항은 100개에서 49개로 줄어듭니다.
- **공유 엔진** · Conv1·Conv2·FC가 P0–P6 파이프라인을 공유합니다. Conv1 입력 대기 구간에 준비된 Conv2 타일을 발행하고, FC의 48항은 16→4→1 부분합으로 줄입니다.
- **고정 계수** · Conv에는 PoT1, FC에는 두 항을 한 사이클에 처리하는 SP2를 적용합니다. Conv1 출력과 Conv2 입력은 3→2채널로 줄이고, 풀링 결과를 unsigned 8비트로 저장합니다. [스케줄러](proposed/mnist/rtl/core/engine_request_scheduler.sv) · [공유 엔진](proposed/mnist/rtl/engine/shared_shift_add_engine.sv)

## 강화학습 · 설계 단계의 PPO

**MNIST 지정주제**에서는 4,096 에피소드 동안 비트폭·계수 표현·pruning·채널 마스크를 탐색했습니다. 정확도 조건을 만족하는 후보들에서 구현 비용의 대리 지표를 줄이도록 설계했습니다. [탐색 설정과 보상식](proposed/mnist/PPO.md)

![MNIST PPO 탐색에서 정확도 하한별로 관측된 누적 최소 proxy 비용](docs/assets/mnist-ppo-search.png)

**DASH 자유주제**에서는 Conv1·Conv2·FC의 비트폭과 pruning 조합 216개를 탐색 공간으로 두고, PPO와 무작위 탐색에 각각 96개의 제안 예산을 적용했습니다. 선택 설정으로 QAT를 수행해 정수 모델과 RTL을 생성했습니다. 추론에는 고정 계수의 CNN 가속기를 사용합니다. [Action space](proposed/dash/drl/space.py) · [보상](proposed/dash/drl/environment.py) · [PPO 학습](proposed/dash/drl/ppo.py)

## DASH · 영상 화질 분류 결과

압축 영상의 28×28 휘도 패치에서 SSIM 기반 화질 등급 4개를 분류합니다. 최종 결과보고서 §4.2에서 패치 4,800개와 학습 seed 3개 평균의 정확도는 **Reference-DASH 68.03%**, **PPO 선택 68.33%**, **고정 경량화 설정 74.35%**였습니다. PPO 선택 회로는 최종 비교 회로 Reference-DASH의 899사이클에서 **830사이클**로 단축됐으며, 대표 입력 11개에서 RTL 및 게이트레벨 판정이 정수 기준값과 일치했습니다. [PPO-SHIFT RTL 및 검증 벡터](proposed/dash/rtl/ppo_shift/)

전성호([pancake-ho](https://github.com/pancake-ho))의 공개 기여는 [DASH 입력·정합·라벨링](https://github.com/pancake-ho/idec-2026/tree/f371fd64841cecf32169fceb31b5e081d6bfbd48/adv_theme/src/dash_cnn/data), [V25-H 기반 DASH 초기 이식](https://github.com/pancake-ho/idec-2026/tree/f371fd64841cecf32169fceb31b5e081d6bfbd48/adv_theme/v25_dash), [영상 비교 데모](https://github.com/pancake-ho/idec-2026/tree/f371fd64841cecf32169fceb31b5e081d6bfbd48/adv_theme/dash_img/demo)에서 확인할 수 있습니다.

## 빠른 검증

```bash
# MNIST 1,000장과 공유 엔진 회귀 · Verilator 5.x
python3 proposed/mnist/scripts/run_simulation.py rtl
python3 proposed/mnist/scripts/run_simulation.py engine

# DASH PPO 갱신·재개, 정수 모델 및 RTL 생성 · Python/PyTorch
cd proposed/dash
python -m unittest -v test_application
```

도구 버전과 전체 실험에 필요한 입력은 [MNIST 실행 안내](proposed/mnist/)와 [DASH 실행 안내](proposed/dash/)에 있습니다.

## 최종 발표 포스터

| 1쪽 · 아키텍처와 고정소수점 설계 | 2쪽 · PPO와 실험 결과 |
| --- | --- |
| [![최종 발표 포스터 1쪽](docs/assets/poster-1.jpg)](docs/assets/poster-1.jpg) | [![최종 발표 포스터 2쪽](docs/assets/poster-2.jpg)](docs/assets/poster-2.jpg) |

포스터의 MNIST Reference 전력은 750 ps setup 제약을 위반한 상태의 합성 추정치입니다. [발표·검증 자료 안내](docs/)
