// Pure layout, gate and message policy, testable without importing GNOME Shell.
export const PANEL_WIDTH = 390;
export const RAIL_WIDTH = 8;
export const RAIL_HEIGHT = 72;
export const MAX_CONTROL = 256;
export function compatible(version, sessionType, api) {
    return /^51(?:\.|$)/.test(version) && sessionType === 'wayland' && typeof api === 'function';
}
export function area(work) {
    if (!work || ![work.x, work.y, work.width, work.height].every(Number.isFinite) ||
            work.width < 330 || work.height < 360)
        return null;
    return {x: Math.round(work.x), y: Math.round(work.y),
        width: Math.min(PANEL_WIDTH, Math.floor(work.width - RAIL_WIDTH)),
        height: Math.floor(work.height)};
}
export function rail(work, opened) {
    const rect = area(work);
    if (!rect)
        return null;
    return {x: rect.x + (opened ? rect.width : 0),
        y: Math.round(rect.y + (rect.height - RAIL_HEIGHT) / 2),
        width: RAIL_WIDTH, height: RAIL_HEIGHT};
}
export function control(buffer, incoming) {
    if (buffer.length + incoming.length > MAX_CONTROL)
        throw new Error('Invalid panel control');
    const text = buffer + incoming;
    const pieces = text.split('\n');
    const rest = pieces.pop();
    const allowed = ['HIDE', 'FOCUS'];
    if (!pieces.every(x => allowed.includes(x)) || !allowed.some(x => x.startsWith(rest)))
        throw new Error('Invalid panel control');
    return {messages: pieces, rest};
}

// Matching uses only compositor ownership, never client-provided strings or PID.
export function eligibleOwnedWindow(owner, win, wayland, normal) {
    if (!owner || !win || win.get_client_type() !== wayland)
        return false;
    return owner.owns_window(win) && !win.get_transient_for() && win.get_window_type() === normal;
}

// Shell control can focus only this exact, mapped, owned native dock. A client
// click additionally requires the pointer still to be over the owned surface.
export function focusAllowed(owner, win, dock, visible, requested, pointerRequired) {
    if (!owner || !win || !visible || !requested || !owner.owns_window(win) ||
            win.get_window_type() !== dock || win.is_hidden()) return false;
    const actor = win.get_compositor_private();
    return !!actor?.mapped && (!pointerRequired || win.has_pointer());
}
