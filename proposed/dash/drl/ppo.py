"""PPO-Clip on complete 3-step design episodes, with true terminal masking.

Method: Schulman et al. https://arxiv.org/abs/1707.06347
This is a new DASH application policy, not a reconstruction of an absent V28 DRL trainer.
"""
from pathlib import Path
import numpy as np
import torch
from torch import nn
from torch.distributions import Categorical
from common import save_torch


class Policy(nn.Module):
    def __init__(self, observations, actions):
        super().__init__()
        self.net = nn.Sequential(nn.Linear(observations, 32), nn.Tanh(), nn.Linear(32, 32), nn.Tanh())
        self.actor = nn.Linear(32, actions)
        self.critic = nn.Linear(32, 1)

    def forward(self, x):
        features = self.net(x)
        return Categorical(logits=self.actor(features)), self.critic(features).squeeze(-1)


def train(space, stats, evaluator, options, folder, identity):
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    torch.manual_seed(options['seed'])
    policy = Policy(space.obs_size, space.action_count)
    optimizer = torch.optim.Adam(policy.parameters(), lr=options['lr'])
    resume = folder / 'resume.pt'
    history, updates, first = [], [], 0
    if resume.exists():
        saved = torch.load(resume, map_location='cpu', weights_only=True)
        if saved['identity'] != identity or saved['options'] != options:
            raise ValueError('PPO resume identity differs')
        policy.load_state_dict(saved['policy'])
        optimizer.load_state_dict(saved['optimizer'])
        torch.set_rng_state(saved['rng'])
        history, updates, first = saved['history'], saved['updates'], saved['episodes']
    for start in range(first, options['episodes'], options['episodes_per_update']):
        rows = []
        count = min(options['episodes_per_update'], options['episodes'] - start)
        for episode in range(start, start + count):
            actions, trajectory = [], []
            for layer in range(3):
                obs = torch.from_numpy(space.state(actions, stats))
                with torch.no_grad():
                    distribution, value = policy(obs)
                    action = distribution.sample()
                    logp = distribution.log_prob(action)
                trajectory.append((obs, action, logp, value))
                actions.append(int(action))
            result = evaluator(space.config(actions))
            # Gamma=lambda=1, zero intermediate rewards, terminal at every third transition.
            # Every complete episode's undiscounted return is its own terminal reward.
            reward = float(result['reward'])
            if not np.isfinite(reward):
                raise ValueError('Nonfinite environment reward')
            rows.extend((obs, action, logp, value, reward) for obs, action, logp, value in trajectory)
            history.append(dict(episode=episode + 1, config=space.config(actions), reward=reward,
                                search_macro_f1=result.get('mean_macro_f1'), candidate_id=result['id']))
            print('PPO_EPISODE', episode + 1, 'reward', round(reward, 6), 'config', actions, flush=True)
        observations = torch.stack([r[0] for r in rows])
        actions = torch.stack([r[1] for r in rows])
        old_logp = torch.stack([r[2] for r in rows])
        old_value = torch.stack([r[3] for r in rows])
        returns = torch.tensor([r[4] for r in rows], dtype=torch.float32)
        advantages = returns - old_value
        advantages = (advantages - advantages.mean()) / advantages.std(unbiased=False).clamp(min=1e-8)
        before = torch.cat([p.detach().flatten().clone() for p in policy.parameters()])
        for _ in range(options['epochs']):
            distribution, value = policy(observations)
            logp = distribution.log_prob(actions)
            ratio = (logp - old_logp).exp()
            surrogate = torch.minimum(ratio * advantages, ratio.clamp(1 - options['clip'], 1 + options['clip']) * advantages)
            actor_loss = -surrogate.mean()
            value_loss = (value - returns).square().mean()
            entropy = distribution.entropy().mean()
            loss = actor_loss + options['value_weight'] * value_loss - options['entropy'] * entropy
            if not bool(torch.isfinite(loss)):
                raise ValueError('Nonfinite PPO loss')
            optimizer.zero_grad(set_to_none=True)
            loss.backward()
            norm = nn.utils.clip_grad_norm_(policy.parameters(), options['max_grad_norm'], error_if_nonfinite=True)
            optimizer.step()
        after = torch.cat([p.detach().flatten() for p in policy.parameters()])
        updates.append(dict(episodes=start + count, loss=float(loss.detach()), entropy=float(entropy.detach()),
                            gradient_norm=float(norm), parameter_l2_change=float((after - before).norm())))
        save_torch(resume, dict(identity=identity, options=options, policy=policy.state_dict(), optimizer=optimizer.state_dict(),
                               rng=torch.get_rng_state(), history=history, updates=updates, episodes=start + count))
    # The best observed complete DRL trajectory is deployed, as declared before search.
    best = max(history, key=lambda r: r['reward'])
    greedy = []
    for _ in range(3):
        with torch.no_grad():
            dist, _ = policy(torch.from_numpy(space.state(greedy, stats)))
        greedy.append(int(dist.probs.argmax()))
    return dict(history=history, updates=updates, selected=best,
                greedy_config=space.config(greedy), selection_rule='best_observed_PPO_trajectory_first_tie',
                policy_seed=options['seed'], multiple_policy_seed_claim=False)
