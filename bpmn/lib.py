import json
from xml.sax.saxutils import escape, quoteattr

TW, TH, EV, GW = 110, 80, 36, 50
COL0, COLW = 200, 140
POOL_X = 20
POOL_Y = 20
LANE_X = POOL_X + 30


def cx(col):
    return COL0 + COLW * col


PAIN = ("#A32D2D", "#FCEBEB")
WARN = ("#854F0B", "#FAEEDA")
AUTO = ("#534AB7", "#EEEDFE")


class E:
    def __init__(self, id, tag, name, x, y, lane, color=None, doc=None, w=None, h=None, label=None, extra=""):
        self.id, self.tag, self.name, self.x, self.y = id, tag, name, x, y
        self.lane, self.color, self.doc, self.label, self.extra = lane, color, doc, label, extra
        if tag.endswith("Event"):
            self.w = self.h = EV
        elif tag.endswith("Gateway"):
            self.w = self.h = GW
        else:
            self.w, self.h = TW, TH
        if w:
            self.w = w
        if h:
            self.h = h

    @property
    def r(self):
        return (self.x + self.w / 2, self.y)

    @property
    def l(self):
        return (self.x - self.w / 2, self.y)

    @property
    def t(self):
        return (self.x, self.y - self.h / 2)

    @property
    def b(self):
        return (self.x, self.y + self.h / 2)


def route(s, d, mode="h"):
    if mode == "h":
        if abs(s.y - d.y) < 1:
            return [s.r, d.l]
        xm = (s.r[0] + d.l[0]) / 2
        return [s.r, (xm, s.y), (xm, d.y), d.l]
    if mode == "vh_up":
        return [s.t, (s.x, d.y), d.l]
    if mode == "vh_down":
        return [s.b, (s.x, d.y), d.l]
    if mode == "hv_down":
        return [s.r, (d.x, s.y), d.t]
    if mode == "up_left":
        return [s.t, (s.x, d.y), d.r]
    if mode == "hv_up":
        return [s.r, (d.x, s.y), d.b]
    if mode == "hl_down":
        return [s.l, (d.x, s.y), d.t]
    if mode == "over":
        return [s.t, (s.x, s.y - 75), (d.x, s.y - 75), d.t]
    if mode == "v":
        return [s.b, d.t]
    raise ValueError(mode)


