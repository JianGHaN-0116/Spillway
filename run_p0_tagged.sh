#!/bin/bash
cd ~/dasfaa
source venv/bin/activate

scenarios=("E4_lowcost" "E5_highcost" "E6_slow" "E7_repeat" "E10_adaptive")
seeds=(100 200 300)

echo "Starting P0 experiments with proper tags at $(date)"

for scenario in "${scenarios[@]}"; do
  for seed in "${seeds[@]}"; do
    echo "Running $scenario seed $seed..."
    python experiments/run_experiment.py \
      --scenario $scenario \
      --method proposed \
      --seed $seed \
      --tag "s${seed}" \
      --duration 90 > "logs/${scenario}_s${seed}.log" 2>&1
    echo "Completed $scenario seed $seed at $(date)"
  done
done

echo "All P0 experiments completed at $(date)!"

# Verify results
python << 'PYEOF'
import pandas as pd
df = pd.read_csv('results/summary.csv')
print(f'\nTotal runs: {len(df)}')

# Count repetitions for key scenarios
key_scenarios = ['E4_lowcost', 'E5_highcost', 'E6_slow', 'E7_repeat', 'E10_adaptive']
print('\nKey scenarios (proposed) repetition counts:')
for sc in key_scenarios:
    # Match scenario__proposed_s100, scenario__proposed_s200, scenario__proposed_s300
    count = len(df[df['run'].str.match(f'^{sc}__proposed_s\d+$', na=False)])
    print(f'  {sc:15} n={count}')
PYEOF
