"""Optional GNOME color provider, executed by the distro Python in a short-lived process.

Uses documented GTK4 style color lookup and libadwaita system StyleManager.
No visible window is mapped, no settings changed, no user CSS is parsed here.
"""
import json
import math


def _rgb(rgba):
    values = [float(getattr(rgba, name)) for name in ('red', 'green', 'blue', 'alpha')]
    if not all(math.isfinite(v) and 0 <= v <= 1 for v in values):
        raise ValueError('invalid native color')
    return '#' + ''.join(f'{round(v * 255):02X}' for v in (values[3], *values[:3]))


def read_colors():
    import gi
    gi.require_version('Gtk', '4.0')
    gi.require_version('Adw', '1')
    from gi.repository import Adw, Gtk, Gdk, GLib
    Gtk.init()
    if Gdk.Display.get_default() is None:
        return None
    Adw.init()
    manager = Adw.StyleManager.get_default()
    if manager is None:
        return None
    window = Adw.Window()
    layout=Gtk.Box(orientation=Gtk.Orientation.VERTICAL); window.set_content(layout)
    button=Gtk.Button(label="Tools"); entry=Gtk.Entry(); row=Gtk.ListBoxRow(); row.set_child(Gtk.Label(label="Tools"))
    listbox=Gtk.ListBox();listbox.append(row)
    layout.append(button); layout.append(entry); layout.append(listbox)
    # Resolve theme colors in an actual libadwaita widget context; GTK4's
    # lookup_color is deprecated since 4.10 but remains supported until GTK5.
    context = window.get_style_context()
    loop = GLib.MainLoop()
    GLib.timeout_add(100, lambda: (loop.quit(), False)[1])
    loop.run()
    names = ('window_bg_color', 'window_fg_color', 'view_bg_color', 'view_fg_color',
             'sidebar_bg_color', 'sidebar_fg_color', 'card_bg_color', 'card_fg_color',
             'headerbar_bg_color', 'headerbar_fg_color', 'accent_bg_color', 'accent_fg_color')
    colors = {}
    for name in names:
        found, value = context.lookup_color(name)
        if found: colors[name] = _rgb(value)
    if hasattr(manager, 'get_accent_color_rgba'):
        colors['system_accent'] = _rgb(manager.get_accent_color_rgba())
    metrics={}
    try:
        pad=button.get_style_context().get_padding()
        metrics={'padding_x':round((pad.left+pad.right)/2),'padding_y':round((pad.top+pad.bottom)/2),
                 'button_height':button.measure(Gtk.Orientation.VERTICAL,-1)[0],
                 'entry_height':entry.measure(Gtk.Orientation.VERTICAL,-1)[0],
                 'row_height':row.measure(Gtk.Orientation.VERTICAL,-1)[0]}
        # GTK doesn't expose a system-wide layout gap. Derive compact gaps from
        # the actual control padding instead of fabricating a desktop metric.
        metrics['gap_x']=metrics['padding_x']; metrics['gap_y']=metrics['padding_y']
        metrics['margin']=metrics['padding_x']
        metrics={k:v for k,v in metrics.items() if type(v) is int and 0<=v<=256}
    except (RuntimeError,AttributeError,TypeError,ValueError):
        metrics={}
    result = {'schema': 2, 'metrics':metrics, 'scheme': 'dark' if manager.get_dark() else 'light',
              'high_contrast': bool(manager.get_high_contrast()), 'colors': colors}
    window.destroy()
    return result


def main():
    try:
        result = read_colors()
    except (ImportError, ValueError, RuntimeError, TypeError, AttributeError):
        return 1
    if result is None:
        return 1
    print(json.dumps(result, separators=(',', ':'), sort_keys=True))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
