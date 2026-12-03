# DASH PPO-SHIFT RTL

`v28_dash_top`은 4개 logit을 제공하는 CNN top입니다. `dash_chip`은 보조 ASAP7 합성에 맞춘 평가 인터페이스입니다. 동봉한 테스트벤치는 11개 입력의 클래스 판정을 기준값과 비교합니다.

```bash
iverilog -g2012 -s tb_ppa -o /tmp/pulse-dash-ppa.vvp \
  v28_dash_engine.sv v28_dash_core.sv v28_dash_top.sv dash_chip.sv tb_ppa.sv
vvp /tmp/pulse-dash-ppa.vvp
```

이 폴더에서 실행하면 `pixels.hex`와 `decision.hex`를 읽습니다. [보조 합성 비교 CSV](../../../../docs/results/dash/comparison.csv) · [측정 조건](../../../../docs/results/dash/measurement_scope.json)
