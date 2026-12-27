from services.bluetooth_service import address_of, kind_of


def device(name="Buds", battery=80, id="A"):
    return {"id": id, "name": name, "kind": "headphones", "battery": battery}


def test_ids_and_kinds():
    assert address_of("Bluetooth#Bluetooth00:1a:7d:da:71:13-94:db:56:01:02:0f") == "94DB5601020F"
    assert address_of("BluetoothLE#BluetoothLE00:1a:7d:da:71:13-c8:aa:bb:cc:dd:ee") == "C8AABBCCDDEE"
    assert address_of("USB#1") == ""
    assert kind_of("Anything", 4, 6) == "headphones" and kind_of("Anything", 5, 0x10) == "keyboard"
    assert kind_of("Anything", 5, 0x20) == "mouse" and kind_of("Anything", 2, 3) == "phone"
    assert kind_of("Galaxy Buds2 Pro") == "headphones" and kind_of("Xbox Wireless Controller") == "gamepad"
    assert kind_of("MX Master 3S") == "mouse" and kind_of("Thing 5") == "bluetooth"


def test_connect_and_disconnect_alerts_wait_for_a_second_scan(island):
    b, shown = island.hub.bluetooth, []
    island.hub.alerts.show.connect(lambda a: shown.append((a["title"], a["subtitle"])))
    b.publish([device("Mouse", 70, "M")])
    assert not shown and len(b.devices) == 1  # it was connected before the island started
    b.publish([device("Mouse", 70, "M"), device()])
    assert not shown
    b.publish([device("Mouse", 70, "M"), device()])
    assert shown == [("Buds", "Connected, battery 80%")]
    b.publish([device("Mouse", 70, "M")])
    assert len(b.devices) == 2 and len(shown) == 1
    b.publish([device("Mouse", 70, "M")])
    assert shown[-1] == ("Buds", "Disconnected") and len(b.devices) == 1


def test_a_low_battery_is_told_once_at_each_level(island):
    b, shown = island.hub.bluetooth, []
    island.hub.alerts.show.connect(lambda a: shown.append(a["subtitle"]))
    for level in (30, 21, 20, 19, 20, 11, 10, 9, None, 9, 60, 20):
        b.publish([device(battery=level)])
    assert shown == ["20% left", "10% left", "20% left"]


def test_alerts_can_be_turned_off(island):
    b = island.hub.bluetooth
    b.config.set("bluetooth_alerts", False)
    b.config.set("bluetooth_battery_alerts", False)
    for found in ([], [device(battery=5)], [device(battery=5)], [], []):
        b.publish(found)
    assert not b.alerts.history and not b.devices


def test_the_panel_and_the_bubble(island):
    from ui import compact
    hub = island.hub
    hub.system.stats = {}
    hub.bluetooth.publish([device(battery=15), device("Keys", None, "K")])
    hub.alerts.mark_read()  # unread alerts come before batteries
    assert compact.bubbles(hub)["right"]["module"] == "devices"
    island.expand("devices")
    island.finish()
    assert island.modules["devices"].busy()
    island.grab()
