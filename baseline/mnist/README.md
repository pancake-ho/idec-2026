# MNIST · 대회 제공 Reference

[rtl/](rtl/)은 2026 KNU IDEC CCDC에서 제공한 Conv1·Conv2·MaxPool/ReLU·FC·Comparator와 테스트벤치입니다. [data/](data/)의 1,000장 입력과 가중치·bias 파일은 [PULSE MNIST](../../proposed/mnist/) 회귀에서도 사용합니다.

## RTL 실행

이 디렉터리에서 실행합니다. 원본 `top_tb.v`는 Windows 절대 경로를 사용하므로, 아래 명령은 `build/`에 실행용 복사본을 만듭니다. Icarus Verilog가 필요합니다.

```bash
mkdir -p build
sed 's#C:/cnn_verilog/data/#data/#g' rtl/top_tb.v > build/top_tb.v
iverilog -g2012 -s top_tb -o build/reference.vvp \
  rtl/chip.v rtl/conv1.v rtl/conv2.v rtl/maxpool_relu.v \
  rtl/fc.v rtl/comparator.v build/top_tb.v
vvp build/reference.vvp
```

`top_tb`는 숫자 2의 단일 이미지로 동작을 확인합니다. 대회 제공 1,000장 테스트벤치 모듈은 같은 파일의 `top_tb_1000`입니다.
