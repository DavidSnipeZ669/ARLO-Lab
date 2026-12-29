# ARLO screen player

Double-click MC-Autoplay.cmd, focus ARLO Trial 2912 A in Minecraft singleplayer and press F7. Keep that client at 2560 × 1387 with the original GUI scale, unlocked mouse and unobstructed window. The HUD cannot identify a save. F7 confirms the enrolled trial world. The player releases input on F8 or focus loss. MC-Stop.cmd latches a stop and MC-Resume.cmd clears it and starts another F7 enrollment. Do not use the old controller at the same time. No public stream starts.

Use MC-Autoplay.cmd --test for offline checks. MC-Classic.cmd preserves the prior finite controller and --loop mode. Keep autoplay/proof, player2/seed.pt, mc_shadow.pt, the executive, ledger and installed Python environment. MC-Autoplay.cmd --steps 20 --instruction "plant" runs a short supervised test. Leaving out --steps keeps the process running. F8 stops the player only. Ten observed deaths retire this world. A recognized death screen can trigger one verified respawn attempt per death below the cap. Unconfirmed screens block input. Death outside capture cannot be counted.

## Controls and monitoring

player2/status.json gives the latest heartbeat, decision time and local resources. A stopped or stale heartbeat is not evidence of live play. player2/results.jsonl records feedback and performance. player2/memory.json stores action values, cooldowns, goals and prior quest history. The local stream HUD and panel use the same heartbeat. The prior HUD and panel are in player2/stream-backup. The preview is a local render.

Optional player2/settings.json example

    {"instruction":"explore and harvest","ultimine":true,"pickup_step_ms":270}

The instruction is a preference over currently supported actions. Recognized terms include harvest, plant, craft, build and explore. Pickup step is the duration of a guarded crouch step (100–450 ms), not a claim about reach. A drop needs to persist across observations. No magnet is assumed. Tab opens inventory, period opens the questbook, K compresses a compatible stack and equals modifies attack. These are local bindings. Building is currently one placement per build request. Crafting is limited to recognized compression. There is no general recipe solver, combat system or automatic world replacement.

## Learning and recovery

MC-Dynamics.cmd 300 resumes 300 more bounded archive rounds at player2/work.pt. It never changes a live champion. The separate DOT motor trainer retains its own lock and checkpoint. The player periodically starts mc_rehearse.py --once, only one writer per learner. Set player2/TRAIN_STOP to stop new learning rounds and remove it to re-enable. The player retains the latest 12,000 new clips. Candidate creation stops at 128 snapshots to preserve weights. The candidate queue needs at least 12 new clips and headroom. Gameplay failures teach dynamics, verified gains alone are eligible for positive imitation. The archive motion labels describe screen changes, not completion.

The initial model is experimental. Check player2/learning.json and validation.json. A candidate must beat the incumbent on both replay sets before paired testing. Start matching trials with MC-Autoplay.cmd --steps 40 --pair NAME and add --candidate FILE.pt for the challenger. Repeat in comparable situations. Keep goal memories and starting resources in mind when interpreting matched trials. No automatic promotion on offline scores. python -B mc_release.py FILE.pt additionally requires matched gameplay evidence for two contexts with at least three runs per side. python -B mc_release.py rollback restores the previous verified pointer after a promotion. The player periodically reloads a changed validated pointer. The release checks are conservative and a live promotion has not been demonstrated.

The agent uses a learned motor model, four-step recurrent dynamics, a bounded set of input primitives and screen-based preconditions. It can still misclassify a view, waste time scanning, or fail to find a usable objective. Supervise before considering unattended use.
## Recovery update

The controller now pauses if the enrolled view is covered before, during or after a command. It releases held controls, drops interrupted evidence and checks three fresh views before replanning. Only the Outplayed window belonging to Overwolf covering the center of a foreground Minecraft window is minimized automatically. Add "minimize_outplayed": false to player2/settings.json to disable that behavior. Losing foreground, F8 or the stop file ends the session. Re-enroll with F7 after switching applications.

Challenger evaluation restores the archive trainer's atomic work checkpoint using a read handle that permits file replacement. It records source_step and source in player2/learning.json. Its actor starts from the incumbent. Replay selection holds out a separate gameplay run even when one session fills the recent window. Publication still requires independent gameplay testing. Run MC-Autoplay.cmd --test to test the controller offline.
