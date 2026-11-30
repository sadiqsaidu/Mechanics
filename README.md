# Truss solver

A compact rewrite of the 2D truss structure solver from the book
*Hardcore Programming for Mechanical Engineers* by Angel Sola Orbaiceta.
Same results, in four files and no dependencies.

```bash
python3 truss.py < examples/truss.txt
```

This writes `result.txt` (text report) and `result.svg` (diagram) to the current folder.
Options: `--scale`, `--disp-scale`, `--load-scale`, `--no-draw-original`.

| File | Contents |
|---|---|
| `geometry.py` | Point, Vector, Segment, affine transforms |
| `structure.py` | Parsing, model, stiffness-method solver |
| `output.py` | Text report and SVG diagram |
| `truss.py` | Command-line entry point |

## Web app

`web/` is an interactive frontend that runs the same Python files in the browser
with [Pyodide](https://pyodide.org). Edit the input, drag nodes, inspect bars, and
download the exact `result.txt` / `result.svg` the command line would write.

```bash
python3 -m http.server
```

Then open http://localhost:8000/web/. It needs to be served over HTTP, not opened
as a file. To publish it, enable GitHub Pages for the repository (Settings → Pages →
deploy from branch, root folder) and open the Pages address: the homepage links to the app.

| File | Contents |
|---|---|
| `web/index.html` | Page layout |
| `web/style.css` | Styles, light and dark |
| `web/app.js` | Drawing and interaction; no calculations |
| `web/bridge.py` | Calls the solver and returns results to the page |
