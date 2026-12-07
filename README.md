# Vantage renderer

Browser renderers for two camera push-ins made for the Metaplex Vantage launch. The camera pushes into a computer screen and ends on the screen content full frame. The pages render the shot live, let you change what drives it, and export it as an MP4.

**Live pages**
- Push-in renderer: https://giordanonate.github.io/vantage-renderer/
- Terminal build (the screen content on its own): https://giordanonate.github.io/vantage-renderer/blocks.html

## What it renders

Two 6.2 second, 50fps shots:

- **Sky**: a desktop on a mountain ledge above the clouds.
- **Space**: a laptop floating above the earth. The display's rounded corners straighten to square as the screen fills the frame.

The screen content is a trading terminal assembling itself. Seven UI blocks fall in one at a time with eased motion and motion blur, then the 14 nav items fade on left to right.

## What drives it

| Input | File | Controls |
|---|---|---|
| Screen track | `assets/sky/track.json`, `assets/space/track.json` | Per frame: the screen's four corners in the plate, the display corner radius, the clean settle at the end of the push, and which moment of the content to show |
| Plate | `assets/*/plate.mp4` | The camera move with a blue screen, 1920x1080 at 50fps |
| Layout | `assets/layout.json` | Each block's position, width and crop height, plus the nav items |
| Build parameters | page controls | Drop order, stagger, fall time, easing, motion blur samples, frame rate |
| Screen look | page controls | Glow, edge softness, glare and falloff, grain |

Every frame is a pure function of the frame number and these inputs, so scrubbing, playback and export give the same frames. You can also load your own image or video as the screen content.

## How it works

- `src/terminal.js` renders the screen content on a 2D canvas. Each block's offset comes from an ease-out curve over its fall time. Motion blur averages nine sub-frame positions, accumulated additively on an offscreen canvas.
- `src/composite.js` is a WebGL2 shader that corner-pins the content onto the tracked screen. Per pixel it applies an inverse homography into content space, a rounded-rect mask with separate top and bottom radii, a soft edge, glare and falloff, grain, and a glow past the screen edge. It also blends to a clean frame of the UI as the push lands.
- `src/app.js` uses the plate video as the clock (`requestVideoFrameCallback`). Each output frame draws the content for that frame's time, then composites it.

## How it exports

`src/export.js` steps the plate one frame at a time. For each frame it seeks, waits for that exact frame to be presented, renders the content, and composites. Then it passes the canvas to a WebCodecs `VideoEncoder` (H.264) with exact timestamps, muxed to MP4 with [mp4-muxer](https://github.com/Vanilagy/mp4-muxer) (vendored, MIT). Browsers without WebCodecs fall back to `MediaRecorder` (WebM).

The `python/` folder has the offline pipeline used for the delivered 4K masters. NumPy and OpenCV render each frame and pipe raw RGB into FFmpeg (libx264):

- `make_shot.py`: puts any image or video onto the tracked screen and renders the shot.
- `build_terminal.py`: renders the terminal build from a layout or straight from a screenshot.
- `export_plate.py`: produced the plates and tracks from the source footage and the smoothed corner track. It is included for reference and expects the original source clips.

## Run locally

Any static server that supports range requests, so the plate video can seek:

```
npx http-server -p 8080
```

Then open http://localhost:8080.

## Credits

Design, direction and motion: Nathan Giordano, [LightWork](https://lightwork.art). Code written with Claude (Anthropic) under that direction. Vantage UI and footage made for Metaplex.
