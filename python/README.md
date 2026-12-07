# Offline pipeline

The same shots rendered offline at 4K. Each script renders frames with NumPy and OpenCV and pipes raw RGB into FFmpeg (libx264). Requires Python 3, numpy, opencv-python, pillow and ffmpeg on the PATH.

- `make_shot.py`: corner-pins any image or video onto the tracked screen of a plate and renders the finished shot, with glow, soft edge, rounded corners and the clean settle.
  `python3 make_shot.py --plate plate_4k.mp4 --track track.json --content screen.mp4 --out shot.mp4`
- `build_terminal.py`: renders the terminal build from a layout file or a screenshot.
  `python3 build_terminal.py --screenshot view.png --out build.mp4`
- `export_plate.py`: turned the source footage and the smoothed screen track into the blue-screen plate and per-frame track. It depends on the original source clips and track files, so it is here for reference.

Note: `make_shot.py` and `export_plate.py` read the full track format (4K quads under `frames[].quad`). The browser tracks in `assets/` are a compact 1080 version.
