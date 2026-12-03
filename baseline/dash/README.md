# YAHO-DASH-B0 v2.0: V25H 적용 전 자유주제 베이스라인

**압축 영상 국소 열화 분류용 dense CNN과, 아직 V25H 최적화를 적용하지 않은 실행 가능한 RTL.**

이 패키지는 이전 DASH-AdaptCNN final의 21-tap·혼합 정밀도·codec bank를 재사용하지 않는다.
사용자가 요청한 **최적화 전 모델**을 새로 고정했다. V25H 적용 후 RTL은 이번 요청의 산출물이 아니다.

입력 28x28 밝기 Y → Dense Conv5x5(1→4) → ReLU/Pool → Dense Conv5x5(4→8)
→ ReLU/Pool → FC128→3 → 낮음/중간/높음 열화.

- 모든 5x5 위치 활성, 모든 4/8채널 유지. 구조적 pruning 없음.
- W8/W8/W8, Pool U11/U11. PoT1·SP2·coefficient threshold 없음.
- 단일 공유 모델. Codec 식별자·bitrate·원본 영상은 CNN 입력이 아님.
- Baseline RTL: 49개 일반 Booth multiplier, runtime G-transform, 실제로 동작하는 spatial weight 입력.
- Feature storage, lane 폭, score 폭을 V25H처럼 줄이지 않음. 실시간 weight 설정은 inference 전에 수행.

**완료:** 모델·학습/QAT/export·정수 참조·전체 baseline RTL·실제 RTL 기능 검증·flow 입력 생성.
**미측정:** 실제 콘텐츠에서 학습한 성능과 Vivado/ASAP7/OpenROAD의 Fmax·Power·Area.
`tests/fixtures`는 난수, `examples/smoke_trained`는 합성 잡음으로 학습한 기능 검사 모델이다.
둘 다 실제 영상 품질 모델 또는 대회 정확도 실적으로 사용하지 않는다.

## 설명서

- `docs/YAHO_DASH_B0_V25H_Baseline_Design.pdf`: 모델과 방법론 적용 관계를 설명하는 문서.
- `docs/MODEL_SPEC_KO.md`: 고정 모델·라벨·숫자·검증 범위.
- `docs/V25H_MIGRATION_KO.md`: 무엇을 이후에 바꿀지, 공정한 전후 비교 기준.
- `docs/RTL_CONTRACT_KO.md`: 실제 weight 설정과 입력/출력 규약.

## 설치 및 baseline 검증

모든 명령은 이 폴더에서 실행한다. Python 3.12, NumPy, PyTorch 2.5.1 CPU,
FFmpeg(libx264/libx265/ffv1), Icarus Verilog 11.0+ 환경에서 검증했다.

```bash
python -m pip install -r requirements.txt
python -m pip install torch==2.5.1 --index-url https://download.pytorch.org/whl/cpu
python tests/check_python.py
python tests/run_rtl.py
```

특정 툴 경로는 `--iverilog PATH --vvp PATH --ivl-base PATH`로 지정한다.
테스트가 재생성하는 fixture는 baseline의 수치·회로 검사만을 위한 자료다.

## 실제 데이터 학습

원본 콘텐츠를 먼저 train/validation/test로 나눈 뒤 `examples/sources.example.csv`를 참고해
`examples/sources.csv`를 만든다. 파일 경로는 실제 원본 경로로 채운다. 같은 콘텐츠의 편집본·압축본은
한 split에 둔다. SHA256 검사만으로 내용이 같은 다른 파일까지 잡을 수는 없다.

```bash
python src/prepare_videos.py --sources examples/sources.csv --out run/data
python src/controls.py --train run/data/train.npz --validation run/data/validation.npz --out run/controls
python src/train.py --train run/data/train.npz --validation run/data/validation.npz --out run/baseline
python tests/check_export_rtl.py --weights run/baseline --data run/data/validation.npz --out run/baseline_rtl_check.json
```

원본 프레임 전체를 AVC/HEVC로 인코딩한 다음 동일 좌표에서 패치를 추출한다. 전체 프레임을 28x28로
축소해 넣지 않는다. Local Gaussian SSIM으로 열화 라벨을 만들며, 원본은 라벨 생성에만 사용한다.
Codec별 세 class가 모두 있는지 audit를 확인한다. Training은 codec×class 균형 sampling을 쓴다.

