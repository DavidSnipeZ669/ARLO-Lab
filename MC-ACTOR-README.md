# ARLO learned motor policy prototype

Extract these files into `F:\ARLO-Lab`. Double-click `MC-Actor-Train.cmd`. It first runs a short real-data smoke test (3 indexed training recordings, up to 3 held-out recordings, causal forward/backward and model roundtrip), then starts resumable training on one CPU thread at low priority. Ctrl+C requests a clean checkpoint at the next file boundary; launch again to resume. No new framework installation is needed.

**What it does:** trains a separate CNN/GRU motor imitation model on real synchronised NXR frames and keyboard/mouse actions, reusing the frozen encoder from the immutable active Minecraft predictor. Extra keys (Tab, K, =/VK 187) are learned only when the NXR header records them. Absent key labels are masked. It never re-indexes or writes recordings, the world-model archive, or the autoplay champion pointer. It waits for CPU/RAM headroom and stops if disk reserves are lost.

**Files created:** `mc_actor_work.pt` (resumable training state), `mc_actor_results.json` (development held-out validation), and `mc_actor_offline_best.pt` (only if the candidate beats conservative baseline gates). The offline best is not automatically loaded by autoplay. The original held-out manifest is narrow; validation does not prove generalization. Active mouse error and key F1 are reported to avoid claiming skill from mostly idle recordings.

**Limitations:** This is behavior imitation, not goal-conditioned policy learning or an autonomous quest planner. It sends no input. The existing `MC-Autoplay.cmd --loop` still uses scripted quest handlers and stops when it cannot find a supported objective. Do not claim the actor makes that player continuously improve until live policy integration, matched gameplay trials, and champion/challenger promotion are independently verified.

The package syntax and decoder alignment/missing-label/timestamp checks were validated in an isolated environment. Full neural training and checkpoint restoration must pass the built-in real-data smoke test on the existing Windows PC.
