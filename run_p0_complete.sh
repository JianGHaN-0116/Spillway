#!/bin/bash
cd ~/dasfaa
source venv/bin/activate

scenarios=("E4_lowcost" "E5_highcost" "E6_slow" "E7_repeat" "E10_adaptive")
seeds=(100 200 300)

echo "Starting P0 experiments at $(date)"

for scenario in "${scenarios[@]}"; do
  for seed in "${seeds[@]}"; do
    echo "Running $scenario seed $seed..."
    python experiments/run_experiment.py --scenario $scenario --method proposed --seed $seed --duration 90 > "logs/${scenario}_${seed}.log" 2>&1
    echo "Completed $scenario seed $seed at $(date)"
  done
done

echo "All P0 experiments completed at $(date)!"
python -c "import pandas as pd; df = pd.read_csv('results/summary.csv'); print(f'\nTotal runs: {len(df)}'); exp_counts = df.groupby(['scenario', 'config']).size(); print(f'Mean repetitions: {exp_counts.mean():.2f}'); print(f'Median repetitions: {exp_counts.median():.0f}')"
