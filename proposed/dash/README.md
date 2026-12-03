# DASH · PPO 기반 CNN 설계 탐색

압축 영상에서 추출한 28×28 휘도 패치를 받아 국소 SSIM 기반 화질 등급 4개를 예측합니다. 원본 영상과 SSIM은 정답 생성에 사용합니다. 최종 하드웨어는 MNIST의 V28A 49-lane 엔진 구조를 재사용하며, PPO는 학습 단계에서 계층별 설정을 선택합니다.

| 경로 | 내용 |
| --- | --- |
| [drl/](drl/) | 216개 설계의 action space, 검증 기반 보상, PPO 학습·체크포인트 |
| [cnn/](cnn/) · [training.py](training.py) | 혼합정밀도 QAT, 정수 추론, PFDW RTL 생성 및 검증 |
| [rtl/ppo_shift/](rtl/ppo_shift/) | PPA 평가에 사용된 PPO-SHIFT 회로와 11개 검증 벡터 |
| [source_v28a/](source_v28a/) | DASH RTL 생성에서 사용하는 원본 V28A 템플릿 |
| [verification/](verification/) | 기능 검사 입력 및 첨부본 검증 기록 |

Conv1·Conv2·FC에서 가중치 비트폭과 pruning 임계값을 고릅니다. PPO와 무작위 비교의 제안 예산은 각각 96개입니다. 보상은 검증 Macro-F1에서 RTL 곱 결과 레지스터 비트 수에 대한 비용과 `poor → excellent` 오분류 페널티를 차감합니다. 보상식의 비용은 설계 후보를 고르기 위한 대리 지표입니다. [설계와 수치 계약](DESIGN_KR.md) · [실험 설정](config.json)

## 빠른 검증

이 디렉터리에서 실행합니다. Python 3.10 이상과 [Python 의존성](requirements.txt)이 필요합니다. RTL 검증은 Icarus Verilog의 `iverilog`와 `vvp`를 사용합니다.

```bash
python -m unittest -v test_application
python verify_local.py --out /tmp/pulse-dash-rtl-check
```

폴더 재배치 후 Python 테스트 10개와, 3개 seed·3개 설정·2개 backend로 생성한 RTL 18개를 재검증했습니다. 보조 PPA용 PPO-SHIFT RTL도 11개 검증 벡터에서 모두 830사이클로 완료됐습니다.

전체 탐색·QAT·RTL 생성은 `--adv-root` 아래 `runs/avc4/data/`에 원본 실험의 `train.npz`, `validation.npz`, `test.npz`가 필요합니다. 데이터 해시는 [부모 모델 manifest](parents/manifest.json)에서 확인할 수 있습니다. 검증용 입력과 부모 INT8 체크포인트는 이 저장소에서 제공합니다.

```bash
python run.py doctor --adv-root /path/to/experiment
bash 01_run_all.sh /path/to/experiment
```

PPO 적용 회로의 보조 합성 비교는 [DASH 결과 자료](../../docs/results/dash/)에서 확인할 수 있습니다.
