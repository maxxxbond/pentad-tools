"""Read a fresh native KDE Qt palette in a short-lived unmapped application."""
import json
import os
import sys


def read_native_metrics(style,font):
    """Native Qt logical size/spacing; fallback on unsupported style fields."""
    from PySide6.QtCore import QSize,Qt
    from PySide6.QtGui import QFontMetrics
    from PySide6.QtWidgets import QStyle,QStyleOptionButton,QStyleOptionFrame,QSizePolicy
    try:
        fm=QFontMetrics(font); content=QSize(fm.horizontalAdvance('Tools'),fm.height())
        button=QStyleOptionButton();button.text='Tools';button.fontMetrics=fm
        entry=QStyleOptionFrame();entry.fontMetrics=fm
        pm=QStyle.PixelMetric;ct=QStyle.ContentsType
        metrics={'margin':style.pixelMetric(pm.PM_LayoutLeftMargin),
                 'gap_x':style.pixelMetric(pm.PM_LayoutHorizontalSpacing),
                 'gap_y':style.pixelMetric(pm.PM_LayoutVerticalSpacing),
                 'button_height':style.sizeFromContents(ct.CT_PushButton,button,content).height(),
                 'entry_height':style.sizeFromContents(ct.CT_LineEdit,entry,content).height()}
        for k,direction in (('gap_x',Qt.Horizontal),('gap_y',Qt.Vertical)):
            if metrics[k]<0:
                metrics[k]=style.layoutSpacing(QSizePolicy.PushButton,QSizePolicy.PushButton,direction)
        margin=style.pixelMetric(pm.PM_ButtonMargin)
        if margin>=0: metrics.update(padding_x=round(margin/2),padding_y=round(margin/2))
        return {k:v for k,v in metrics.items() if type(v) is int and 0<=v<=256}
    except (RuntimeError,AttributeError,TypeError,ValueError):
        return {}


def main():
    if 'kde' not in os.environ.get('XDG_CURRENT_DESKTOP','').casefold().split(':'):
        return 1
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QPalette
    from PySide6.QtWidgets import QApplication
    app=QApplication(['pentad-native-palette'])
    if app.platformName() not in ('wayland','xcb'):
        return 1
    from PySide6.QtGui import QColor
    style=app.style(); native_name=style.name() if hasattr(style,'name') else style.objectName()
    metrics=read_native_metrics(style,app.font()) if native_name and native_name.casefold()!='fusion' else {}
    app.setStyle('Fusion') # same base style as the actual Tools window
    p=app.palette(); roles=QPalette.ColorRole
    hints=app.styleHints(); scheme=hints.colorScheme()
    name='dark' if scheme==Qt.ColorScheme.Dark else 'light' if scheme==Qt.ColorScheme.Light else None
    high=False
    accessibility=hints.accessibility() if hasattr(hints,'accessibility') else None
    if accessibility is not None and hasattr(accessibility,'contrastPreference'):
        high=accessibility.contrastPreference()==Qt.ContrastPreference.HighContrast
    keys={'surface':roles.Window,'text':roles.WindowText,'view':roles.Base,'viewText':roles.Text,
          'button':roles.Button,'buttonText':roles.ButtonText,
          'accent':getattr(roles,'Accent',roles.Highlight),'highlightedText':roles.HighlightedText}
    data={'schema':2,'metrics':metrics,'platform':app.platformName(),'scheme':name,'high_contrast':bool(high),
          'palette':{k:p.color(role).name(QColor.HexArgb) if p.color(role).alpha()!=255 else p.color(role).name() for k,role in keys.items()}}
    print(json.dumps(data,separators=(',',':'),sort_keys=True),flush=True)
    return 0


if __name__=='__main__':
    sys.exit(main())