def build(proc_name, pool_name, lanes, elems, flows, pool_w, process_id):
    # lanes: list of (id, name, height); elems: list of E
    y = POOL_Y
    lane_geo = []
    for lid, lname, lh in lanes:
        lane_geo.append((lid, lname, y, lh))
        y += lh
    pool_h = y - POOL_Y
    byid = {e.id: e for e in elems}

    x = []
    x.append('<?xml version="1.0" encoding="UTF-8"?>')
    x.append('<bpmn:definitions xmlns:bpmn="http://www.omg.org/spec/BPMN/20100524/MODEL" '
             'xmlns:bpmndi="http://www.omg.org/spec/BPMN/20100524/DI" '
             'xmlns:dc="http://www.omg.org/spec/DD/20100524/DC" '
             'xmlns:di="http://www.omg.org/spec/DD/20100524/DI" '
             'xmlns:bioc="http://bpmn.io/schema/bpmn/biocolor/1.0" '
             f'id="Defs_{process_id}" targetNamespace="http://aes/novoambiente/bpmn">')
    x.append(f'  <bpmn:collaboration id="Collab_{process_id}">')
    x.append(f'    <bpmn:participant id="Pool_{process_id}" name={quoteattr(pool_name)} processRef="{process_id}"/>')
    x.append('  </bpmn:collaboration>')
    x.append(f'  <bpmn:process id="{process_id}" name={quoteattr(proc_name)} isExecutable="false">')
    x.append('    <bpmn:laneSet id="LaneSet_%s">' % process_id)
    for lid, lname, ly, lh in lane_geo:
        x.append(f'      <bpmn:lane id="{lid}" name={quoteattr(lname)}>')
        for e in elems:
            if e.lane == lid:
                x.append(f'        <bpmn:flowNodeRef>{e.id}</bpmn:flowNodeRef>')
        x.append('      </bpmn:lane>')
    x.append('    </bpmn:laneSet>')
    for e in elems:
        attrs = f'id="{e.id}"'
        if e.name:
            attrs += f' name={quoteattr(e.name)}'
        if e.extra:
            attrs += " " + e.extra
        inner = ""
        if e.doc:
            inner += f'<bpmn:documentation>{escape(e.doc)}</bpmn:documentation>'
        if e.tag == "boundaryEvent":
            inner += '<bpmn:timerEventDefinition id="%s_t"/>' % e.id
        x.append(f'    <bpmn:{e.tag} {attrs}>{inner}</bpmn:{e.tag}>' if inner else f'    <bpmn:{e.tag} {attrs}/>')
    fl = []
    for i, f in enumerate(flows):
        fid = f"Flow_{process_id}_{i+1}"
        s, d = byid[f[0]], byid[f[1]]
        nm = f[3] if len(f) > 3 and f[3] else None
        attrs = f'id="{fid}" sourceRef="{s.id}" targetRef="{d.id}"'
        if nm:
            attrs += f' name={quoteattr(nm)}'
        x.append(f'    <bpmn:sequenceFlow {attrs}/>')
        fl.append((fid, f))
    x.append('  </bpmn:process>')
    x.append('  <bpmndi:BPMNDiagram id="Diagram_%s">' % process_id)
    x.append(f'    <bpmndi:BPMNPlane id="Plane_{process_id}" bpmnElement="Collab_{process_id}">')
    x.append(f'      <bpmndi:BPMNShape id="Pool_{process_id}_di" bpmnElement="Pool_{process_id}" isHorizontal="true">'
             f'<dc:Bounds x="{POOL_X}" y="{POOL_Y}" width="{pool_w}" height="{pool_h}"/></bpmndi:BPMNShape>')
    for lid, lname, ly, lh in lane_geo:
        x.append(f'      <bpmndi:BPMNShape id="{lid}_di" bpmnElement="{lid}" isHorizontal="true">'
                 f'<dc:Bounds x="{LANE_X}" y="{ly}" width="{pool_w-30}" height="{lh}"/></bpmndi:BPMNShape>')
    for e in elems:
        col = ""
        if e.color:
            col = f' bioc:stroke="{e.color[0]}" bioc:fill="{e.color[1]}"'
        extra = ""
        if e.tag == "exclusiveGateway":
            extra = ' isMarkerVisible="true"'
        lab = ""
        if e.label:
            lx, ly, lw, lh = e.label
            lab = f'<bpmndi:BPMNLabel><dc:Bounds x="{lx}" y="{ly}" width="{lw}" height="{lh}"/></bpmndi:BPMNLabel>'
        x.append(f'      <bpmndi:BPMNShape id="{e.id}_di" bpmnElement="{e.id}"{extra}{col}>'
                 f'<dc:Bounds x="{e.x - e.w/2:g}" y="{e.y - e.h/2:g}" width="{e.w}" height="{e.h}"/>{lab}</bpmndi:BPMNShape>')
    for fid, f in fl:
        s, d = byid[f[0]], byid[f[1]]
        mode = f[2] if len(f) > 2 and f[2] else "h"
        if mode == "boundary":
            pts = [(s.x, s.y + s.h / 2), (s.x, d.y - d.h / 2)]
        else:
            pts = route(s, d, mode)
        wp = "".join(f'<di:waypoint x="{px:g}" y="{py:g}"/>' for px, py in pts)
        x.append(f'      <bpmndi:BPMNEdge id="{fid}_di" bpmnElement="{fid}">{wp}</bpmndi:BPMNEdge>')
    x.append('    </bpmndi:BPMNPlane>')
    x.append('  </bpmndi:BPMNDiagram>')
    x.append('</bpmn:definitions>')
    return "\n".join(x), pool_h


# ---------------- AS-IS ----------------
