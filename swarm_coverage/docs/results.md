Evaluation on 100 unseen random maps (20x20, 4 drones, 100-step budget).

| Policy | Final coverage | Maps fully covered | Steps to 90% (mean ± std) | Steps to 100% (completed maps) | Collisions / episode |
|---|---|---|---|---|---|
| MAPPO (ours) | 100.0% | 99% | 34.8 ± 3.7 | 55.8 | 0.04 |
| Greedy frontier | 99.7% | 96% | 43.5 ± 8.2 | 65.5 | 10.16 |
| Random walk | 31.4% | 0% | 100.0 ± 0.0 | n/a | 15.51 |

MAPPO reaches 90% coverage 20.2% faster than the greedy frontier baseline.

Fleet-size generalisation (50 unseen maps per size; the policy was trained with 4 drones only):

| Drones | MAPPO steps to 90% | Greedy steps to 90% | MAPPO maps fully covered | Greedy maps fully covered |
|---|---|---|---|---|
| 2 | 66.4 | 78.0 | 58% | 8% |
| 3 | 44.7 | 55.7 | 96% | 90% |
| 4 | 34.7 | 43.8 | 100% | 98% |
| 5 | 29.8 | 36.4 | 100% | 98% |
| 6 | 27.8 | 34.4 | 100% | 100% |
