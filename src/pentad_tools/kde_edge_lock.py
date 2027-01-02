"""Read-only KDE screen-lock lifecycle. An uncertain lock state closes the rail."""

from PySide6.QtCore import QObject, SLOT, Slot
from PySide6.QtDBus import QDBus, QDBusConnection, QDBusMessage, QDBusServiceWatcher

SCREEN_SERVICE = "org.freedesktop.ScreenSaver"
KDE_SERVICE = "org.kde.screensaver"
SCREEN_PATH = "/ScreenSaver"


class KdeLockGuard(QObject):
    def __init__(self, disable, parent=None):
        super().__init__(parent)
        self.disable = disable
        self._closed = False
        self.watcher = None

    def start(self, bus=None, watcher_factory=QDBusServiceWatcher):
        # Subscribe before checking current state. Only the exact screen-locker
        # interface is observed; no keyboard, pointer, window list, or global drag hooks.
        bus = QDBusConnection.sessionBus() if bus is None else bus
        if not bus.isConnected():
            return False
        if not bus.connect(SCREEN_SERVICE, SCREEN_PATH, SCREEN_SERVICE, "ActiveChanged",
                           self, SLOT("activeChanged(bool)")):
            return False
        if not bus.connect(KDE_SERVICE, SCREEN_PATH, KDE_SERVICE, "AboutToLock",
                           self, SLOT("aboutToLock()")):
            return False
        self.watcher = watcher_factory(SCREEN_SERVICE, bus,
                                       QDBusServiceWatcher.WatchModeFlag.WatchForOwnerChange, self)
        self.watcher.addWatchedService(KDE_SERVICE)
        self.watcher.serviceOwnerChanged.connect(self.ownerChanged)
        # No D-Bus interface introspection (which could block on a broken service).
        query = QDBusMessage.createMethodCall(SCREEN_SERVICE, SCREEN_PATH, SCREEN_SERVICE, "GetActive")
        answer = bus.call(query, QDBus.CallMode.Block, 1000)
        args = answer.arguments()
        return (not self._closed and answer.type() == QDBusMessage.MessageType.ReplyMessage
                and len(args) == 1 and args[0] is False)

    def close_once(self, reason):
        if not self._closed:
            self._closed = True
            self.disable(reason)

    @Slot(bool)
    def activeChanged(self, active):
        if active:
            self.close_once("Session locked; drag edge disabled until explicitly reopened.")

    @Slot()
    def aboutToLock(self):
        self.close_once("Session is locking; drag edge disabled until explicitly reopened.")

    @Slot(str, str, str)
    def ownerChanged(self, service, old_owner, new_owner):
        if service in (SCREEN_SERVICE, KDE_SERVICE) and old_owner != new_owner:
            self.close_once("Screen-locker service changed; closing drag edge safely.")
