"""Мини-генератор BPMN: одна модель -> файл .bpmn (BPMN 2.0 XML с разметкой DI)
и картинка .svg. Файл .bpmn открывается в bpmn.io и Camunda Modeler.

Координаты элементов задаются центрами, потоки — списком точек излома.
"""

from xml.sax.saxutils import escape

TASK_W, TASK_H = 124, 62
GW = 46                 # размер ромба шлюза
R = 17                  # радиус события
FONT = 12
LANE_LABEL = 30         # ширина полосы с названием пула/дорожки


class Diagram:
    def __init__(self, name: str, process_id: str):
        self.name = name
        self.process_id = process_id
        self.pools = []        # {id, name, x, y, w, h, collapsed}
        self.lanes = []        # {id, name, x, y, w, h}
        self.nodes = {}        # id -> dict
        self.flows = []        # sequence flows
        self.messages = []     # message flows
        self.annotations = []

    # ------------------------------------------------------------ элементы
    def pool(self, pid, name, x, y, w, h, collapsed=False):
        self.pools.append(dict(id=pid, name=name, x=x, y=y, w=w, h=h, collapsed=collapsed))

    def lane(self, lid, name, x, y, w, h):
        self.lanes.append(dict(id=lid, name=name, x=x, y=y, w=w, h=h))

    def _add(self, nid, kind, name, cx, cy, w, h, lane=None, **extra):
        self.nodes[nid] = dict(id=nid, kind=kind, name=name, cx=cx, cy=cy, w=w, h=h,
                               lane=lane, **extra)

    def task(self, nid, name, cx, cy, lane, ttype="task", w=TASK_W, h=TASK_H):
        self._add(nid, "task", name, cx, cy, w, h, lane, ttype=ttype)

    def gateway(self, nid, name, cx, cy, lane, gtype="exclusive", label=None):
        self._add(nid, "gateway", name, cx, cy, GW, GW, lane, gtype=gtype,
                  label=label or (0, -GW / 2 - 8, "middle"))

    def event(self, nid, name, cx, cy, lane, etype="start", trigger=None, label=None,
              attached_to=None, interrupting=True):
        """etype: start | end | intermediate | boundary; trigger: None | message | timer"""
        self._add(nid, "event", name, cx, cy, 2 * R, 2 * R, lane, etype=etype, trigger=trigger,
                  label=label or (0, R + 14, "middle"), attached_to=attached_to,
                  interrupting=interrupting)

    def flow(self, src, dst, points, name="", label=None, default=False):
        self.flows.append(dict(id=f"Flow_{len(self.flows) + 1}", src=src, dst=dst,
                               points=points, name=name, label=label, default=default))

    def message(self, src, dst, points, name="", label=None):
        self.messages.append(dict(id=f"Msg_{len(self.messages) + 1}", src=src, dst=dst,
                                  points=points, name=name, label=label))

    def note(self, text, x, y, w=150):
        self.annotations.append(dict(id=f"Note_{len(self.annotations) + 1}", text=text, x=x, y=y, w=w))

    # опорные точки на границах элементов
    def L(self, n): e = self.nodes[n]; return (e["cx"] - e["w"] / 2, e["cy"])
    def Rt(self, n): e = self.nodes[n]; return (e["cx"] + e["w"] / 2, e["cy"])
    def T(self, n): e = self.nodes[n]; return (e["cx"], e["cy"] - e["h"] / 2)
    def B(self, n): e = self.nodes[n]; return (e["cx"], e["cy"] + e["h"] / 2)

    # ------------------------------------------------------------ BPMN XML
    def to_bpmn(self) -> str:
        pid = self.process_id
        main_pool = next(p for p in self.pools if not p["collapsed"])
        out = ['<?xml version="1.0" encoding="UTF-8"?>',
               '<bpmn:definitions xmlns:bpmn="http://www.omg.org/spec/BPMN/20100524/MODEL" '
               'xmlns:bpmndi="http://www.omg.org/spec/BPMN/20100524/DI" '
               'xmlns:dc="http://www.omg.org/spec/DD/20100524/DC" '
               'xmlns:di="http://www.omg.org/spec/DD/20100524/DI" '
               f'id="Defs_{pid}" targetNamespace="http://bpmn.io/schema/bpmn">',
               '  <bpmn:collaboration id="Collab_1">']
        for p in self.pools:
            ref = f' processRef="{pid}"' if not p["collapsed"] else ""
            out.append(f'    <bpmn:participant id="{p["id"]}" name="{escape(p["name"])}"{ref} />')
        for m in self.messages:
            out.append(f'    <bpmn:messageFlow id="{m["id"]}" name="{escape(m["name"])}" '
                       f'sourceRef="{m["src"]}" targetRef="{m["dst"]}" />')
        out.append('  </bpmn:collaboration>')
        out.append(f'  <bpmn:process id="{pid}" name="{escape(self.name)}" isExecutable="false">')
        out.append('    <bpmn:laneSet id="LaneSet_1">')
        for ln in self.lanes:
            out.append(f'      <bpmn:lane id="{ln["id"]}" name="{escape(ln["name"])}">')
            for n in self.nodes.values():
                if n["lane"] == ln["id"]:
                    out.append(f'        <bpmn:flowNodeRef>{n["id"]}</bpmn:flowNodeRef>')
            out.append('      </bpmn:lane>')
        out.append('    </bpmn:laneSet>')

        incoming = {n: [] for n in self.nodes}
        outgoing = {n: [] for n in self.nodes}
        for f in self.flows:
            outgoing[f["src"]].append(f["id"])
            incoming[f["dst"]].append(f["id"])

        for n in self.nodes.values():
            io = "".join(f"<bpmn:incoming>{i}</bpmn:incoming>" for i in incoming[n["id"]]) + \
                 "".join(f"<bpmn:outgoing>{o}</bpmn:outgoing>" for o in outgoing[n["id"]])
            name = escape(n["name"])
            if n["kind"] == "task":
                tag = {"task": "task", "user": "userTask", "service": "serviceTask",
                       "send": "sendTask", "receive": "receiveTask"}[n["ttype"]]
                out.append(f'    <bpmn:{tag} id="{n["id"]}" name="{name}">{io}</bpmn:{tag}>')
            elif n["kind"] == "gateway":
                tag = "exclusiveGateway" if n["gtype"] == "exclusive" else "parallelGateway"
                default = next((f["id"] for f in self.flows if f["src"] == n["id"] and f["default"]), None)
                d = f' default="{default}"' if default else ""
                out.append(f'    <bpmn:{tag} id="{n["id"]}" name="{name}"{d}>{io}</bpmn:{tag}>')
            else:
                tag = {"start": "startEvent", "end": "endEvent",
                       "intermediate": "intermediateCatchEvent", "boundary": "boundaryEvent"}[n["etype"]]
                attrs = ""
                if n["etype"] == "boundary":
                    attrs = f' attachedToRef="{n["attached_to"]}"'
                    if not n["interrupting"]:
                        attrs += ' cancelActivity="false"'
                inner = io
                if n["trigger"] == "message":
                    inner += f'<bpmn:messageEventDefinition id="{n["id"]}_def" />'
                elif n["trigger"] == "timer":
                    inner += (f'<bpmn:timerEventDefinition id="{n["id"]}_def">'
                              f'<bpmn:timeDuration>{name}</bpmn:timeDuration></bpmn:timerEventDefinition>')
                out.append(f'    <bpmn:{tag} id="{n["id"]}" name="{name}"{attrs}>{inner}</bpmn:{tag}>')

        for f in self.flows:
            out.append(f'    <bpmn:sequenceFlow id="{f["id"]}" name="{escape(f["name"])}" '
                       f'sourceRef="{f["src"]}" targetRef="{f["dst"]}" />')
        for a in self.annotations:
            out.append(f'    <bpmn:textAnnotation id="{a["id"]}"><bpmn:text>{escape(a["text"])}'
                       f'</bpmn:text></bpmn:textAnnotation>')
        out.append('  </bpmn:process>')

        # ---------------- DI
        out.append('  <bpmndi:BPMNDiagram id="Diagram_1">')
        out.append('    <bpmndi:BPMNPlane id="Plane_1" bpmnElement="Collab_1">')
        for p in self.pools:
            out.append(f'      <bpmndi:BPMNShape id="{p["id"]}_di" bpmnElement="{p["id"]}" isHorizontal="true">'
                       f'<dc:Bounds x="{p["x"]}" y="{p["y"]}" width="{p["w"]}" height="{p["h"]}" />'
                       f'</bpmndi:BPMNShape>')
        for ln in self.lanes:
            out.append(f'      <bpmndi:BPMNShape id="{ln["id"]}_di" bpmnElement="{ln["id"]}" isHorizontal="true">'
                       f'<dc:Bounds x="{ln["x"]}" y="{ln["y"]}" width="{ln["w"]}" height="{ln["h"]}" />'
                       f'</bpmndi:BPMNShape>')
        for n in self.nodes.values():
            x, y = n["cx"] - n["w"] / 2, n["cy"] - n["h"] / 2
            marker = ' isMarkerVisible="true"' if n["kind"] == "gateway" and n["gtype"] == "exclusive" else ""
            out.append(f'      <bpmndi:BPMNShape id="{n["id"]}_di" bpmnElement="{n["id"]}"{marker}>'
                       f'<dc:Bounds x="{x:.0f}" y="{y:.0f}" width="{n["w"]}" height="{n["h"]}" />'
                       f'</bpmndi:BPMNShape>')
        for a in self.annotations:
            out.append(f'      <bpmndi:BPMNShape id="{a["id"]}_di" bpmnElement="{a["id"]}">'
                       f'<dc:Bounds x="{a["x"]}" y="{a["y"]}" width="{a["w"]}" height="40" />'
                       f'</bpmndi:BPMNShape>')
        for f in self.flows + self.messages:
            wps = "".join(f'<di:waypoint x="{x:.0f}" y="{y:.0f}" />' for x, y in f["points"])
            out.append(f'      <bpmndi:BPMNEdge id="{f["id"]}_di" bpmnElement="{f["id"]}">{wps}'
                       f'</bpmndi:BPMNEdge>')
        out.append('    </bpmndi:BPMNPlane>')
        out.append('  </bpmndi:BPMNDiagram>')
        out.append('</bpmn:definitions>')
        return "\n".join(out)

    # ------------------------------------------------------------ SVG
    def to_svg(self) -> str:
        width = max(p["x"] + p["w"] for p in self.pools) + 20
        height = max(p["y"] + p["h"] for p in self.pools) + 20
        s = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
             f'viewBox="0 0 {width} {height}" font-family="Liberation Sans, Arial, sans-serif">',
             '<defs>'
             '<marker id="seq" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto">'
             '<path d="M0 0 L10 5 L0 10 z" fill="#222"/></marker>'
             '<marker id="msg" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="8" markerHeight="8" orient="auto">'
             '<path d="M0 0 L10 5 L0 10 z" fill="#fff" stroke="#222" stroke-width="1"/></marker>'
             '<marker id="msgstart" viewBox="0 0 10 10" refX="5" refY="5" markerWidth="7" markerHeight="7">'
             '<circle cx="5" cy="5" r="4" fill="#fff" stroke="#222" stroke-width="1"/></marker>'
             '</defs>',
             f'<rect width="{width}" height="{height}" fill="#fff"/>']

        for p in self.pools:
            s.append(f'<rect x="{p["x"]}" y="{p["y"]}" width="{p["w"]}" height="{p["h"]}" '
                     f'fill="{"#f4f4f4" if p["collapsed"] else "#fff"}" stroke="#222" stroke-width="1.5"/>')
            if p["collapsed"]:
                s.append(self._text(p["name"], p["x"] + p["w"] / 2, p["y"] + p["h"] / 2 + 5,
                                    size=15, weight="bold"))
            else:
                s.append(f'<line x1="{p["x"] + LANE_LABEL}" y1="{p["y"]}" x2="{p["x"] + LANE_LABEL}" '
                         f'y2="{p["y"] + p["h"]}" stroke="#222" stroke-width="1.5"/>')
                s.append(self._vtext(p["name"], p["x"] + LANE_LABEL / 2, p["y"] + p["h"] / 2, 15, "bold"))
        for ln in self.lanes:
            s.append(f'<rect x="{ln["x"]}" y="{ln["y"]}" width="{ln["w"]}" height="{ln["h"]}" '
                     f'fill="none" stroke="#222" stroke-width="1"/>')
            s.append(f'<line x1="{ln["x"] + LANE_LABEL}" y1="{ln["y"]}" x2="{ln["x"] + LANE_LABEL}" '
                     f'y2="{ln["y"] + ln["h"]}" stroke="#222" stroke-width="1"/>')
            s.append(self._vtext(ln["name"], ln["x"] + LANE_LABEL / 2, ln["y"] + ln["h"] / 2, 13, "normal"))

        for a in self.annotations:
            s.append(f'<path d="M{a["x"] + 10} {a["y"]} H{a["x"]} V{a["y"] + 40} H{a["x"] + 10}" '
                     f'fill="none" stroke="#666" stroke-width="1"/>')
            for i, line in enumerate(self._wrap(a["text"], a["w"] - 10, 11)):
                s.append(self._text(line, a["x"] + 6, a["y"] + 14 + i * 13, size=11,
                                    anchor="start", color="#444", italic=True))

        for f in self.flows:
            pts = " ".join(f"{x:.0f},{y:.0f}" for x, y in f["points"])
            s.append(f'<polyline points="{pts}" fill="none" stroke="#222" stroke-width="1.4" '
                     f'marker-end="url(#seq)"/>')
            if f["default"]:
                (x1, y1), (x2, y2) = f["points"][0], f["points"][1]
                dx, dy = (1 if x2 > x1 else -1 if x2 < x1 else 0), (1 if y2 > y1 else -1 if y2 < y1 else 0)
                mx, my = x1 + dx * 12, y1 + dy * 12
                s.append(f'<line x1="{mx - 5}" y1="{my + 6}" x2="{mx + 5}" y2="{my - 6}" stroke="#222" stroke-width="1.6"/>')
            if f["label"]:
                lx, ly, anchor = f["label"]
                s.append(self._text(f["name"], lx, ly, size=11, anchor=anchor, italic=True))

        for m in self.messages:
            pts = " ".join(f"{x:.0f},{y:.0f}" for x, y in m["points"])
            s.append(f'<polyline points="{pts}" fill="none" stroke="#222" stroke-width="1.1" '
                     f'stroke-dasharray="6 4" marker-start="url(#msgstart)" marker-end="url(#msg)"/>')
            if m["label"]:
                lx, ly, anchor = m["label"]
                s.append(self._text(m["name"], lx, ly, size=11, anchor=anchor, color="#333", italic=True))

        for n in self.nodes.values():
            s.extend(getattr(self, f"_draw_{n['kind']}")(n))
        s.append('</svg>')
        return "\n".join(s)

    # ---------------- примитивы рисования
    @staticmethod
    def _wrap(text, width, size):
        max_chars = max(4, int(width / (size * 0.56)))
        lines = []
        for part in text.split("\n"):
            cur = ""
            for word in part.split():
                if cur and len(cur) + 1 + len(word) > max_chars:
                    lines.append(cur)
                    cur = word
                else:
                    cur = f"{cur} {word}".strip()
            lines.append(cur)
        return lines

    @staticmethod
    def _text(t, x, y, size=FONT, anchor="middle", weight="normal", color="#111", italic=False):
        st = ' font-style="italic"' if italic else ""
        return (f'<text x="{x:.0f}" y="{y:.0f}" font-size="{size}" text-anchor="{anchor}" '
                f'font-weight="{weight}" fill="{color}"{st}>{escape(t)}</text>')

    def _vtext(self, t, x, y, size, weight):
        return (f'<text x="{x:.0f}" y="{y:.0f}" font-size="{size}" text-anchor="middle" '
                f'dominant-baseline="central" font-weight="{weight}" '
                f'transform="rotate(-90 {x:.0f} {y:.0f})">{escape(t)}</text>')

    def _multiline(self, text, cx, cy, width, size=FONT):
        lines = self._wrap(text, width, size)
        top = cy - (len(lines) - 1) * (size + 2) / 2 + size * 0.35
        return [self._text(l, cx, top + i * (size + 2), size=size) for i, l in enumerate(lines)]

    @staticmethod
    def _envelope(x, y, w=16, h=11, filled=False):
        fill = "#222" if filled else "#fff"
        stroke = "#fff" if filled else "#222"
        return [f'<rect x="{x}" y="{y}" width="{w}" height="{h}" fill="{fill}" stroke="#222" stroke-width="1"/>',
                f'<polyline points="{x},{y} {x + w / 2},{y + h / 2} {x + w},{y}" fill="none" '
                f'stroke="{stroke}" stroke-width="1"/>']

    def _draw_task(self, n):
        x, y = n["cx"] - n["w"] / 2, n["cy"] - n["h"] / 2
        out = [f'<rect x="{x:.0f}" y="{y:.0f}" width="{n["w"]}" height="{n["h"]}" rx="9" '
               f'fill="#fff" stroke="#222" stroke-width="1.5"/>']
        if n["ttype"] == "user":
            out += [f'<circle cx="{x + 12}" cy="{y + 9}" r="3.5" fill="none" stroke="#222" stroke-width="1"/>',
                    f'<path d="M{x + 5} {y + 21} Q{x + 12} {y + 11} {x + 19} {y + 21} Z" fill="none" '
                    f'stroke="#222" stroke-width="1"/>']
        elif n["ttype"] in ("send", "receive"):
            out += self._envelope(x + 5, y + 5, 15, 10, filled=n["ttype"] == "send")
        elif n["ttype"] == "service":
            out += [f'<circle cx="{x + 12}" cy="{y + 11}" r="6" fill="none" stroke="#222" stroke-width="1" '
                    f'stroke-dasharray="2.5 1.5"/>',
                    f'<circle cx="{x + 12}" cy="{y + 11}" r="2.5" fill="none" stroke="#222" stroke-width="1"/>']
        out += self._multiline(n["name"], n["cx"], n["cy"] + 3, n["w"] - 14)
        return out

    def _draw_gateway(self, n):
        cx, cy, h = n["cx"], n["cy"], GW / 2
        out = [f'<polygon points="{cx},{cy - h} {cx + h},{cy} {cx},{cy + h} {cx - h},{cy}" '
               f'fill="#fff" stroke="#222" stroke-width="1.5"/>']
        if n["gtype"] == "exclusive":
            d = 8
            out += [f'<line x1="{cx - d}" y1="{cy - d}" x2="{cx + d}" y2="{cy + d}" stroke="#222" stroke-width="3"/>',
                    f'<line x1="{cx - d}" y1="{cy + d}" x2="{cx + d}" y2="{cy - d}" stroke="#222" stroke-width="3"/>']
        else:
            d = 11
            out += [f'<line x1="{cx - d}" y1="{cy}" x2="{cx + d}" y2="{cy}" stroke="#222" stroke-width="3"/>',
                    f'<line x1="{cx}" y1="{cy - d}" x2="{cx}" y2="{cy + d}" stroke="#222" stroke-width="3"/>']
        if n["name"]:
            dx, dy, anchor = n["label"]
            for i, line in enumerate(self._wrap(n["name"], 150, 11)):
                out.append(self._text(line, cx + dx, cy + dy + i * 13 - (len(self._wrap(n["name"], 150, 11)) - 1) * 13,
                                      size=11, anchor=anchor, weight="bold"))
        return out

    def _draw_event(self, n):
        cx, cy = n["cx"], n["cy"]
        et = n["etype"]
        dash = ' stroke-dasharray="4 3"' if et == "boundary" and not n["interrupting"] else ""
        out = []
        if et == "start":
            out.append(f'<circle cx="{cx}" cy="{cy}" r="{R}" fill="#fff" stroke="#222" stroke-width="1.5"/>')
        elif et == "end":
            out.append(f'<circle cx="{cx}" cy="{cy}" r="{R}" fill="#fff" stroke="#222" stroke-width="4"/>')
        else:
            out.append(f'<circle cx="{cx}" cy="{cy}" r="{R}" fill="#fff" stroke="#222" stroke-width="1.3"{dash}/>')
            out.append(f'<circle cx="{cx}" cy="{cy}" r="{R - 4}" fill="none" stroke="#222" stroke-width="1.3"{dash}/>')
        if n["trigger"] == "message":
            out += self._envelope(cx - 8, cy - 5.5, 16, 11, filled=(et == "end"))
        elif n["trigger"] == "timer":
            out += [f'<circle cx="{cx}" cy="{cy}" r="9" fill="#fff" stroke="#222" stroke-width="1.2"/>',
                    f'<polyline points="{cx},{cy - 6} {cx},{cy} {cx + 4},{cy + 2}" fill="none" '
                    f'stroke="#222" stroke-width="1.2"/>']
        if n["name"] and n["label"][2] != "none":
            dx, dy, anchor = n["label"]
            lines = self._wrap(n["name"], 130, 11)
            for i, line in enumerate(lines):
                out.append(self._text(line, cx + dx, cy + dy + i * 13, size=11, anchor=anchor))
        return out
