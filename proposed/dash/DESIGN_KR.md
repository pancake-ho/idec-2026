# 적용 구조와 검증 범위

## 무엇을 적용하는가

| 항목 | 제공 V28A 지정주제 | 이번 자유주제 |
|---|---|---|
| 입력 | MNIST 28×28 | BBB/ED의 decoded Y 28×28 패치 |
| 기본 CNN | Conv 1→2→3, pool 2회, FC48→10 | 같은 Conv/pool, FC48→4; 총 401 learned parameters |
| 엔진 | 공유 49-lane PFDW, P0→P6 | 제공 engine의 B 수평/수직 transform·stage·reduction 흐름 재사용 |
| Conv coding | 실제 선택 계수는 PoT1 | PoT1 유지 |
| FC coding | 두 signed PoT 항 병렬 계산 | 같은 병렬 SP2 유지, 클래스당 한 요청; 총 4회 |
| 설정 선택 | 선택점 W477/A88/T32-0-0 | 고정 선택점 대조 + DASH용 PPO 설계 탐색 |
| 출력 수치 | MNIST 특화 wrap/slice, live 8-bit bias | train-derived scale, embedded signed32 bias/score, RNE+U8 saturation |

위 수치 적응 때문에 지정주제 RTL과 파일 전체가 비트 단위로 동일하다는 뜻은 아니다. 49-lane 공유 연산 구조와 FC 병렬 SP2 아이디어를 실제 source 기반으로 적용한다. 사용자 원본 RTL은 수정하지 않고 `source_v28a/`에 보존한다.

원본 header에는 Conv 두 항 지원 설명도 있지만 실제 계수 98+294개에서 두 번째 항이 사용된 경우는 0개다. FC 480개 중 두 번째 항은 341개에서 사용된다. 따라서 Conv PoT1/FC SP2 선택점으로 해석한다. 원본 안의 V6/V24/V25 주석은 역사적 주석이며 프로젝트 기준을 V6로 되돌린 것이 아니다.

## DRL의 위치

DRL은 CPU의 오프라인 설계 도구다. 추론 RTL 안에 policy network를 넣지 않는다. 최종 계수는 RTL에 상수로 생성된다. weight compatibility 포트에 값을 넣어 모델이 교체된다고 가정하지 않는다.

