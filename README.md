# ARLO-WM-Tiny

Standalone Windows prototype. Use PowerShell from F:\ARLO-Lab with the installed Python 3.11 and PyTorch 2.4.1+cpu. No external services or downloads. The current model is ready to run.

```powershell
Set-Location F:\ARLO-Lab
python -B play.py --auto --exit-on-win
python -B play.py
python -B tiny.py verify
python -B tiny.py evaluate
```

In the window, press 0–3 to choose a displayed outcome, Space for one planned step, A to toggle automatic play, R to reset or N for the next seed. Red is the rover, blue indicates a wall, green is the goal, yellow confirms contact. The first command closes automatically after completion. demo.png and demo.json capture a five-step example.

For a fresh training run use an unused output directory. The script refuses to replace an existing tiny.pt. The tested repeat directory already contains the second run.

```powershell
python -B tiny.py train --out next
python -B tiny.py verify --out next
python -B tiny.py evaluate --out next
```

## Scope and evidence

sandbox.py generates connected tasks on 9 by 9 mazes with 36 by 36 RGB observations. Training uses 450 seeded random episodes from seeds 1000–1449. experience.npz contains frames, action IDs, simulator events and seeds. Action -1 is padding. tiny.py initializes a 7001-parameter CNN/GRU from scratch, trains on movement inferred from successive red pixels and saves optimizer state, weights and reference logits. The model downsamples tiles, crops around the rover, and predicts displacement conditioned on the action and recurrent state. Static channels are copied. Reward and terminal status are derived from the predicted contact or lack of motion using known sandbox rules. They are not independently learned. This is a deterministic, fully observed toy environment with known colors and grid structure.

evaluate.py uses 120 unseen episodes starting at seed 50000. One-step scoring uses observed history. Five-step windows restart from one frame and feed back predictions without future images. Windows overlap. Persistence freezes the rover, shuffled permutes valid action IDs, and free_space applies known directions ignoring walls. RGB error follows from the two changed red pixels per incorrect tile prediction in the downsampled grid. Confidence is maximum softmax probability with ten-bin calibration error. In-domain accuracy does not establish confidence under changed physics.

For 60 additional matched seeds starting at 90000, the planner batches hypothetical rover locations and all four actions through the model, then searches the resulting graph. It replans on unexpected observations. The shuffled planner uses a cyclic action reassignment. Only selected actions reach the simulator. A win needs visible color overlap, terminal status and the positive simulator reward within 24 actions. See evaluation.json, learned.json, random.json and shuffled.json. criteria.txt records the pre-evaluation thresholds. Checkpoint verification reloads the weights in a new process and compares logits and file digest. No production integration or GPU backend is used.
