#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Disposable private notification portal receiver on the CI session bus."""
import dbus
import dbus.service
import dbus.lowlevel
import os
import re
from dbus.mainloop.glib import DBusGMainLoop
from gi.repository import GLib, Gio

DBusGMainLoop(set_as_default=True)
bus=dbus.SessionBus()
untrusted=dbus.bus.BusConnection(os.environ["DBUS_SESSION_BUS_ADDRESS"])
SERVICE="org.freedesktop.portal.Desktop"
PATH="/org/freedesktop/portal/desktop"
IFACE="org.freedesktop.portal.Notification"
PROPS="org.freedesktop.DBus.Properties"
name=dbus.service.BusName(SERVICE,bus=bus,do_not_queue=True)


class Portal(dbus.service.Object):
    def __init__(self):
        super().__init__(bus,PATH)
        self.active={}
        self.history=[]
        self.removed=[]
        self.fail_next=False
        self.failed=0
        self.deny_next=False
        self.denied=0
        self.tested=0
        self.invalid=False
        self.lumo_baseline=None
        self.calls=0

    @dbus.service.method(PROPS,in_signature="ss",out_signature="v")
    def Get(self,interface,prop):
        if interface==IFACE and prop=="version":
            return dbus.UInt32(1)
        raise dbus.exceptions.DBusException("Unsupported fixture property")

    @dbus.service.method(IFACE,in_signature="sa{sv}",out_signature="")
    def AddNotification(self,ident,payload):
        self.calls+=1
        if str(payload.get("title",""))=="PDesktop notification test":
            icon=payload.get("icon")
            valid=(set(payload)=={"title","body","icon"} and str(payload.get("body"))=="Desktop notification test; no account data." and isinstance(icon,dbus.Struct) and len(icon)==2 and str(icon[0])=="themed" and list(icon[1])==["io.github.izbhle.pdesktop.Dev.calendar"])
            if not valid:
                self.invalid=True
                raise dbus.exceptions.DBusException("Unexpected test payload")
            self.tested+=1
            self.active[str(ident)]="Test"
            print("Fixture accepted explicit local desktop test with no account data.",flush=True)
            return
        service={"PDesktop Mail":"Mail","PDesktop Calendar":"Calendar"}.get(str(payload.get("title","")))
        expected_body="New mail notification" if service=="Mail" else "Calendar notification"
        icon=f"io.github.izbhle.pdesktop.Dev.{str(service).lower()}"
        buttons=payload.get("buttons",[])
        wire_icon=payload.get("icon")
        icon_valid=(isinstance(wire_icon,dbus.Struct) and len(wire_icon)==2 and str(wire_icon[0])=="themed" and isinstance(wire_icon[1],dbus.Array) and list(wire_icon[1])==[icon])
        if icon_valid:
            # GThemedIcon exposes its original supplied names separately
            # from native lookup names, which include a symbolic fallback.
            serialized=GLib.Variant('(sv)',('themed',GLib.Variant('as',[icon])))
            native_icon=Gio.Icon.deserialize(serialized)
            icon_valid=(isinstance(native_icon,Gio.ThemedIcon) and list(native_icon.get_property("names"))==[icon] and list(native_icon.get_names()) in ([icon],[icon,icon+"-symbolic"]))
        valid=(service is not None and
               re.fullmatch(r"[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}",str(ident)) and
               set(payload)=={"title","body","icon","default-action","buttons"} and
               str(payload.get("body"))==expected_body and icon_valid and
               str(payload.get("default-action"))=="open" and len(buttons)==1 and
               dict(buttons[0])=={"label":"Dismiss","action":"dismiss"} and
               str(ident) not in [i for i,_ in self.history])
        if not valid:
            self.invalid=True
            print("Fixture portal rejected unexpected payload (content omitted):",
                  "icon-struct",isinstance(wire_icon,dbus.Struct),"icon-shape",icon_valid,
                  "keys-exact",set(payload)=={"title","body","icon","default-action","buttons"},
                  "service-known",service is not None,"buttons-shape",len(buttons)==1,flush=True)
            raise dbus.exceptions.DBusException("Unexpected notification payload")
        if self.deny_next:
            self.deny_next=False
            self.denied+=1
            raise dbus.exceptions.DBusException('Showing notifications is not allowed',name='org.freedesktop.portal.Error.NotAllowed')
        if self.fail_next:
            self.fail_next=False
            self.failed+=1
            raise dbus.exceptions.DBusException("Expected fixture presenter failure")
        self.active[str(ident)]=service
        self.history.append((str(ident),service))
        print(f"Fixture portal accepted generic {service} payload; opaque ID and local icon/actions verified.",flush=True)

    @dbus.service.method(IFACE,in_signature="s",out_signature="")
    def RemoveNotification(self,ident):
        self.calls+=1
        if ident in self.active:
            del self.active[str(ident)]
            self.removed.append(str(ident))
        if not self.active and len(self.history)>=6 and not self.invalid and self.failed:
            print("Fixture portal verified final withdrawal and no active notices.",flush=True)

    @dbus.service.signal(IFACE,signature="ssav")
    def ActionInvoked(self,ident,action,parameters):
        pass

    @dbus.service.method(IFACE,in_signature="",out_signature="b")
    def FixtureCheckReplacement(self):
        valid=(not self.invalid and len(self.active)==2 and sorted(self.active.values())==["Calendar","Mail"]
               and len([i for i,s in self.history if s=="Mail"])==2 and len(self.removed)>=1)
        if valid: print("Fixture portal verified same-tag replacement and independent services.",flush=True)
        return valid

    @dbus.service.method(IFACE,in_signature="s",out_signature="b")
    def FixtureUntrusted(self,service):
        ident=next((i for i,s in self.active.items() if s==service),None)
        if not ident:return False
        msg=dbus.lowlevel.SignalMessage(PATH,IFACE,"ActionInvoked")
        msg.append(ident,"open",dbus.Array([],signature="v"),signature="ssav")
        untrusted.send_message(msg)
        return True

    @dbus.service.method(IFACE,in_signature="ssb",out_signature="b")
    def FixtureAction(self,service,action,stale):
        ident=next((i for i,s in reversed(self.history) if s==service and ((i not in self.active) if stale else (i in self.active))),None)
        if not ident:return False
        GLib.idle_add(lambda:(self.ActionInvoked(ident,action,dbus.Array([],signature="v")),False)[1])
        return True

    @dbus.service.method(IFACE,in_signature="",out_signature="b")
    def FixtureFailNext(self):
        self.fail_next=True
        return True

    @dbus.service.method(IFACE,in_signature="",out_signature="b")
    def FixtureLumoBegin(self):
        if self.active or self.invalid:
            return False
        self.lumo_baseline=self.calls
        return True

    @dbus.service.method(IFACE,in_signature="",out_signature="b")
    def FixtureLumoCheck(self):
        result=self.lumo_baseline is not None and self.calls==self.lumo_baseline and not self.active and not self.invalid
        if result: print("Fixture portal verified no Lumo AddNotification or RemoveNotification calls.",flush=True)
        return result

    @dbus.service.method(IFACE,in_signature="",out_signature="b")
    def FixtureTestObserved(self):
        return self.tested==1 and not self.invalid

    @dbus.service.method(IFACE,in_signature="",out_signature="b")
    def FixtureDenyNext(self):
        self.deny_next=True
        return True

    @dbus.service.method(IFACE,in_signature="",out_signature="b")
    def FixtureDenialObserved(self):
        return self.denied==1 and not self.invalid

    @dbus.service.method(IFACE,in_signature="",out_signature="b")
    def FixtureFailureObserved(self):
        return self.failed==1 and not self.invalid

p=Portal()
print("Fixture notification portal ready.",flush=True)
GLib.MainLoop().run()
