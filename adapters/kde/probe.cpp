// Read only the compositor registry on a separate connection; never create a surface.
#include <wayland-client.h>
#include <cstring>
#include <cstdio>
static void global(void *state, wl_registry *, uint32_t, const char *interface, uint32_t version) {
    if (!std::strcmp(interface, "zwlr_layer_shell_v1")) *static_cast<uint32_t *>(state) = version;
}
static void removed(void *, wl_registry *, uint32_t) {}
int main() {
    auto *display = wl_display_connect(nullptr);
    if (!display) return 2;
    auto *registry = wl_display_get_registry(display);
    uint32_t version = 0;
    const wl_registry_listener listener = {global, removed};
    wl_registry_add_listener(registry, &listener, &version);
    int result = wl_display_roundtrip(display);
    wl_registry_destroy(registry);
    wl_display_disconnect(display);
    if (result < 0 || version < 4) return 3;  // on-demand keyboard requires protocol v4
    std::printf("%u\n", version);
    return 0;
}
