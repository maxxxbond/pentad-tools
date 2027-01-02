"""Shell-neutral semantic appearance tokens, no Qt or desktop service dependency."""
from dataclasses import dataclass
import json
import math
from pathlib import Path
import re
from .density import clean_metrics

ROLES = json.loads((Path(__file__).with_name('assets') / 'roles.json').read_text())
MODES = ('system', 'light', 'dark', 'contrast')
MODE_LABELS = {'system':'System', 'light':'Light', 'dark':'Dark', 'contrast':'High contrast'}


def parse_color(value):
    if not isinstance(value, str) or not re.fullmatch(r'#[0-9a-fA-F]{6}([0-9a-fA-F]{2})?', value):
        raise ValueError('Expected an RGB or Qt ARGB color')
    n = value[1:]
    return tuple(int(n[i:i+2],16) for i in range(len(n)-6,len(n),2)) + (int(n[:2],16) if len(n)==8 else 255,)


def color(rgb):
    return '#' + ''.join(f'{max(0,min(255,round(v))):02X}' for v in rgb[:3])


def overlay(fg, bg):
    f,b = parse_color(fg),parse_color(bg)
    alpha=f[3]/255
    return color([f[i]*alpha+b[i]*(1-alpha) for i in range(3)])


def mix(a,b,t):
    a,b=parse_color(a),parse_color(b)
    return color([a[i]*(1-t)+b[i]*t for i in range(3)])


def luminance(value):
    def linear(channel):
        c=channel/255
        return c/12.92 if c<=.04045 else ((c+.055)/1.055)**2.4
    return sum(k*linear(v) for k,v in zip((.2126,.7152,.0722),parse_color(value)))


def contrast(fg,bg):
    a,b=sorted((luminance(overlay(fg,bg)),luminance(bg)))
    return (b+.05)/(a+.05)


def dark_surface(value):
    return luminance(value)<.18


def valid_color(value):
    try:
        return parse_color(value)[3]==255
    except (ValueError,TypeError):
        return False


def portal_value(key, value):
    """Strict standardized XDG appearance values; unknown is no preference."""
    if key=='color-scheme':
        return {1:'dark',2:'light'}.get(value) if type(value) is int else None
    if key=='contrast':
        return (value==1) if type(value) is int and value in (0,1) else None
    if key=='accent-color':
        if (isinstance(value,(tuple,list)) and len(value)==3 and
                all(type(v) in (float,int) and math.isfinite(v) and 0<=v<=1 for v in value)):
            return color([255*v for v in value])
    return None


NATIVE_COLOR_NAMES = frozenset((
    'window_bg_color', 'window_fg_color', 'view_bg_color', 'view_fg_color',
    'sidebar_bg_color', 'sidebar_fg_color', 'card_bg_color', 'card_fg_color',
    'headerbar_bg_color', 'headerbar_fg_color', 'accent_bg_color', 'accent_fg_color', 'system_accent'))


def parse_gtk_snapshot(raw):
    """Strict bounded protocol. Don't accept guessed colors or arbitrary properties."""
    if not isinstance(raw, bytes) or len(raw)>2048: return None
    try: data=json.loads(raw.decode('ascii'))
    except (ValueError,UnicodeError): return None
    if (type(data) is not dict or type(data.get('schema')) is not int or data['schema'] not in (1,2) or
            set(data)!=({'schema','scheme','high_contrast','colors'} | ({'metrics'} if data['schema']==2 else set())) or data['scheme'] not in ('light','dark') or
            type(data['high_contrast']) is not bool or type(data['colors']) is not dict): return None
    colors=data['colors']
    if not set(colors)<=NATIVE_COLOR_NAMES: return None
    try:
        for value in colors.values(): parse_color(value)
    except (TypeError,ValueError): return None
    if not all(k in colors for k in ('window_bg_color','window_fg_color')): return None
    if data['schema']==2: data['metrics']=clean_metrics(data['metrics'])
    return data


QT_NATIVE_KEYS=frozenset(('surface','text','view','viewText','button','buttonText','accent','highlightedText'))


def parse_qt_snapshot(raw, expected_platform):
    """Strict same-native-platform fresh Qt palette protocol."""
    if not isinstance(raw,bytes) or len(raw)>2048 or expected_platform not in ('wayland','xcb'): return None
    try: data=json.loads(raw.decode('ascii'))
    except (ValueError,UnicodeError): return None
    if (type(data) is not dict or type(data.get('schema')) is not int or data['schema'] not in (1,2) or
            set(data)!=({'schema','platform','scheme','high_contrast','palette'} | ({'metrics'} if data['schema']==2 else set())) or data['platform']!=expected_platform or
            data['scheme'] not in (None,'light','dark') or type(data['high_contrast']) is not bool or
            type(data['palette']) is not dict or set(data['palette'])!=QT_NATIVE_KEYS): return None
    try:
        for v in data['palette'].values(): parse_color(v)
    except (TypeError,ValueError): return None
    if data['schema']==2: data['metrics']=clean_metrics(data['metrics'])
    return data