기본 학습은 FP32 40epoch → train-only scale calibration → W8/A11 QAT 15epoch다.
이 QAT는 기본 정수 구현을 만들기 위한 절차이며 V25H의 W5/W6·PoT·A8 기법은 적용하지 않는다.
Validation으로 checkpoint를 고르고 test는 읽지 않는다. 권장 seed 반복은 2026/2027/2028이다.

`run/baseline`에는 checkpoint, spatial `.mem`, 정수 `weights_int.npz`,
RTL 설정용 `config_writes.mem`, manifest가 생성된다.

## V25H 적용 가능성 점검 - baseline과 별도

```bash
python src/probe_v25h.py --weights run/baseline --train run/data/train.npz --validation run/data/validation.npz --out run/migration_probe.json
```

이 명령은 baseline weight를 수정하지 않는다. Conv PoT1·FC SP2·A8·채널 3/6 후보의
post-training projection 결과를 validation에서 보는 시작점 검사다. 최적화 QAT, 채택된 최종 모델,
최적화 RTL, PPA 결과가 아니다. MNIST의 T16/8/8·M67을 영상 모델의 정답 설정으로 가정하지 않는다.

Baseline과 이후 최적화 모델의 설정을 고정한 뒤 같은 독립 test를 평가한다.

```bash
python src/evaluate.py --model run/baseline/weights_int.npz --train run/data/train.npz --validation run/data/validation.npz --test run/data/test.npz --out run/baseline_test.json
```

## Baseline PPA 실행 입력

```bash
python flow/prepare_flow.py --weights run/baseline --out build/baseline --clock-period 700
python flow/prepare_flow.py --weights run/baseline --scope engine --out build/baseline_engine --clock-period 700
make -C "$ORFS_ROOT/flow" DESIGN_CONFIG="$PWD/build/baseline/config.mk"
```

ASAP7·OpenROAD-flow-scripts와 slang frontend는 별도 설치가 필요하다. 700은 ASAP7 Liberty의 ps 단위를
가정한 시작 제약이다. 실제 Liberty unit을 확인한다. 700ps 통과나 최대 주파수를 이미 달성했다는 뜻이 아니다.
팀이 실제 사용하는 version/commit, corner, constraint로 맞추고 최적화본도 같은 조건으로 측정한다.

Baseline의 cfg port를 상수로 묶거나 spatial weight를 초기화 상수로 바꾸면 fixed-model specialization을
먼저 적용한 비교군이 된다. 주 비교에서는 실제 runtime 설정을 유지한다. 합성으로 일반 곱셈기가 남는지 확인한다.
상수화 비용만 분리하고 싶다면 별도의 exact fixed-TD 중간 비교군을 추가한다.
`--scope engine`으로 weight loading register 비용을 제외한 엔진 PPA를 별도 측정할 수 있다.
전체 top의 serial cfg/register 인터페이스는 지정주제 V24의 병렬 weight port와 동일한 회로가 아니다.
원래 V24와 절대 PPA를 비교하지 말고 이번 baseline/최적화본 내에서 비용을 분리한다.

Vivado 2024.1은 `build/baseline`에서 `vivado -mode batch -source vivado.tcl -tclargs PART`로 실행한다.
Vectorless power는 추정으로 기록하며 실제 activity 전력과 구분한다. `ppa_results_template.csv`는 빈 측정표다.
Flow 파일 생성 및 Icarus elaboration까지만 이번 환경에서 실행했다. Vivado/OpenROAD 실행 성공은 미확인이다.

## 재현용 합성 smoke

```bash
python tests/make_smoke_data.py --out smoke/data
python src/train.py --train smoke/data/train.npz --validation smoke/data/validation.npz --out smoke/model --fp-epochs 2 --qat-epochs 2 --synthetic-smoke
```

Full-top은 입력 전체를 저장하고 tile 요청을 하나씩 처리한다. 지정주제의 streaming controller·845cycle을
재현한 회로는 아니다. 추후 최적화 전후에 같은 controller를 유지해야 엔진·모델 최적화 효과를 분리할 수 있다.
