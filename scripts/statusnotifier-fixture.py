#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Disposable StatusNotifier watcher/host for local, no-network CI only."""
import dbus
import hashlib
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
        self.inspect_pending = False
        self.icon_hashes = {}
        self.mail_base = None
        self.mail_mark = False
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
    def FixtureVerified(self):
        return len(self.items) == 2 and tuple(sorted(self.items)) in self.verified

    @dbus.service.method(IFACE, in_signature="", out_signature="b")
    def FixtureMailMark(self):
        return self.mail_mark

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
        # Never synchronously ask the client's Qt GUI thread for item
        # properties while that thread may be calling this watcher. A
        # synchronous cross-call can starve both participants.
        if self.inspect_pending:
            return True
        self.inspect_pending = True
        generation = tuple(sorted(self.items))
        labels = set()
        def finish():
            self.inspect_pending = False
        def error(*_):
            finish()
        def inspect_item(index):
            if tuple(sorted(self.items)) != generation:
                finish()
                return
            if index == len(generation):
                if labels == {"PDesktop Mail", "PDesktop Calendar"} and len(set(self.icon_hashes.values()))==2:
                    if generation not in self.verified:
                        self.verified.add(generation)
                        print("Fixture host verified two distinct registered tray items and four service actions each.", flush=True)
                    if self.cycled and self.removed:
                        print("Fixture host verified independent removal and renewed registration.", flush=True)
                finish()
                return
            service = generation[index]
            proxy = bus.get_object(service, "/StatusNotifierItem", introspect=False)
            props = dbus.Interface(proxy, PROPS)
            def got_tooltip(tooltip):
                label = str(tooltip[2]).split(" — ", 1)[0]
                if label not in ("PDesktop Mail", "PDesktop Calendar"):
                    finish()
                    return
                name = label.removeprefix("PDesktop ")
                def got_menu(path):
                    menu = dbus.Interface(bus.get_object(service, str(path), introspect=False),
                                          "com.canonical.dbusmenu")
                    def got_layout(_, layout):
                        def labels_of(node):
                            _, attrs, children = node
                            yield str(attrs.get("label", "")).replace("_", "").replace("&", "")
                            for child in children:
                                yield from labels_of(child)
                        actions = set(labels_of(layout))
                        if not {f"Show {name}", f"Hide {name}", f"Stop {name}", "Quit suite"} <= actions:
                            finish()
                            return
                        labels.add(label)
                        inspect_item(index + 1)
                    menu.GetLayout(0, -1, ["label"], timeout=1,
                                   reply_handler=got_layout, error_handler=error)
                def got_icon(images):
                    if not images or any(int(w)<=0 or int(h)<=0 or len(raw)!=int(w)*int(h)*4 for w,h,raw in images):
                        finish();return
                    digest=hashlib.sha256(b"".join(bytes(raw) for w,h,raw in images)).hexdigest()
                    self.icon_hashes[label]=digest
                    if label=="PDesktop Mail":
                        if "new notification" in str(tooltip[2]):
                            self.mail_mark=self.mail_base is not None and digest!=self.mail_base
                        else:
                            self.mail_base=digest
                            self.mail_mark=False
                    props.Get(ITEM, "Menu", timeout=1, reply_handler=got_menu, error_handler=error)
                props.Get(ITEM,"IconPixmap",timeout=1,reply_handler=got_icon,error_handler=error)
            props.Get(ITEM, "ToolTip", timeout=1, reply_handler=got_tooltip, error_handler=error)
        inspect_item(0)
        return True


watcher = Watcher()
print("Fixture StatusNotifier watcher/host ready.", flush=True)
GLib.MainLoop().run()
