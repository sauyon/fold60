"""Read the KiCad board data used by verification and preview, without pcbnew."""
import math
import re
from pathlib import Path

from shapely.geometry import Polygon


class Expression(list):
    """A tag followed by atoms and nested expressions."""

    def children(self, tag):
        return (item for item in self if isinstance(item, Expression) and item[0] == tag)

    def child(self, tag):
        item = next(self.children(tag), None)
        if item is None:
            raise ValueError(f"Missing ({tag} ...) in ({self[0]} ...)")
        return item

    def value(self, tag, default=None):
        item = next(self.children(tag), None)
        if item is None:
            return default
        if len(item) < 2:
            raise ValueError(f"({tag}) in ({self[0]} ...) has no value")
        return item[1]


# The lone quote alternative catches unterminated strings, including a final backslash.
TOKEN = re.compile(r'"(?:[^"\\]|\\.)*"|[()"]|[^\s()"]+')


def parse_sexp(text):
    """Require exactly one balanced expression. Quotes may contain delimiters."""
    roots = []
    stack = [roots]
    for match in TOKEN.finditer(text):
        token = match.group()
        if token == "(":
            node = Expression()
            stack[-1].append(node)
            stack.append(node)
        elif token == ")":
            if len(stack) == 1 or not stack[-1]:
                raise ValueError(f"Unexpected ')' at offset {match.start()}")
            stack.pop()
        elif token == '"':
            raise ValueError(f"Unterminated quoted string at offset {match.start()}")
        elif token.startswith('"'):
            stack[-1].append(re.sub(r'\\(["\\])', r'\1', token[1:-1]))
        else:
            stack[-1].append(token)
    if len(stack) != 1 or len(roots) != 1 or not isinstance(roots[0], Expression):
        raise ValueError("Expected one complete, balanced S-expression")
    return roots[0]


def read_board(path):
    board = parse_sexp(Path(path).read_text(encoding="utf-8"))
    if board[0] != "kicad_pcb":
        raise ValueError(f"Expected a KiCad PCB in {path}")
    return board


def xy(node):
    return float(node[1]), float(node[2])


def at(node):
    pos = node.child("at")
    return *xy(pos), float(pos[3]) if len(pos) > 3 else 0.0


def edge_cuts(board):
    """Yield line/arc control points in Y-up coordinates, preserving file order per type."""
    for tag, fields in (("gr_line", ("start", "end")), ("gr_arc", ("start", "mid", "end"))):
        for edge in board.children(tag):
            if edge.value("layer") == "Edge.Cuts":
                yield [(x, -y) for x, y in (xy(edge.child(field)) for field in fields)]


def footprints(board):
    for fp in board.children("footprint"):
        props = {p[1]: p[2] for p in fp.children("property")}
        fx, fy, rot = at(fp)
        rad = math.radians(rot)
        cos_r, sin_r = math.cos(rad), math.sin(rad)
        pads = []
        for pad in fp.children("pad"):
            lx, ly, angle = at(pad)
            gx = fx + lx * cos_r + ly * sin_r
            gy = fy - lx * sin_r + ly * cos_r
            net = next(pad.children("net"), None)
            margin = pad.value("solder_mask_margin")
            drill = pad.value("drill", 0)
            pads.append({
                "num": pad[1], "type": pad[2], "shape": pad[3],
                "lx": lx, "ly": ly, "gx": gx, "gy": gy, "ex": gx, "ey": -gy,
                "prot": angle, "size": xy(pad.child("size")),
                "net": net[-1] if net else "", "layers": pad.child("layers")[1:],
                "drill": float(pad.child("drill")[2] if drill == "oval" else drill),
                "mask_margin": float(margin) if margin is not None else None,
            })
        attr = next(fp.children("attr"), [])
        graphics = [item for item in fp if isinstance(item, Expression) and item[0].startswith("fp_")]
        yield {
            "name": fp[1], "ref": props["Reference"], "val": props["Value"],
            "x": fx, "y": fy, "ex": fx, "ey": -fy, "rot": rot, "layer": fp.value("layer"),
            "excluded": "exclude_from_bom" in attr or "exclude_from_pos_files" in attr,
            "pads": pads,
            "fp_edge_cuts": sum(g.value("layer") == "Edge.Cuts" for g in graphics),
            "f_silks_items": sum(g.value("layer") == "F.SilkS" and g[0] != "fp_text" for g in graphics),
        }


