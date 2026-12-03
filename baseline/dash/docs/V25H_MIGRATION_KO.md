# V25H를 적용할 위치와 공정한 비교

## baseline에 이미 있는 것과 아직 없는 것

PFDW/Winograd의 B/G/A,49-lane dataflow는 지정주제에서도 V25H 이전부터 있던 공통 계산 기반이다.
기법 적용 전 모델 자체는 일반 dense spatial CNN이다. Baseline RTL이 그 CNN을 정확한 PFDW로 계산한다.
따라서 V25H의 차이를 검사할 때 알고리즘·controller를 먼저 바꿀 필요가 없다.

| 항목 | 이번 baseline | 이후 V25H 적용 후보 |
|---|---|---|
| Kernel | 모든5x5위치활성 | coefficient threshold와 검증된 zero 연산 제거 |
| Conv1/Conv2 channels | 4/8전체 | 3/6등 validation으로 선택, 물리 배열 축소 |
| Spatial W | 8/8/8 | 5/6/6등 layer별 탐색 |
| Conv coefficient | runtime G(q),일반signed정수 | 사전계산 후 PoT1로 투영·QAT,정적상수화 |
| Conv multiplier | 49일반Booth | zero/sign/constant shift |
| Feature storage | U11/U11 | U8/U8,scale/bias 재설계 |
| Lane registers | 공통AW14/BW12/PW26 | full U8범위 및 실제coeff로 lane별 최소안전폭 |
| FC | W8 일반dot,48lane,1pass/chunk | SP2,term0/term1 temporal2pass/chunk |
| FC score | S32bias/add/argmax | 해당영상모델에서 증명된 reduced score식 |
| Kernel setting | 실제runtime spatial writes | fixed TD 상수,호환port 사용여부 기록 |
| Codec/LoRA | 단일모델,없음 | 이번 연계 증명에는 추가하지 않음 |

## 왜 개선 여지가 있는가

Baseline Conv 요청은4×144+8×4×16=1088회다. FC는3×ceil(128/48)=9회다.
일반 곱셈기는49개이고, 모든 요청에 G-transform과 weight pipeline이 존재한다.
V25H fixed TD는 이 runtime G/weight path를 없애며, PoT1은 곱셈기 자체를 없앨 수 있다.
입력이 하나의 작은 patch이므로 bank 전환이나 복잡한 attention의 비용이 이 효과를 가리지 않도록 했다.

3/6채널을 유지하는 후보라면 Conv 요청은3×144+6×3×16=720회로33.8% 줄어든다.
FC는3×ceil(96/48)×2=12회라 SP2의 추가3회가 있다. 총명목요청1097->732,약33.3% 감소다.
Pool 논리 bit 용량은704×11=7744bit(968B)에서528×8=4224bit(528B)로45.5% 감소한다.
이는 **후보 구조의 산술·저장 용량 계산**이며 실측 면적·전력·latency 감소가 아니다.
Channel mask,PoT zero 분포,QAT정확도에 따라 다른 후보가 채택될 수 있다.

## 독립 TD 근사는 다른 모델을 만든다

PoT1으로 G(q)의 각 원소를 독립 변경하면 일반적으로 정확한 spatial kernel G(g)의 부분공간을 벗어난다.
그래서 원래 F.conv2d에 spatial weight만 바꾸는 것으로 같은 optimized TD 연산을 재현할 수 없다.
Inverse block 결과도 더는 /4,/2로 정확히 나눠지지 않을 수 있다. 이후 optimized forward는 동일한
B-transform→coded coefficient multiply→block별 arithmetic floor inverse→channel accumulation을 직접 구현한다.
그 forward 안에서 QAT/fine-tuning하거나 teacher distillation을 해야 실제 RTL과 학습 모델이 맞는다.

특히 MNIST의 wrap/slice/bias식·W5/W6·T16/8/8·M67을 영상 모델에 그대로 복사하지 않는다.
Scale을 정하고 fixed-point 계약을 새로 유도한다. Baseline은 정상범위 S32와 RNE를 유지한다.
8bit activation으로 줄일 때 clipping만 적용하지 말고 LSB 변화와 bias/shift도 함께 바꾼다.

## 동봉 probe의 정확한 범위

