# ARLO Project Infinity singleplayer trial

Run these from F:\ARLO-Lab in PowerShell. The demo uses the 2560 × 1387 client and GUI scale seen in the trial, the period questbook binding and the expanded Project Infinity 0.1 sidebar. Keep the reference screenshots in autoplay\proof. Start in the intended disposable world with the HUD visible or from its open questbook map. The controller cannot identify saves from a HUD. Always use the same unique --world label for a given save. Default is "ARLO Trial 2912 A".

    .\MC-Autoplay.cmd --test
    .\MC-Autoplay.cmd --list
    .\MC-Autoplay.cmd --world "ARLO Trial 2912 A"
    .\MC-Autoplay.cmd --chapters
    .\MC-Autoplay.cmd --chapters "AE2|RS|The Beginning"
    .\MC-Autoplay.cmd --chapters tour
    .\MC-Autoplay.cmd --chapters begin

Choose one live command, focus Minecraft and press F7 within 60 seconds. F8 stops at the next guard check. For a persistent stop create autoplay\STOP. Remove that file only when ready to arm again. Loss of foreground or a conflicting controller aborts. Close any quest detail first. The cap blocks control at ten detected deaths per label. Only deaths observed while running can be counted. No respawn, world deletion or automatic replacement.

Default runs the bounded Welcome sequence, pins the panel and selects The Beginning. Bare --chapters verifies the pin. Tour checks each chapter and returns to The Beginning. Begin inspects the first quest. A visible chapter is not a completed quest. Unrecognized layouts stop the run. No autonomous travel or building is enabled. The selector uses held-out motion forecasts for hotbar choice. Quest controls use screen matches, OCR and explicit actions. Evidence lives under autoplay\proof, autoplay\ledger and autoplay\chapter-goal.json.

## Models and recovery

Archive training owns mc_shadow.pt. Autoplay uses a digest-checked local copy named by autoplay\active.json. With autoplay stopped, run one of the following.

    python -B mc_promote.py evaluate
    python -B mc_promote.py promote
    python -B mc_promote.py rollback

Evaluation trains a separate candidate on recent eligible clips and scores held-out archive windows. Promote trains and tests a fresh candidate and changes the pointer only on a pass. Rollback requires a previous promotion. These commands leave the archive alone. Held-out archive scores do not establish progress in a new pack.

Deployment manifests and backups are in autoplay\rollback. To undo a batch, first stop its consumers cleanly, including a save-and-stop for the language trainer before reversing trainer. Run python -B autoplay/deploy.py BATCH --undo with trainer, desktop, sensors or executive. Reverse executive last if retiring autoplay. Changed destination hashes block restoration. Do not replace a checkpoint with the backup during a code rollback.

