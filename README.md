# Our Birds

*Put your child's bird drawings on your bird station.*

Our Birds is a small home app for an [AvianVisitors](https://github.com/Twarner491/AvianVisitors) bird station. Take a photo of a crayon drawing and the app cuts it off the paper and uses it in the live collage, and on the e-ink frame, whenever that bird is heard.

<p>
<img src="docs/drawings.png" width="24%" alt="The drawings page, with three crayon birds">
<img src="docs/clearer.png" width="24%" alt="Sliders for contrast, thicker lines and stronger colour, with a preview of the e-ink frame">
<img src="docs/birds.png" width="24%" alt="Birds heard today, with recordings to play">
<img src="docs/frame-dark.png" width="24%" alt="Frame settings in dark mode">
</p>

*The crayon birds are samples made by code, and the detections are invented. The other bird pictures come from AvianVisitors.*

## What it does

- **Drawings:** photograph a drawing, put a box around the bird, and the paper is removed. The library picture is saved first and can always be put back.
- **Clearer on e-ink:** sliders for contrast, thicker lines and stronger colour, with a preview in the frame's six inks. The original drawing never changes.
- **Birds:** what was heard each day, with recordings to play.
- **Frame:** choose which birds it shows, how often it checks, and quiet hours. Ask for a redraw.
- **Mic:** listen live, see the sound level, and change how birds are named.
- **Health:** temperature, power, space left, and safe restart and shutdown for both Pis.

It works in a browser on phones and computers, in light and dark. On an iPhone, use Share, then Add to Home Screen.

## Before you start

This is a family project that has run in **one home**, so treat it as a starting point. It was built against AvianVisitors commit `3f513a2`, and it edits that project's picture and page files, so a later version may need changes here.

You need:

- A Raspberry Pi running [AvianVisitors](https://github.com/Twarner491/AvianVisitors) in `~/BirdNET-Pi`, set up and hearing birds.
- A login on that Pi with `sudo`.
- The AvianVisitors [e-ink frame](https://github.com/Twarner491/AvianVisitors/tree/avian-visitors/frame), if you want the Frame page. The rest works without it.

The volume controls expect a USB sound adapter that Linux calls `Device`, with controls named `Mic Capture Volume` and `Auto Gain Control`. Run `arecord -l` to see your adapter's name. If it's different, change `card` in `~/our-birds/data/config.json` and restart the app. The rest of the app doesn't depend on it.

## Install

On the mic Pi:

```bash
git clone https://github.com/jgaleach/our-birds-app.git
cd our-birds-app
./build.sh
bash out/install-our-birds.sh
```

It asks you to choose a password for the app, then for the frame's name and login. If you have no frame, let that step fail; everything else still works. Then open `http://birdnet.local:8095`, using your own Pi's name.

| To do this | Run |
|---|---|
| Set up the frame again | `bash out/install-our-birds.sh --frame` |
| Change the app password | `bash out/install-our-birds.sh --new-password` |
| Remove the app, keeping the drawings | `bash out/install-our-birds.sh --remove` |

To put library pictures back, do that in the app before removing it.

## Keep it at home

**Don't put this app on the internet.** The microphone can hear people talking. The app refuses visitors from outside your home network and needs a password, but it uses plain HTTP and isn't built to face the internet, so don't forward a port to it.

What it's allowed to do on your Pis:

- The installer adds one small helper that runs as root on each Pi. Each accepts only a fixed list of actions with checked values.
- The mic Pi reaches the frame with its own SSH key, which can run that helper and nothing else.
- Drawings, the password hash and the key stay in `~/our-birds/data` on the mic Pi. **Back that folder up privately**, and never add it to a repository.
- The app's pages load nothing from the internet.

## Changing it

```bash
test/run.sh          # main checks, about a minute
test/run.sh --all    # adds awkward photos, two people at once, and power cuts
test/run.sh --keep   # leaves a test copy running on port 8195 to look at
./deploy.sh          # test, then go live; ./deploy.sh --undo goes back
```

The tests need AvianVisitors on the same machine. They build a throwaway station in `.sim` and don't touch the live one. `CLAUDE.md` has the project's rules, for people as well as for AI tools.

Live sound and photo cropping haven't been tested automatically in Safari.

## Credits

Our Birds is an add-on. The hard parts belong to these projects:

- **[AvianVisitors](https://github.com/Twarner491/AvianVisitors)** by Twarner491: the live collage, bird illustrations and e-ink frame. This app's look, including its colours, type and controls, is adapted from the AvianVisitors page, and the e-ink preview uses its ink colours. The bird illustrations in the screenshots are theirs.
- **[BirdNET-Pi](https://github.com/mcguirepr89/BirdNET-Pi)** by Patrick McGuire, and **[Nachtzuster's version](https://github.com/Nachtzuster/BirdNET-Pi)**, which AvianVisitors builds on: the listening station itself.
- **[BirdNET](https://birdnet.cornell.edu/)** by the K. Lisa Yang Center for Conservation Bioacoustics at the Cornell Lab of Ornithology, and Chemnitz University of Technology: recognising birds by their sound.

None of them made or endorse this app. It was written with the help of Claude Code.

## Licence

[CC BY-NC-SA 4.0](LICENSE), the same as AvianVisitors and BirdNET-Pi. You can share and adapt it with credit, not for commercial use, and under the same licence.

What was adapted from AvianVisitors: its colour, type and control styles, with larger text and buttons (`static/app.css`), and its six ink colours (`app/drawing.py`).
