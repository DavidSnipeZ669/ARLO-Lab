# ARLO-Lab repository scope

This repository contains experimental world models, screen-only Minecraft control, trainers, evaluation and development utilities that are separate from the main ARLO/Nexus assistant. It is a source snapshot, not a complete runnable distribution or a model release. Keep the current Windows installation in its existing location; cloning this repository is not a substitute for that installation.

## Local prerequisites and artifacts

- Windows, Python 3.11 and the dependencies described in README.md, MC-README.md and PLAYER.md.
- Local datasets, NXR recordings, archive indexes, model checkpoints (including mc_shadow.pt and the player2 champion), generated state, evidence images and recordings, locks, logs, binaries, and configuration/credential files are intentionally excluded.
- Some existing launchers and source paths are installation-specific. The current test suite includes private gameplay evidence and local checkpoint fixtures; it cannot all run in a clean clone until portable, non-private fixtures and installation instructions are added.
- There are legacy/experimental sources alongside the current MC-Autoplay entry point. The primary current player is mc_player.py. Review the operating guide and safety guards before running anything that sends input or interacts with streaming services.

## Contributing source

The ignore file is deliberately deny-by-default. Explicitly review and add new source paths to the allowlist; never force-add live recordings, model files, private evidence or secret-bearing configuration. Data and model releases need a separate review and distribution process.