def gtk_roles(snapshot, scheme):
    if not snapshot or snapshot.get('scheme')!=scheme: return None
    c=snapshot['colors']; window=c['window_bg_color']; ink=c.get('view_fg_color',c['window_fg_color'])
    if not valid_color(window): return None
    view=c.get('view_bg_color',window); base=overlay(view,window)
    # Native view, sidebar and card/header roles follow actual Adwaita colors.
    # Composite a translucent named color on the native window surface.
    raised=overlay(c.get('sidebar_bg_color',window),window)
    over=overlay(c.get('card_bg_color',c.get('headerbar_bg_color',raised)),raised)
    ink=overlay(ink,base)
    if any(dark_surface(x)!=(scheme=='dark') for x in (base,raised,over)) or contrast(ink,base)<4.5: return None
    return dict(surface=base,surfaceRaised=raised,surfaceOverlay=over,text=ink,
                textStrong=ink,textMuted=mix(base,ink,.68),textFaint=mix(base,ink,.50))


def qt_roles(palette, scheme):
    """Use actual native Qt widget semantic colors when the DE provides them."""
    keys=('surface','view','button','text','viewText','buttonText')
    if not valid_color(palette.get('surface')): return None # unknown desktop substrate: opaque fallback
    try:
        for k in keys: parse_color(palette.get(k))
    except (TypeError,ValueError): return None
    raised=color(parse_color(palette['surface']))
    base=overlay(palette['view'],raised); over=overlay(palette['button'],raised)
    ink=overlay(palette['viewText'],base)
    if any(dark_surface(x)!=(scheme=='dark') for x in (base,raised,over)) or contrast(ink,base)<4.5: return None
    return dict(surface=base,surfaceRaised=raised,surfaceOverlay=over,text=ink,
                textStrong=overlay(palette['text'],raised),textMuted=mix(base,ink,.68),textFaint=mix(base,ink,.50))


def backgrounds(roles):
    bases=[roles[x] for x in ('surface','surfaceRaised','surfaceOverlay')]
    # Text can be painted over translucent row/selection/hover layers.
    return tuple(bases+[overlay(roles[k],b) for b in bases for k in
                       ('layerWash','layerHover','layerPressed','layerWell','layerSelected')])


def repair(ink, surfaces, ratio):
    if min(contrast(ink,s) for s in surfaces)>=ratio:
        return ink
    seed=overlay(ink,surfaces[0]); end=max(('#000000','#FFFFFF'),key=lambda c:min(contrast(c,s) for s in surfaces))
    for i in range(1,101):
        candidate=mix(seed,end,i/100)
        if min(contrast(candidate,s) for s in surfaces)>=ratio:
            return candidate
    return end


def accent_roles(roles, accent, high, preferred_fg=None):
    surfaces=backgrounds(roles)
    # Direction follows the foreground, not the hue or vendor name. This keeps
    # the chromatic accent where possible while making focus and text legible.
    ink='#FFFFFF' if dark_surface(roles['surface']) else '#000000'
    target='#000000' if ink=='#FFFFFF' else '#FFFFFF'
    required=7 if high else 4.5
    preferred=(color(parse_color(preferred_fg)) if valid_color(preferred_fg) else target)
    for i in range(101):
        candidate=mix(accent,ink,i/100)
        hover=mix(candidate,ink,.04); pressed=mix(candidate,ink,.08)
        if min(contrast(candidate,s) for s in surfaces)<3: continue
        for foreground in dict.fromkeys((preferred,target,'#000000','#FFFFFF')):
            if all(contrast(foreground,c)>=required for c in (candidate,hover,pressed)):
                roles.update(accent=candidate,accentTextHover=hover,accentTextPressed=pressed,onAccentText=foreground)
                return
    # Only coherent surfaces reach here; this handles pathological accent input.
    roles.update(accent=ink,accentTextHover=ink,accentTextPressed=ink,onAccentText=target)


@dataclass(frozen=True)
class Appearance:
    mode: str
    scheme: str
    high_contrast: bool
    source: str
    roles: dict