def gerber_component_flash_bboxes(txt, ref):
    """Parse raw RS-274X and return [(cx, cy, w, h)] bounding boxes of every D03 flash tagged %TO.C,<ref>*% (mask/paste) or %TO.P,<ref>,<pin>*% (copper).

    Supports C / R / O standard apertures and KiCad's RoundRect macro (radius + 4 corner points + rotation).
    Coordinates are Gerber (+Y up) mm, i.e. Ergogen coords.
    """
    fm = re.search(r"%FSLAX(\d)(\d)Y(\d)(\d)\*%", txt)
    if not fm or fm.group(2) != fm.group(4) or "%MOMM*%" not in txt:
        raise ValueError(f"{ref}: expected absolute millimeter Gerber with matching X/Y precision")
    scale = 10 ** int(fm.group(2))
    apertures = {}
    for m in re.finditer(r"%ADD(\d+)([A-Za-z_]+),([^*]*)\*%", txt):
        num, shape, params = int(m.group(1)), m.group(2), [float(v) for v in m.group(3).split("X") if v]
        if shape == "C":
            apertures[num] = (params[0], params[0])
        elif shape in ("R", "O"):
            apertures[num] = (params[0], params[1])
        elif shape == "RoundRect":
            r, pts = params[0], params[1:9]
            xs, ys = pts[0::2], pts[1::2]
            apertures[num] = (max(xs) - min(xs) + 2 * r, max(ys) - min(ys) + 2 * r)
    flashes = []
    cur_ap, cur_ref, gx, gy = None, None, 0.0, 0.0
    for line in txt.splitlines():
        m_to = re.match(r"%TO\.[CP],([^,*]+)", line)
        if m_to:
            cur_ref = m_to.group(1)
            continue
        if line.startswith("%TD"):
            cur_ref = None
            continue
        m_d = re.fullmatch(r"D(\d{2,})\*", line)
        if m_d:
            cur_ap = int(m_d.group(1))
            continue
        m_xy = re.match(r"(?:X(-?\d+))?(?:Y(-?\d+))?D0([123])\*", line)
        if m_xy:
            gx = int(m_xy.group(1)) / scale if m_xy.group(1) else gx
            gy = int(m_xy.group(2)) / scale if m_xy.group(2) else gy
            if m_xy.group(3) == "3" and cur_ref == ref:
                if cur_ap not in apertures:
                    raise ValueError(f"Unsupported aperture D{cur_ap} on {ref} flash at ({gx}, {gy})")
                w, h = apertures[cur_ap]
                flashes.append((gx, gy, w, h))
    return flashes


def parse_kicad_pcb(path):
    board = read_board(path)
    setup = board.child("setup")
    origin = next(setup.children("aux_axis_origin"), None)
    net_names = {n[1]: n[2] for n in board.children("net")}

    def net_name(item):
        net = item.value("net", "")
        return net_names.get(net, net)

    segments = []
    for segment in board.children("segment"):
        x1, y1 = xy(segment.child("start"))
        x2, y2 = xy(segment.child("end"))
        segments.append({
            "x1": x1, "y1": -y1, "x2": x2, "y2": -y2,
            "width": float(segment.value("width")), "layer": segment.value("layer"),
            "net": net_name(segment),
        })

    vias = []
    for via in board.children("via"):
        x, y = xy(via.child("at"))
        layers = via.child("layers")[1:]
        tent = next(via.children("tenting"), None) or setup.child("tenting")
        tented = all(tent.value(side) == "yes" or side in tent for side in ("front", "back"))
        vias.append({
            "kx": x, "ky": y, "ex": x, "ey": -y,
            "size": float(via.value("size")), "drill": float(via.value("drill")),
            "layers": layers, "net": net_name(via),
            "tented": tented and not any("Mask" in layer for layer in layers),
        })

    zones = list(board.children("zone"))
    pours = [z for z in zones if not any(z.children("keepout"))]
    filled = []
    for zone in pours:
        for fill in zone.children("filled_polygon"):
            pts = [xy(point) for point in fill.child("pts").children("xy")]
            poly = Polygon([(x, -y) for x, y in pts])
            if not poly.is_valid:
                poly = poly.buffer(0)
            if not poly.is_empty:
                filled.append((fill.value("layer"), zone.value("net_name", net_name(zone)), poly))

    texts = []
    for text in board.children("gr_text"):
        x, y, angle = at(text)
        font = text.child("effects").child("font")
        sx, sy = xy(font.child("size"))
        texts.append({
            "text": text[1], "x": x, "y": y, "rot": angle, "layer": text.value("layer"),
            "sx": sx, "sy": sy, "thickness": float(font.value("thickness", 0.15)),
        })

    return {
        "thickness": float(board.child("general").value("thickness")),
        "pad_to_mask": float(setup.value("pad_to_mask_clearance", 0)),
        "plot_origin": xy(origin) if origin else (0.0, 0.0),
        "segments": segments, "vias": [(v["ex"], v["ey"]) for v in vias], "vias_full": vias,
        "zones": len(zones), "keepout_zones": len(zones) - len(pours),
        "fcu_pours": sum(z.value("layer") == "F.Cu" for z in pours),
        "bcu_pours": sum(z.value("layer") == "B.Cu" for z in pours),
        "filled_pours": filled, "fps": list(footprints(board)), "gr_texts": texts,
    }
