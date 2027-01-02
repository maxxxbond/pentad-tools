// Native-system Qt only. LayerShellQt owns the shell role of this single QWindow.
#include <LayerShellQt/Window>
#include <QCoreApplication>
#include <QGuiApplication>
#include <QLibraryInfo>
#include <QScreen>
#include <QPointer>
#include <QWindow>
#include <QtWaylandClient/private/qwaylandwindow_p.h>
#include <cstring>

#ifndef PENTAD_KDE_ABI_STAMP_SHA256
#define PENTAD_KDE_ABI_STAMP_SHA256 ""
#endif
extern "C" const char *pentad_kde_qt_version() { return QT_VERSION_STR; }
extern "C" const char *pentad_kde_abi_stamp() { return PENTAD_KDE_ABI_STAMP_SHA256; }
static QPointer<QWindow> configuredWindow;
static QPointer<LayerShellQt::Window> configuredLayer;
static bool configuredEdge = false;
static constexpr int RailWidth = 16;
static constexpr int PanelWidth = 390;
extern "C" int pentad_kde_adapter_api() { return 4; }
extern "C" int pentad_kde_configure(void *application, void *target, int width, int focus) {
    // Reject foreign Qt instances before approaching their pointers. Membership is
    // tested using pointer equality, not a dereference of an untrusted address.
    if (std::strcmp(qVersion(), QT_VERSION_STR) || QCoreApplication::instance() != application)
        return 1;
    if (!QGuiApplication::platformName().startsWith(QStringLiteral("wayland"))) return 2;
    if (std::strlen(pentad_kde_abi_stamp()) != 64) return 8;
    auto *window = static_cast<QWindow *>(target);
    if (!window || !QGuiApplication::allWindows().contains(window) || window->isVisible()) return 3;
    if ((width != RailWidth && width != PanelWidth) || (focus != 0 && focus != 1)
            || (width == RailWidth && focus) || configuredWindow) return 4;
    auto *wayland = dynamic_cast<QtWaylandClient::QWaylandWindow *>(window->handle());
    if (!wayland || wayland->shellSurface()) return 5;
    const auto *before = wayland->shellIntegration();
    auto *layer = LayerShellQt::Window::get(window);
    if (!layer) return 6;
    // This assertion uses the native Qt *private* ABI only for verification.
    // Window::get itself is public; do not allow silent fallback to xdg_toplevel.
    if (!wayland->shellIntegration() || wayland->shellIntegration() == before) return 7;
    LayerShellQt::Window::Anchors anchors(LayerShellQt::Window::AnchorLeft);
    anchors |= LayerShellQt::Window::AnchorTop;
    anchors |= LayerShellQt::Window::AnchorBottom;
    layer->setAnchors(anchors);
    layer->setLayer(LayerShellQt::Window::LayerTop);
    layer->setExclusiveZone(0);
    configuredEdge = width == RailWidth;
    // Edge origin must not move during a native drag; retain the same margin
    // and screen across expand/collapse, leave the hot corners unoccupied.
    layer->setMargins(configuredEdge ? QMargins(0, 24, 0, 24) : QMargins(8, 8, 0, 8));
    layer->setDesiredSize(QSize(width, 0));
    // KWin may focus a newly mapped on-demand surface even when activation is
    // false. Passive map must request *no* keyboard until explicit interaction.
    layer->setKeyboardInteractivity(focus ? LayerShellQt::Window::KeyboardInteractivityOnDemand
                                         : LayerShellQt::Window::KeyboardInteractivityNone);
    layer->setActivateOnShow(focus != 0);
    layer->setCloseOnDismissed(true);
    layer->setScreen(window->screen());
    layer->setScope(QStringLiteral("pentad-tools-sidebar"));
    configuredWindow = window;
    configuredLayer = layer;
    return 0;
}
extern "C" int pentad_kde_keyboard(void *application, void *target, int enable) {
    if (QCoreApplication::instance() != application || !configuredWindow || !configuredLayer
            || configuredWindow.data() != target || (enable != 0 && enable != 1)) return 1;
    if (configuredEdge && enable && configuredLayer->desiredSize().width() != PanelWidth) return 2;
    auto *wayland = dynamic_cast<QtWaylandClient::QWaylandWindow *>(configuredWindow->handle());
    if (!wayland || !wayland->shellSurface()) return 2;
    configuredLayer->setKeyboardInteractivity(enable ? LayerShellQt::Window::KeyboardInteractivityOnDemand
                                                     : LayerShellQt::Window::KeyboardInteractivityNone);
    // Layer-shell keyboard interactivity is double-buffered. Commit the new
    // role properties through Qt's own window before requesting an activation
    // token from the actual click serial (no unrelated or synthetic focus).
    wayland->commit();
    if (enable) configuredWindow->requestActivate();  // only invoked for explicit click
    return 0;
}

extern "C" int pentad_kde_resize_rail(void *application, void *target, int width) {
    if (QCoreApplication::instance() != application || !configuredWindow || !configuredLayer
            || configuredWindow.data() != target || !configuredEdge
            || (width != RailWidth && width != PanelWidth) || !configuredWindow->isVisible()) return 1;
    auto *wayland = dynamic_cast<QtWaylandClient::QWaylandWindow *>(configuredWindow->handle());
    if (!wayland || !wayland->shellSurface()) return 2;
    // Reconfigure the same layer surface. Never hide/remap, replace its role,
    // or fake geometry by resizing a normal application window.
    configuredLayer->setDesiredSize(QSize(width, 0));
    wayland->commit();
    return 0;
}
