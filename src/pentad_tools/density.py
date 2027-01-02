"""Bounded logical-pixel layout tokens, independent of toolkit and desktop."""
from dataclasses import dataclass

METRIC_KEYS=frozenset(('margin','gap_x','gap_y','padding_x','padding_y','button_height','entry_height','row_height'))


def clean_metrics(data):
    if type(data) is not dict or not data or not set(data)<=METRIC_KEYS:
        return None
    if not all(type(v) is int and 0<=v<=256 for v in data.values()): return None
    return data.copy()


def clamp(value,low,high): return max(low,min(high,round(value)))


@dataclass(frozen=True)
class Density:
    outer: int=8
    editor: int=16
    gap_x: int=8
    gap_y: int=8
    tight_x: int=4
    tight_y: int=4
    section_gap: int=12
    inner: int=8
    button: int=34
    chip: int=28
    row: int=56
    tile: int=48
    landing: int=56
    search: int=44
    list_row: int=36
    heading: int=28


DEFAULT=Density()


def resolve_density(metrics):
    data=clean_metrics(metrics)
    if not data: return DEFAULT
    outer=clamp(data.get('margin',DEFAULT.outer) or DEFAULT.outer,6,12)
    gx=clamp(data.get('gap_x',DEFAULT.gap_x) or DEFAULT.gap_x,4,10)
    gy=clamp(data.get('gap_y',DEFAULT.gap_y) or DEFAULT.gap_y,4,10)
    inner=clamp(data.get('padding_x',DEFAULT.inner) or DEFAULT.inner,6,10)
    py=clamp(data.get('padding_y',8) or 8,4,12)
    button=clamp(data.get('button_height',DEFAULT.button) or DEFAULT.button,34,42)
    row=clamp(max(data.get('row_height',0),44+py),50,64)
    tile=clamp(36+py,44,52)
    search=clamp(data.get('entry_height',DEFAULT.search) or DEFAULT.search,40,48)
    return Density(outer=outer,editor=clamp(outer*2,12,20),gap_x=gx,gap_y=gy,
                   tight_x=clamp(gx/2,3,5),tight_y=clamp(gy/2,3,5),section_gap=clamp(gy+4,8,14),
                   inner=inner,button=button,chip=clamp(button-6,28,34),row=row,tile=tile,landing=row,
                   search=search,list_row=clamp(button+2,36,44),heading=clamp(20+py,26,32))
