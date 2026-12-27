# Our Birds

A private family app that controls an AvianVisitors / BirdNET-Pi garden microphone and an e-ink bird frame, and swaps library bird pictures for a child's drawings. Written for non-technical adults on Macs and iPhones.

## Where things are
- This folder is the **source**. The live app is `~/our-birds` on the mic Pi (service `our-birds`, port 8095). **Never edit the live folder by hand.** Change the source, test, then deploy.
- `~/our-birds/data` holds the drawings, saved library originals, password hash and the frame's SSH key. Never print, copy into this project, commit or delete anything in it.
- `app/app.py` server and all logic (Python standard library, plus numpy). `app/drawing.py` photo to cut-out, and the per-drawing look for the frame (numpy, scipy, Pillow). `static/` the screens (plain HTML, CSS and JS, no build step, no outside downloads).
- `helpers/birdapp-root` runs as root on the mic Pi. `helpers/birdframe-control` runs as root on the frame Pi, reached by an SSH key that can run nothing else. `helpers/frame-setup.sh` installs it.
- The bird station's own code is `~/BirdNET-Pi`. Read it freely; only change it if asked.

## Workflow
1. Make the change. Add or update a check in `test/basics.py` for new behaviour.
2. `test/run.sh` (about a minute). It builds a throwaway station in `.sim` on port 8195. Use `test/run.sh --all` after touching drawings, installs or start-up. `test/run.sh --keep` leaves it running to look at.
3. Commit with a plain message.
4. Ask before `./deploy.sh`. It tests, goes live, and rolls back by itself if the app doesn't start. `./deploy.sh --undo` returns to the previous live version.
5. If `helpers/` changed, deploy.sh refuses. Run `./build.sh` and ask the owner to run `bash out/install-our-birds.sh` in their own terminal, because it asks for passwords.

## Rules that must hold
- Home network only. No cloud services, analytics, accounts, or files fetched from the internet by the page. The microphone can hear people talking.
- Every address except the sign-in page needs a session. Every POST needs the `X-Our-Birds` header.
- Root helpers accept a fixed list of actions with checked values. Never pass free text to a shell. Adding an action needs a test that bad input is refused.
- The library picture is saved before the first swap, is never overwritten, and can always be put back exactly.
- Picture changes go through `install_art`, which keeps an undo copy so a power cut can't break the collage. Write into the station's page files in place, to keep their owner and permissions.
- Tests must only touch `.sim`. `test/env.sh` points the station's art lock and revision marker there; without that, tests would mark the live library as broken.
- Never redraw or "improve" a drawing by default. Only the paper is removed. The one exception is the look set per drawing (contrast, lines, colour) so it shows on the e-ink frame. It is made fresh from the kept drawing, which never changes, and all sliders at 0 gives back exactly the kept drawing.
- Never commit anyone's real drawings, photos, addresses or names. The sample birds are made by `test/make_samples.py`.

## Writing in the app
Plain British English for a busy parent: short, no jargon, say what happened and what to do next.

## Look of the app
It mirrors the AvianVisitors page (`~/BirdNET-Pi/avian/frontend/styles.css`): warm paper and brown-black ink, serif capitals for titles, typewriter type for labels, recessed tracks with raised pills, light and dark. Use the colours and type at the top of `static/app.css`, not new ones. Keep small text at 10px or more and buttons thumb-sized. In dark mode the drawings keep a pale backing, or black crayon can't be seen.

## Known gaps
Live sound and the crop screen have not been tested in Safari by an automated test, so try changes there on an iPhone.