`src/probe_v25h.py`는 baseline 파일을 수정하지 않고,validation에서 post-training 투영 후보를 계산한다.
Baseline scale 기준으로 Conv1 coefficient의W8->W5를8배,Conv2의W8->W6와Pool1 LSB 변화를32배,
FC의W8->W6와Pool2 LSB 변화를32배 복원해 비교한다. A8은 기존 activation scale의8배로 바꾼다.
Fixed width wrap은 쓰지 않는다. 이 산술을 구현할 새 optimized RTL의 정수 bias/scale식은 별도로 증명해야 한다.

Channel selection은 baseline weight norm으로3/6을 고르는 시작 후보다. Validation이나 hidden 특정입력에서
feature가0으로 보였다는 이유로 channel을 삭제하지 않는다. 채택은 검증을 거친 뒤 물리적 구조 변경으로 한다.
이 probe는 최적화 학습·실제 shift engine·PPA가 아니며 후보를 자동 채택하지 않는다.

## 이후 작업 순서

1. 실제 콘텐츠로 baseline을 학습하고 독립 validation 성능과 class 분포를 확인한다.
2. Transform-domain coded forward를 구현하고PoT1/SP2·A-bit·channel mask·threshold를 validation에서 탐색한다.
3. 필요하면 baseline logits를 teacher로 하여 coded 모델을 fine-tune한다. Baseline 학습에는 이 손실을 넣지 않는다.
4. Macro-F1 손실1percentage point 이내,높은열화->낮음 오판 악화 억제를 내부 시작 기준으로 둔다.
   이는 공식 대회기준이 아니며 표본수·seed 변동성·과최적화 여부를 함께 판단한다.
5. 채택된 weight에서 TD상수·shift/sign·pruned배열·A8·lane폭·FC2pass를 새 RTL로 생성한다.
6. 정수 reference와 optimized RTL 사이를 bit-exact 검사한다. Baseline와optimized의logit 동일성은
   근사 기법의 목표가 아니다. 정확도유지가 목표다.
7. 두 모델과 설정을 고정한 뒤 동일 independent test와 동일flow의Fmax/Power/Area를 측정한다.

## PPA 비교 시 분리할 효과

주 비교는 runtime-G baseline vs fixed-PoT optimized다. 입력영상·PVT·constraint·flow단계·memory방법·top controller를 맞춘다.
이때 개선에는 **programmability 제거와fixed-model specialization 비용**이 포함됨을 명시한다.
이를 숨기거나 일반programmable 모델에도 같은 수치가 나온다고 주장하지 않는다.

가능하면 exact fixed-TD 중간 비교군도 추가한다. Baseline→exact fixed-TD는G/precompute·상수화 효과,
exact fixed-TD→PoT1은coding효과,fullchannels→pruned는channel효과,A11→A8은precision효과를 분리한다.
Exact fixed constants도 합성기가 상수 곱셈을 shift/add로 바꿀 수 있으므로 그 실제 netlist를 기준으로 평가한다.
해당 중간/최적화 RTL은 이번 baseline package에 아직 없다.

Fmax를1/시작제약으로 부르지 않는다. Timing-clean 최소period를 찾거나 달성 주파수의 lower bound로 표기한다.
전력은 같은동작주파수·workload·profile혼합·duty cycle에서 비교한다. Vectorless와VCD/SAIF를 구분한다.
최초 weight loading은 inference-only energy에서 제외하고 별도로 기록한다. Actual input 및 cfg write로
RTLactivity를 생성할 때 runtime register를netlist에상수로묶어baseline을최적화하지 않는다.

ASAP7은cell area,FPGA는LUT/FF/DSP/BRAM으로별도표기한다. Configuration register가전체비용을차지하면
engine-only와full-top결과를함께보고한다. PPA이득은합성·배치배선·실제activity로검증해야한다.

## 근거

사용자 제공 `V25H_방법론.pdf`와 `V25_H_PFDW_Multiplierless.zip`의explorer,engine,manifest를 읽고
fixed TD·PoT1·structured pruning·A8·lane shaping·temporal FC·reduced score 적용 위치를 정의했다.
문서의fixed-weight허용여부확인권고는사용자가이미제공한최종대회공지의상수화허용조건에따라처리한다.
불필요하게다시승인을요청하지않는다. 원본파일은이패키지에재배포하지않았다.
