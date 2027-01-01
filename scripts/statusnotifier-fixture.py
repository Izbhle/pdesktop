#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Disposable StatusNotifier watcher/host for local, no-network CI only."""
import dbus
import dbus.service
from dbus.mainloop.glib import DBusGMainLoop
from gi.repository import GLib

IFACE = "org.kde.StatusNotifierWatcher"
PROPS = "org.freedesktop.DBus.Properties"
ITEM = "org.kde.StatusNotifierItem"
DBusGMainLoop(set_as_default=True)
bus = dbus.SessionBus()


class Watcher(dbus.service.Object):
    def __init__(self):
        super().__init__(bus, "/StatusNotifierWatcher")
        self.items = set()
        self.cycled = False
        self.verified = set()
        self.removed = False
        self.last_count = 0
        self.acquire()
        bus.add_signal_receiver(self.owner_changed, signal_name="NameOwnerChanged",
                                dbus_interface="org.freedesktop.DBus")
        GLib.timeout_add(200, self.inspect)

    def acquire(self):
        if bus.request_name(IFACE, dbus.bus.NAME_FLAG_DO_NOT_QUEUE) != dbus.bus.REQUEST_NAME_REPLY_PRIMARY_OWNER:
            raise RuntimeError("Fixture watcher name already in use")
        self.StatusNotifierHostRegistered()
        return False

    @dbus.service.method(IFACE, in_signature="s", out_signature="", sender_keyword="sender")
    def RegisterStatusNotifierItem(self, service, sender=None):
        if service != sender or not service.startswith(":"):
            raise dbus.exceptions.DBusException("Fixture accepts exact caller unique name only")
        self.items.add(str(service))
        self.StatusNotifierItemRegistered(service)

    @dbus.service.method(IFACE, in_signature="s", out_signature="")
    def RegisterStatusNotifierHost(self, service):
        self.StatusNotifierHostRegistered()

    @dbus.service.method(PROPS, in_signature="ss", out_signature="v")
    def Get(self, interface, prop):
        if interface != IFACE:
            raise dbus.exceptions.DBusException("Unknown interface")
        values = {
            "IsStatusNotifierHostRegistered": dbus.Boolean(True),
            "ProtocolVersion": dbus.Int32(0),
            "RegisteredStatusNotifierItems": dbus.Array(sorted(self.items), signature="s"),
        }
        if prop not in values:
            raise dbus.exceptions.DBusException("Unknown property")
        return values[prop]

    @dbus.service.method(PROPS, in_signature="s", out_signature="a{sv}")
    def GetAll(self, interface):
        return {key: self.Get(interface, key) for key in
                ("IsStatusNotifierHostRegistered", "ProtocolVersion", "RegisteredStatusNotifierItems")}

    @dbus.service.signal(IFACE, signature="s")
    def StatusNotifierItemRegistered(self, service):
        pass

    @dbus.service.signal(IFACE, signature="s")
    def StatusNotifierItemUnregistered(self, service):
        pass

    @dbus.service.signal(IFACE, signature="")
    def StatusNotifierHostRegistered(self):
        pass

    @dbus.service.method(IFACE, in_signature="", out_signature="b")
    def FixtureCycle(self):
        if self.cycled or len(self.items) != 2 or not self.verified:
            return False
        self.cycled = True
        GLib.idle_add(self.lose)
        return True

    def lose(self):
        bus.release_name(IFACE)
        self.items.clear()
        GLib.timeout_add(2200, self.acquire)
        return False

    def owner_changed(self, name, old, new):
        if name in self.items and old and not new:
            before=len(self.items)
            self.items.remove(str(name))
            if self.cycled and before==2:
                self.removed=True
                print("Fixture host observed one service unregister independently.",flush=True)
            self.StatusNotifierItemUnregistered(name)

    def inspect(self):
        if len(self.items) == 1 and self.last_count == 2 and self.cycled:
            self.removed = True
            print("Fixture host observed one service unregister independently.", flush=True)
        self.last_count = len(self.items)
        if len(self.items) != 2:
            return True
        labels = set()
        try:
            for service in sorted(self.items):
                proxy = bus.get_object(service, "/StatusNotifierItem", introspect=False)
                props = dbus.Interface(proxy, PROPS)
                tooltip = props.Get(ITEM, "ToolTip", timeout=1)
                label = str(tooltip[2])
                label=label.split(" — ",1)[0]
                if label not in ("PDesktop Mail", "PDesktop Calendar"):
                    return True
                name = label.removeprefix("PDesktop ")
                menu_path = str(props.Get(ITEM, "Menu", timeout=1))
                menu = dbus.Interface(bus.get_object(service, menu_path, introspect=False),
                                      "com.canonical.dbusmenu")
                _, layout = menu.GetLayout(0, -1, ["label"], timeout=1)
                def labels_of(node):
                    _, attrs, children = node
                    yield str(attrs.get("label", "")).replace("_", "").replace("&", "")
                    for child in children:
                        yield from labels_of(child)
                actions = set(labels_of(layout))
                if not {f"Show {name}", f"Hide {name}", f"Stop {name}", "Quit suite"} <= actions:
                    return True
                labels.add(label)
        except dbus.DBusException:
            return True
        if labels == {"PDesktop Mail", "PDesktop Calendar"}:
            generation = tuple(sorted(self.items))
            if generation not in self.verified:
                self.verified.add(generation)
                print("Fixture host verified two distinct registered tray items and four service actions each.", flush=True)
        if self.cycled and self.removed and labels == {"PDesktop Mail", "PDesktop Calendar"}:
            print("Fixture host verified independent removal and renewed registration.", flush=True)
        return True


watcher = Watcher()
print("Fixture StatusNotifier watcher/host ready.", flush=True)
GLib.MainLoop().run()
