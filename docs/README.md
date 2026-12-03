# 발표 및 검증 자료

| 자료 | 범위 |
| --- | --- |
| [최종 포스터 1쪽](assets/poster-1.jpg) · [2쪽](assets/poster-2.jpg) | 대회 발표용 원본 2쪽 |
| [MNIST 실측 파형](assets/mnist-inference-waveform.png) | 최종 결과보고서 그림 15의 입력 스트림 및 결과 valid |
| [MNIST PPO 탐색 그래프](assets/mnist-ppo-search.png) | 최종 결과보고서 §4.1.1의 정확도 하한별 관측 최소 proxy 비용 |
| [DASH 보조 합성 비교](results/dash/comparison.csv) · [측정 조건](results/dash/measurement_scope.json) | 동일 클럭의 합성 후 vectorless 추정, 배치배선 전 |
| [이전 저장소 스냅샷](https://github.com/pancake-ho/idec-2026/tree/94b8dc08a90014aa1439fd7b76e1b214d57d2f09) | 초기 Golden Model, FC·Comparator 실험, FAR-PFDW V19 |

포스터의 MNIST Reference 전력은 750 ps setup 제약을 위반한 상태의 추정치입니다. README의 정량 비교에는 면적, 사이클, 정확도와 setup slack을 사용했습니다. DASH 보조 합성 비교의 전력 조건은 결과보고서 §4.2의 VCD 캡처 분석과 다릅니다.
