# 고정 베이스라인: YAHO-DASH-B0 v2.0

경희 야호 / 경북대학교 2026 창의회로설계 대회 / 디지털 자유주제

## 설계 목적과 현재 상태

압축 영상의 **지역 열화 3등급 분류**를 수행하는 별도 CNN을 팀이 설계하고, 지정주제 V25H 방법론을
적용하기 전 기준점을 제공한다. MNIST 분류와 다른 응용이며, 대회 연계성은 V25H의 hardware/software
공동 최적화가 다른 task에서도 유효한지 이후 실험으로 보이는 데 있다.

현재 산출물은 정확하게 **최적화 전 모델 정의, 학습 코드, 정수 모델, baseline RTL 구현**이다.
실제 영상에서 유효한 학습 가중치·정확도나 최적화 후 RTL·PPA는 포함하지 않는다. 완성된 범위를 혼동하지 않는다.
이전 DASH-AdaptCNN final의 21tap·side W6·Pool1 U8·LoRA·3 bank는 baseline에 넣지 않았다.

## 모델 입출력

입력은 디코딩된 Y 밝기 패치 28x28 uint8, 학습 실수 표현은 Y/256이다. 추론에 원본·bitrate·CRF·codec ID를
주지 않는다. AVC와 HEVC 콘텐츠를 하나의 모델로 학습한다. Codec 정보는 데이터 감사와 비교군 평가에만 쓴다.
단일 bank를 기준점으로 삼아, fixed coefficient specialization의 효과에 codec bank 증가 비용이 섞이지 않게 했다.

출력 class0=낮음, class1=중간, class2=높음이다. Logit 3개는 signed32, argmax 동률이면 작은 class index를 고른다.
Softmax는 정확도 측정이나 추론 결정에 필요하지 않으므로 RTL에 넣지 않는다.

| 층 | 규격 | 출력 CxHxW |
|---|---|---|
| Input | 밝기 Y | 1x28x28 |
| Conv1 | dense5x5, 1->4, stride1, valid | 4x24x24 |
| ReLU/quant + MaxPool | RNE, clip U11, 2x2 stride2 | 4x12x12 |
| Conv2 | dense5x5, 4->8, stride1, valid | 8x8x8 |
| ReLU/quant + MaxPool | RNE, clip U11, 2x2 stride2 | 8x4x4 |
| Flatten/FC | CHW, 128->3 | 3 |

가중치 1,284개, bias15개로 총 1,299학습 파라미터다. FP32 기준 약5.1KiB, 정수 weight+bias의
논리 용량은 1,344B(shift metadata 제외)다. BN·skip·depthwise·sigmoid·attention·LoRA가 없다.
커널 25개 계수는 모두 자유롭게 학습하며 block/channel mask, PoT regularization, pruning penalty를 쓰지 않는다.

## 왜 4/8채널·5x5를 선택했나

5x5는 지정주제의 6x6 입력 tile, 2x2 출력, 49-lane 분할 transform을 수정 없이 옮길 수 있다.
두 층이 국소 경계·질감과 그 조합을 읽도록 4/8채널을 배정했다. 마지막4x4 공간을 FC까지 남긴다.
일반 곱셈기 제거와 Conv1 pruning이 Conv2 입력·계산·buffer를 함께 줄이는 구조다.

작은 4/8채널 모델은 baseline 면적을 부풀리기 위한 대규모 CNN이 아니다. 다만 실제 task에 필요한 채널 수가
검증된 것은 아니다. 3/6으로 줄일 여지는 후보일 뿐, 이 구조라서 그만큼 prune해도 정확도가 유지된다는 보장은 없다.
단일 밝기 패치로 원래 흐린 영상과 압축 때문에 흐려진 영상을 구분하기 어려운 경우도 평가해야 한다.

## 라벨과 데이터

정규화한 reference와 압축 영상의 같은 좌표 28x28 패치로 local SSIM을 계산한다. Threshold는 낮음≥0.97,
중간[0.90,0.97), 높음<0.90이다. 이는 객관 SSIM 대리 라벨이며 사람의 MOS나 화면 전체 화질 점수와 다르다.
Threshold는 설계 선택이다. 실제 test를 보고 바꾸지 않는다.

Gaussian11x11 sigma1.5, valid window18x18, population moments, data_range255,
K1=.01/K2=.03으로 고정한다. padding이나 sample covariance를 쓰는 SSIM과 수치가 달라질 수 있다.
코드 `data.ssim_local`이 라벨 계약이다. FFmpeg 내장 SSIM과 동일하다고 가정하지 않는다.

원본 콘텐츠 기준 train/validation/test를 먼저 분리한다. SHA256와 source_id 겹침을 코드가 거부하지만,
같은 작품의 다른 파일·편집본을 알아보는 자동 내용 검사는 없다. 사람이 source를 묶어야 한다.
권장 시작점은 원본30개 이상 train, validation/test 각10개 이상이며 공식 대회 기준이나 통계적 충분성 보장은 아니다.
가능하면 독립 원본 수를 더 확보한다. 반복된 패치 수를 독립 콘텐츠 수로 주장하지 않는다.

