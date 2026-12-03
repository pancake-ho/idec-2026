"""Source-backed run figures. No proxy is labeled measured PPA."""
from pathlib import Path
import numpy as np
from checks import read
from common import write_json


def render(work, state):
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    out = work / 'reports'
    out.mkdir(exist_ok=True)
    plt.rcParams.update({'font.size': 11, 'axes.spines.top': False, 'axes.spines.right': False})
    search = work / 'tasks/search/result.json'
    if search.exists():
        result = read(search)
        fig, axes = plt.subplots(1, 2, figsize=(11, 4), constrained_layout=True)
        for label, rows in [('PPO', result['ppo']['history']), ('Random', result['random']['history'])]:
            rewards = np.array([r['reward'] for r in rows])
            axes[0].plot(np.arange(1, len(rows) + 1), np.maximum.accumulate(rewards), label=label)
        axes[0].set(xlabel='Complete design proposals (3 layer actions each)', ylabel='Best observed search reward')
        axes[0].legend()
        values = [read(p) for p in sorted((work / 'candidates').glob('*/result.json'))]
        axes[1].scatter([v['mean_complexity_ratio'] for v in values], [v['mean_macro_f1'] for v in values], s=22, alpha=.6)
        axes[1].set(xlabel='Product-register payload ratio (proxy)', ylabel='Mean search macro F1')
        fig.suptitle('V28A-DASH offline design search | no test feedback | no measured PPA')
        fig.savefig(out / '01_design_search.png', dpi=180)
        plt.close(fig)
    test = work / 'tasks/test/result.json'
    if test.exists():
        results = read(test)
        labels = ['fixed_v28a', 'ppo', 'random']
        values = [[v['macro_f1'] for v in results['roles'][r].values()] for r in labels]
        fig, ax = plt.subplots(figsize=(7, 4.5), constrained_layout=True)
        positions = np.arange(3)
        ax.bar(positions, list(map(np.mean, values)), color=['#75889b', '#287e9d', '#b28b4b'], width=.6)
        for i, scores in enumerate(values):
            ax.scatter(np.linspace(i-.12, i+.12, len(scores)), scores, color='black', s=25, zorder=3)
        ax.set(xticks=positions, xticklabels=['Fixed W477', 'PPO selected', 'Random selected'], ylabel='Test macro F1', ylim=(0, 1))
        ax.set_title('Three CNN seeds; one DRL policy seed; previously observed test cohort')
        fig.savefig(out / '02_test_comparison.png', dpi=180)
        plt.close(fig)
        freeze = read(work / 'tasks/freeze/result.json')
        seed = str(freeze['representative_seed'])
        m = results['roles']['ppo'][seed]
        cm = np.array(m['confusion'])
        fig, axes = plt.subplots(1, 2, figsize=(10, 4.5), constrained_layout=True)
        im = axes[0].imshow(cm, cmap='Blues')
        for (i, j), n in np.ndenumerate(cm):
            axes[0].text(j, i, str(n), ha='center', va='center', color='white' if n > cm.max()/2 else 'black')
        names = ['Excellent', 'Great', 'Good', 'Poor']
        axes[0].set(xticks=range(4), yticks=range(4), xticklabels=names, yticklabels=names, xlabel='Prediction', ylabel='Target', title='PPO application confusion')
        axes[1].bar(np.arange(4)-.17, m['class_precision'], width=.34, label='Precision')
        axes[1].bar(np.arange(4)+.17, m['class_recall'], width=.34, label='Recall')
        axes[1].set(xticks=range(4), xticklabels=names, ylim=(0, 1), title=f'CNN seed {seed}; natural test class prior')
        axes[1].legend()
        fig.savefig(out / '03_application_classes.png', dpi=180)
        plt.close(fig)
    lines = ['# V28A-DASH 자유주제 실행 결과', '', '상태: `' + state['status'] + '`', '',
             '지정주제의 49-lane 공유 PFDW, Conv PoT1, 병렬 FC SP2 및 오프라인 DRL 설계 탐색 아이디어를 DASH 4등급 분류에 적용한다.', '',
             'PPO는 bit width와 pruning 설정을 고른다. 실제 추론은 고정된 계수의 RTL이 수행한다. DRL 정책은 칩에 탑재하지 않는다.', '',
             '이번 PPO는 새 DASH 적용 코드다. 제공 V28A ZIP에 원본 DRL 학습기가 없으므로 지정주제 정책과 동일한 정책을 재현했다고 주장하지 않는다.', '',
             'DASH scale/bias는 train에서 정하고, 활성값은 RNE + U8 saturation, bias/score는 signed32로 처리한다. 원본 MNIST wrap/slice 수치 규칙의 비트 단위 복제는 아니다.', '',
             '동일 2개 콘텐츠의 기존 temporal split과 이미 보고된 test를 사용했다. 새로운 콘텐츠 일반화나 ABR/QoE 개선을 입증하는 실험은 아니다.', '',
             'Reward의 product-register payload는 실제 생성 RTL의 lane 폭 합이다. area/power/delay가 아니며 기존 V28A 합성 수치를 DASH PPA로 전용하지 않는다.', '']
    if search.exists():
        result = read(search)
        lines += ['PPO 선택 설정: `' + str(result['ppo']['selected']['config']) + '`', '',
                  '무작위 탐색과 제안 횟수를 동일하게 맞춘다. 중복 cache로 실제 신규 평가 횟수는 다를 수 있으며, 단일 정책 seed 결과로 PPO 우월성을 주장하지 않는다.', '']
    if test.exists():
        lines += ['| 역할 | 3개 CNN seed 평균 test macro F1 |', '|---|---:|']
        for role in labels:
            lines.append(f'| {role} | {np.mean([m["macro_f1"] for m in results["roles"][role].values()]):.6f} |')
        lines += ['', 'Test는 freeze 이후 보고에만 사용했으며, 적용 모델을 바꾸는 데 사용하지 않았다.', '']
    if state.get('error'):
        lines += ['실패/중단 원인: `' + state['error'] + '`', '', '완료 결과와 optimizer checkpoint를 유지하므로 04_resume.sh로 이어서 실행한다.', '']
    (out / 'REPORT_KR.md').write_text('\n'.join(lines) + '\n')
    write_json(out / 'scope.json', dict(ppa='NOT_MEASURED', original_v28_drl_policy_reproduced=False,
        test_previously_seen=True, unseen_content_claim=False, runtime_ABR=False, application='Proposed CNN + offline design DRL to DASH 4 grades'))
