---
name: update-bird-image
description: Create or regenerate one bird's 64x64 e-ink sprite (assets/birds/<name>.png) for the birdpi frame, with Gemini or from a photo the user supplies, then PR, merge and deploy it. Use when the user says things like "generate art for this bird", "regenerate the <bird> image with this photo", "update the <bird> sprite", or sends a photo of the frame showing the blocky placeholder bird.
---

# Update a bird sprite from a reference photo

Sprites are 64x64 RGBA PNGs in `assets/birds/<name>.png` (name = lowercase, underscores, e.g. `american_woodcock`), bird facing **left**. The pipeline lives in `scripts/rerender_birds/` (read its README for the background); this skill is the single-bird fast path.

## Pick a route

- **Gemini** (below): the user asks for it, or the bird has no sprite yet, or there is no photo of the bird itself. A photo of the *frame* showing the blocky placeholder bird (`_default.png`) is a request for new art: read the species name off the screen, it is not a reference photo.
- **Pixelize / Pixellab** (the numbered steps after it): the user supplied a clean photo of the bird and did not ask for Gemini.

## Gemini route

1. **Where to run.** It needs `GEMINI_API_KEY` in the environment or in the git-ignored `<repo>/.env`, and network access to iNaturalist and the Gemini API. Cloud containers may lack either; then run it on the user's Mac. If the key is in neither place, check project memory or ask the user where it is, and load it for this one process only. Never print the key, pass it on a command line, or commit it.
2. **Set up** in a scratch dir outside the repo: `python3 -m venv v && ./v/bin/pip install -q pillow numpy scipy requests`. Work files go to `./work`.
3. **Reference photo.** Use the user's photo of the bird, or `python <repo>/scripts/rerender_birds/gemini.py photos <name>`, then look at `sheet.jpg` and pick a sharp adult side profile with bill, tail and feet visible. Its credit is in `sources.txt`.
4. **Draw.** `gemini.py draw <name> <photo> --style <two or three existing sprites of similar build> --hint "<field marks>"` makes 4 takes. Look at `compare.png`. Check the field marks, one bird facing left, thin bill and legs intact, no magenta fringe, no holes. Fix pose or plumage by drawing again with a better `--hint`; `gemini.py shrink <name>` redoes the reduction without an API call (it keeps the drawn pixels one to one when they sit on a grid, otherwise it box-shrinks; then `--cover 0.3` keeps thinner parts). The magenta backdrop removal can eat vivid purple plumage.
5. **Install.** `gemini.py install <name> --take <n>` writes the sprite and adds it to `SPECIES_LIST.txt`. The filename must match `species_to_filename()` in `src/bird_listener/display/common.py`.
6. Continue with **Verify** and **PR** below (credit the photo in the PR body).

## Photo routes

1. **Identify the target.** Confirm `assets/birds/<name>.png` exists (`ls assets/birds | grep <word>`). Find the photo path (an attached image is saved under `~/.claude/uploads/...`; the path is given in the conversation). Look at the photo: note whether the bird faces left or right (`flip=1` if it faces right).

2. **Set up a scratch env** (once per session, in the scratchpad dir, never in the repo):
   ```
   python3 -m venv v && ./v/bin/pip install -q pillow numpy scipy scikit-image pixellab requests
   ```
   `PIXELLAB_SECRET` must be in `<repo>/.env` (git-ignored; never print it). Each generation costs about $0.01. If the key is missing, ask the user.

3. **Cut out the bird** (run from a scratch dir; `work/` is created relative to the cwd):
   ```
   mkdir -p work && cd work
   ../v/bin/python -W ignore <repo>/scripts/rerender_birds/from_photo.py <name> <photo>
   ```
   This writes `work/work/cutouts/<name>/c1.png` (set `BIRD_WORK` to avoid the nested `work/work`). Read the cutout image and check it is a clean whole-bird silhouette. For busy backgrounds add `--rembg`, or raise/lower `--tol`.

4. **Write `picks.py`** (only needed for the AI route in step 6) in the same scratch dir: `PICKS = {"<name>": (1, <flip>)}`. Add `FRONT`/`VERTICAL`/`FLYING` sets only if the pose is not a side profile.

5. **Pixelize (default).** Deterministic, nothing hallucinated; keeps thin bills, long legs and the real plumage pattern:
   ```
   ../v/bin/python -W ignore <repo>/scripts/rerender_birds/pixelize.py <name> --idx 1 --flip <0|1>
   ```
   Preview is written to `work/<name>_pixelized.png`; tune `--sat` (1.25), `--contrast` (1.2), `--colors` (16), `--fit` (62), `--erode` (3) and show the user an upscaled (6x NEAREST) sheet next to the current sprite. Add `--install` to write `assets/birds/<name>.png`. Do not auto-pick; let the user choose the variant.

6. **AI alternative (only if the user wants hand-drawn look, ~$0.01/call).** `run_gen.py --picks picks.py --seeds 1,2,3,4` (add `--retry --seeds 5,6,7,8` for twigs/extras), review a contact sheet of the seeds, then `install.py choice.txt picks.py`. Bitforge drops 1-2px features: the 2026-11 woodcock attempt (8 seeds) lost the bill every time, which is why pixelize is the default.

7. **Verify** the file is 64x64 RGBA and, if tests reference sprites, run `python -m pytest -q`. View the final PNG upscaled.

8. **PR.** Branch off the up-to-date default branch (`git fetch origin && git switch -c update-<name>-sprite origin/main`), commit only `assets/birds/<name>.png` (plus pipeline changes if any) with a short message, push, and open a PR with `gh pr create`. In the body, include before/after description and the reference photo source. Only open the PR when the user has asked.

## Deploying to the frame (only if asked)

`birdpi` is an SSH alias on the user's Mac, so run this there, after the PR is merged:

1. `ssh birdpi 'cd ~/birdpi/bird && git status -sb && git log --oneline -1'`. Stop if tracked files are modified. `views.toml` is untracked on purpose: leave it, and the service's drop-in config, alone.
2. `ssh birdpi 'cd ~/birdpi/bird && git pull --ff-only && sudo systemctl restart bird-listener'`. An e-ink redraw takes about 50 s; leave at least 3 minutes between restarts.
3. Check `systemctl is-active bird-listener` and `journalctl -u bird-listener -n 40 --no-pager` for errors, and that the sprite file is there.