기본 전처리는 640x360,12fps,첫8초,lossless FFV1 reference,yuv420p,tv range다. 전체 frame을 AVC/HEVC로
CRF18/30/42 encode한 뒤 decoded Y에서 초당1frame·5개 고정좌표 패치를 뽑는다. 8초면 원본당240패치다.
해상도·fps·좌표 규칙은 모든 split에 같게 적용한다. 같은 frame index와 frame count를 확인한다.
이 코드는 직접 만든 encode의 대응을 이용하며 임의의 외부 영상 쌍의 시간/공간 정합 기능은 아니다.

Metadata-only, metadata+mean/std/차분 특징 linear control을 함께 제공한다. 단순 관측 정보로 풀리는 라벨인지
확인하는 대조군이며 최신 화질 모델과의 비교를 대신하지 않는다. 최종 CNN 자체에는 이 정보를 입력하지 않는다.

## baseline 정수 계약

W8/W8/W8 signed[-128,127], Pool1/2 U11[0,2047], 누산/bias/score S32다.
일반 W8/A11 QAT는 실행 가능한 기본 정수 CNN을 만들기 위한 것이다. V25H의 W5/W6·PoT·A8 축소는 아니다.
Transform-domain 계수는 G(q) 그대로이고, 비트 제거·threshold·근사 coding을 적용하지 않는다.

- 입력 실수 LSB:2^-8. Weight scale: 각 층 power-of-two 2^ew.
- Pool1 LSB:2^ea1, shift s1=ea1+8-ew1. Pool2 LSB:2^ea2, s2=ea2-ea1-ew2.
- Bias 단위는 Conv1:2^(-8+ew1), Conv2:2^(ea1+ew2), FC:2^(ea2+ewfc).
- s1/s2는0..31. Round-nearest-even:2.5->2,3.5->4; 그 뒤 비음수 포화.
- 모든 허용 weight/input 범위로 누산 상·하한을 계산해 S32 overflow export를 거부한다. Wrap-around 없음.
- U11 데이터의 B-transform은 전체 범위[-4094,8188] 안에서 lane별로 다르다. Baseline은 공통S14로 담는다.
- W8 G-transform의 최악 범위[-1152,1143]는 공통S12로 담는다. 곱은 공통S26, inverse 중간은S32.
- 정확한 G(q)일 때 각 block inverse의 /4,/2,/2,/1은 정확히 나누어진다. Baseline direct와 PFDW 출력은 동일하다.

Calibration은 train 최대1024패치에서 이루어지고 scale은 QAT에서 고정한다. 보지 못한 입력에서 clip이
일어나지 않는다는 보장은 아니다. 실제 validation/test에서 포화·오판과 class별 결과를 확인한다.

## 학습과 평가

기본 FP32 40epoch lr1e-3, QAT15epoch lr2e-4, AdamW decay1e-4, batch64다. Codec×class를 균형 sampling한다.
Train의 codec별3class가 하나라도 없으면 학습을 거부한다. Validation macro-F1으로 checkpoint를 고른다.
최적 학습 횟수로 입증된 값이 아니라 재현 가능한 시작 설정이다. Seed2026/2027/2028의 변동성을 확인한다.

Accuracy,macro-F1,codec별confusion,severe->low 오판율을 함께 기록한다. 특정 class가 없는 split에서
계산상 오판율0을 좋은 성능으로 해석하지 않는다. 원본 콘텐츠 단위 신뢰구간을 권장하며 bootstrap 코드는 포함하지 않는다.
실제 baseline이 control보다 시각 정보를 유효하게 이용하는지 먼저 확인한 뒤 최적화한다.

## 실행 검증과 한계

Python:1000개의 full dense tile,2 weight set×4image=8전체추론,262176개 RNE값,SSIM경계·identity,
export roundtrip,우하단block 사용 및 모든 V25H flag=False 검사 통과.
RTL:256 engine 요청 및2 weight set×4image=8top transaction 통과. 가중치 교체에 따라 score가 바뀌고
입출력 stall에서도 NumPy 정수 score와 일치했다. 합성 데이터로 학습한 모델도4패치×2load=8transaction 통과.
동봉 V25H explorer의 B49/G49 행렬과 전 원소가 동일함을 실행 확인했다.

PPA flow 입력 생성과 Icarus elaboration만 검증했다. Vivado/OpenROAD 합성·배치배선·전력은 실행하지 않았다.
난수 fixture와 합성 학습 checkpoint에는 실영상 품질 성능이 없다. V25H 지정주제의98%·845cycle·PPA값을
이 baseline 결과로 옮겨 적지 않는다.