def resolve(mode='system', *, qt_scheme=None, qt_palette=None, qt_high=False, portal=None, gtk_snapshot=None, native_qt=False):
    if mode not in MODES:
        raise ValueError('Unsupported appearance mode')
    p=portal or {}; palette=qt_palette or {}; gtk=gtk_snapshot or {}
    fallback_scheme=qt_scheme if qt_scheme in ('light','dark') else (
        'dark' if valid_color(palette.get('surface')) and dark_surface(palette['surface']) else 'light')
    auto_scheme=fallback_scheme if native_qt else (p.get('color-scheme') if p.get('color-scheme') in ('light','dark') else gtk.get('scheme',fallback_scheme))
    scheme=mode if mode in ('light','dark') else auto_scheme
    high=mode=='contrast' or (mode=='system' and (p.get('contrast') is True or qt_high or gtk.get('high_contrast') is True))
    r=dict(ROLES[scheme]); source='Pentad'
    coherent=(valid_color(palette.get('surface')) and valid_color(palette.get('text')) and
              dark_surface(palette['surface'])==(scheme=='dark') and contrast(palette['text'],palette['surface'])>=4.5)
    if mode=='system' and coherent and not high:
        base,ink=(color(parse_color(palette[k])) for k in ('surface','text'))
        # Cap elevation to keep the minimal compact Pentad hierarchy even on
        # wildly colored themes, and synthesize roles consistently rather than clone widgets.
        r.update(surface=base,surfaceRaised=mix(base,ink,.055),surfaceOverlay=mix(base,ink,.105),
                 text=ink,textStrong=mix(base,ink,.90),textMuted=mix(base,ink,.62),textFaint=mix(base,ink,.44))
        alpha={'layerWash':'08','layerHover':'0F','layerPressed':'1F','layerWell':'14','layerSelected':'1A'}
        r.update({k:'#'+v+ink[1:] for k,v in alpha.items()})
        source='Qt palette'
    native=gtk_roles(gtk,scheme) if mode=='system' and not high else None
    native_source='GNOME libadwaita'
    if not native and mode=='system' and not high and native_qt:
        native=qt_roles(palette,scheme); native_source='native Qt semantic palette'
    if native:
        r.update(native); ink=native['text']; alpha={'layerWash':'08','layerHover':'0F','layerPressed':'1F','layerWell':'14','layerSelected':'1A'}
        r.update({k:'#'+v+ink[1:] for k,v in alpha.items()}); source=native_source
        if native_source=='GNOME libadwaita':
            card=gtk['colors'].get('card_bg_color')
            if card and parse_color(card)[3]<255:
                r['layerWash']=card # real native alpha, painted over opaque semantic surface
    if high:
        base,ink=('#000000','#FFFFFF') if scheme=='dark' else ('#FFFFFF','#000000')
        # Small elevation avoids antagonistic backgrounds while maintaining 7:1 text.
        r.update(surface=base,surfaceRaised=mix(base,ink,.04),surfaceOverlay=mix(base,ink,.08),
                 text=ink,textStrong=ink,textMuted=ink,textFaint=ink,
                 layerWash='#06'+ink[1:],layerHover='#0A'+ink[1:],layerPressed='#14'+ink[1:],
                 layerWell='#0D'+ink[1:],layerSelected='#14'+ink[1:])
        # Keep high contrast surfaces and state fills opaque; no desktop or
        # backdrop-dependent alpha, even if a platform theme specifies one.
        for k in ('layerWash','layerHover','layerPressed','layerWell','layerSelected'):
            r[k]=overlay(r[k],base)
        source='High contrast'
    surfaces=backgrounds(r); threshold=7 if high else 4.5
    # A narrowly contrasting native theme can become unreadable when elevated
    # and hovered. Retain the scheme and real accent, fall back to coherent Pentad
    # surfaces rather than claiming impossible contrast on pathological inputs.
    if max(min(contrast(c,s) for s in surfaces) for c in ('#000000','#FFFFFF')) < threshold:
        r=dict(ROLES[scheme]); surfaces=backgrounds(r); source='Pentad contrast fallback'
    for role in ('text','textStrong','textMuted','success','warning','error'):
        r[role]=repair(r[role],surfaces,threshold)
    accent=r['accent']; preferred_fg=None
    if mode in ('system','contrast'):
        # KDE's native Qt accent updates can precede (or never reach) its
        # desktop portal. A valid live toolkit palette wins only when the
        # actual session backend is known. Portal is the generic fallback.
        if native_qt and (coherent or qt_roles(palette,scheme)) and valid_color(palette.get('accent')):
            accent=palette['accent']; preferred_fg=palette.get('highlightedText'); source+=' + native Qt accent'
        elif gtk.get('scheme')==scheme and valid_color(gtk.get('colors',{}).get('system_accent')):
            accent=color(parse_color(gtk['colors']['system_accent'])); preferred_fg=gtk['colors'].get('accent_fg_color'); source+=' + libadwaita accent'
        elif valid_color(p.get('accent-color')):
            accent=p['accent-color']; source+=' + portal accent'
        elif coherent and valid_color(palette.get('accent')):
            accent=palette['accent']; source+=' + Qt accent'
    # Preserve branded manual accent if already accessible; repair only if necessary.
    manual_usable=(mode in ('light','dark') and min(contrast(accent,s) for s in surfaces)>=3 and
                   all(contrast(r['onAccentText'],r[x])>=threshold for x in ('accent','accentTextHover','accentTextPressed')))
    if not manual_usable:
        accent_roles(r,accent,high,preferred_fg)
    return Appearance(mode,scheme,high,source,r)