구현은 PPO-Clip이며 actor/critic은 공통 32→32 MLP다. 세 개 layer에 대해 순차로 세 번 행동한다. 세 번째 행동 후 하나의 완성된 설계를 평가하고 보상을 받는다. gamma=1의 완전한 episode return을 사용하며 서로 다른 episode를 bootstrap으로 연결하지 않는다. 방법 출처: [Schulman et al., Proximal Policy Optimization Algorithms](https://arxiv.org/abs/1707.06347).

| 요소 | 이번 구현 |
|---|---|
| 상태 13개 값 | 현재 layer one-hot 3개, 앞선 layer의 bit/pruning 6개, 현재 layer 부모 가중치 통계 4개 |
| Conv1 action | bit {4,5} × pruning {0,16,32} |
| Conv2 action | bit {6,7} × pruning {0,8,16} |
| FC action | bit {6,7} × pruning {0,8,16} |
| 고정 사항 | channel 1→2→3, activation 8/8, Conv PoT1, FC 병렬 SP2, weight floor reduction |
| 전체 공간 | 6×6×6=216개; 기본 PPO 96개 제안 |
| 보상 | 3개 CNN 부모 seed의 mean search macro-F1 − 0.03×payload ratio − 0.1×poor→excellent rate |
| payload ratio | 생성될 49개 lane의 product register bit 수 합 / 고정 V28A 설정의 같은 합 |

이 보상은 새 DASH 적용 실험의 명시적 설계값이다. 제공 파일에 없는 원본 V28 DRL의 state/action/reward를 추측해서 동일 정책이라고 부르지 않는다. payload는 실제 생성 폭에서 계산하는 복잡도 proxy이고 PPA가 아니다. PPA, 전력 절감, 처리율 향상을 reward 결과만으로 주장하지 않는다.

각 후보 평가는 기존 INT8 부모 가중치를 고정한 PTQ 결과다. 선택 설정은 이후 동일 예산 QAT로 학습한다. PTQ 보상이 QAT 이후 성능을 정확히 예측한다고 가정하지 않는다.

## 데이터와 선택 규칙

train 23,800개를 그대로 QAT에 사용한다. 1,024개 train calibration은 scale 계산용이며 학습 데이터를 그 수만큼만 쓰는 것이 아니다. 원본 train·validation·test NPZ 내용은 기존 해시로 고정한다.

validation 4,800개/24개 source segment를 제목별 절반씩 search/selection으로 나눈다. 같은 source segment의 모든 representation·patch는 한 fold에 들어간다. 양쪽에 4개 class가 모두 있는 최초의 결정적 분할을 사용한다.

- search fold: DRL 및 동일 제안 예산 random 탐색의 reward.
- selection fold: QAT checkpoint 선택. PPO 설정을 이 fold나 test로 뒤집지 않는다.
- train: 동일 parent에서 설정별로 3개 CNN seed QAT, 같은 seed의 sampler 순서 동일, inverse-frequency replacement sampling + CE.
- test: 모든 역할의 설정·checkpoint와 대표 seed를 먼저 freeze한 뒤 결과 보고만 수행.

부모 checkpoint 자체는 과거 전체 validation으로 선택됐다. 따라서 새로 나눈 selection fold는 새로운 독립 holdout이라는 의미가 없다. test도 이미 과거에 보고된 집합이다. 이 실험은 기존 두 콘텐츠 안에서 적용 기능을 검증하는 단계다.

PPO는 best observed trajectory의 설정을 선택한다. greedy policy 설정도 기록하되 배포 설정을 사후에 바꾸지 않는다. random도 같은 규칙이다. 대표 CNN seed는 PPO의 validation-selection F1 중앙값으로 고르고, fixed/random RTL 비교에도 같은 seed를 쓴다. test는 이 선택에 관여하지 않는다.

DRL policy seed는 기본 2026 하나다. CNN seed 3개와 정책 seed 3개는 다르다. 단일 policy seed 및 작은 공간의 결과로 DRL이 random보다 우월하다고 일반화하지 않는다. cache 때문에 ‘제안 횟수 동일’과 ‘신규 평가 연산량 동일’도 다를 수 있다.

## 정수 모델과 RTL

1. float weight → INT8 code → pruning → layer bit floor reduction.
2. Conv는 49-lane G transform 후 lane별 PoT1; FC는 SP2의 최대 2개 signed PoT 항.
3. B transform·블록별 역변환 floor·입력 channel 합산 순서를 Python과 RTL에서 맞춘다.
4. bias를 더한 값을 train-calibrated shift로 nearest-even 반올림, ReLU, U8 포화 후 pooling한다.
5. FC는 같은 요청에서 두 shift 항을 합하고 full score를 signed32로 계산한다.
6. 각 lane 및 reduction 폭은 관측 최대값이 아닌 모든 독립 입력 byte 0..255의 interval bound로 생성한다.

RTL 파일은 `v28_dash_top.sv`(외부 연결), `v28_dash_core.sv`(원본 V28A의 streaming/버퍼/제어 적응), `v28_dash_engine.sv`(원본 P0..P6 transform과 병렬 SP2 계수 생성)로 나뉜다.

입력 인터페이스는 synchronous active-low reset 후 prime 1 cycle, 784 byte 연속 입력, 패치마다 reset이다. input backpressure/stall protocol은 없다. engine II=1은 패치 처리율 1 cycle이라는 뜻이 아니다. 외부 출력은 valid pulse, grade[1:0], signed32 logits 4개다.

## 실제 검증

제작 환경: 실제 동봉 부모 checkpoint와 저장된 train patch를 이용한 정수/RTL 기능 검사, 세 parent와 세 설정의 실제 Icarus MUL·SHIFT 검사, PPO update/정확한 resume, QAT resume, cache/RNG 검사. 세부 실제 수행 횟수는 `VERIFICATION.json`에 기록한다.

서버 전체 실행: 실제 train/validation으로 DRL/QAT, freeze 후 기존 test, fixed/PPO/random의 공통 대표 CNN seed에서 실제 RTL 검사. Python/QAT 점수·정수 MUL·병렬 SHIFT, 두 중간 feature map·네 score·argmax, 4개 FC request, reset, engine bubble/tag/latency를 점검한다.

이번 데이터 라벨은 native representation 해상도 기준 reference SSIM을 사용한 patch grade다. 같은 viewing resolution의 인간 품질이나 ABR QoE와 동일하지 않다. BBB/ED 두 콘텐츠에서의 성공을 신규 콘텐츠 일반화나 스트리밍 stall 감소로 표현하지 않는다.

합성/배치배선은 이 실행에 포함하지 않는다. 원본 SDC 750의 단위와 코너를 확인하지 않고 임의의 주파수로 변환하지 않는다. 원본 지정주제 PPA와 새 DASH RTL PPA를 혼용하지 않는다.
