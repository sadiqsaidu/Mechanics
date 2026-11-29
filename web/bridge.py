# Glue between the web page and the solver. The page calls these two
# functions through Pyodide; all the engineering happens in structure.py.
import json
import re
from types import SimpleNamespace

from output import svg_diagram, text_report
from structure import parse_structure


def solve(text):
    """Parse and solve `text` (an input file). Returns JSON for the page."""
    try:
        structure = parse_structure(text.split("\n"))
    except KeyError as e:
        return error(f"Node {e.args[0]} isn't defined")
    except ValueError as e:
        return error(str(e), line_of(text, str(e)))
    except RuntimeError as e:
        line = int(re.search(r"line (\d+)", str(e)).group(1)) + 1
        return error("Add a nodes, loads or bars header before this line", line)

    if not structure.nodes:
        return error("Add a nodes section with at least one node")
    for bar in structure.bars:
        if bar.length == 0:
            return error(f"Bar {bar.id} has zero length")

    try:
        structure.solve()
    except (ValueError, ZeroDivisionError):
        # Cholesky hits sqrt(<0) or /0 when a node can move without resistance
        return error("The structure is unstable: a node can move freely. Add a bar or a support.")

    return json.dumps({
        "nodes": [node_data(structure, n) for n in structure.nodes],
        "bars": [bar_data(b) for b in structure.bars],
    })


def node_data(structure, node):
    load, reaction = node.net_load, structure.reaction(node)
    return {
        "id": node.id, "x": node.position.x, "y": node.position.y,
        "cx": node.dx_constrained, "cy": node.dy_constrained,
        "fx": load.u, "fy": load.v, "ux": node.disp.u, "uy": node.disp.v,
        "rx": reaction.u, "ry": reaction.v,
    }


def bar_data(bar):
    return {
        "id": bar.id, "a": bar.start.id, "b": bar.end.id,
        "A": bar.section, "E": bar.young, "length": bar.length,
        "elongation": bar.elongation, "strain": bar.strain,
        "stress": bar.stress, "force": bar.force,
    }


def export(text, scale=2, disp_scale=500, load_scale=0.02, no_draw_original=False):
    """The exact result.txt and result.svg the command line would write."""
    structure = parse_structure(text.split("\n"))
    structure.solve()
    args = SimpleNamespace(scale=scale, disp_scale=disp_scale,
                           load_scale=load_scale, no_draw_original=no_draw_original)
    return json.dumps({"txt": text_report(structure), "svg": svg_diagram(structure, args)})


def error(message, line=None):
    return json.dumps({"error": message, "line": line})


def line_of(text, message):
    # Parse errors end by quoting the offending line; find its line number
    for i, line in enumerate(text.split("\n")):
        if line.strip() and (message.endswith(line) or message.endswith(f'"{line}"')):
            return i + 1
    return None
