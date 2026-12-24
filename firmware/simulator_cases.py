"""Exercise actual debouncing, Zigbee endpoint and gesture callbacks in a sleepy-device simulator."""
import pytest
from client import StubProc
from conftest import Device

FRONT = "C2"  # User measured pin 22 on the QFN32 package.
UNUSED = "B6"
TOGGLE = (1, 0x0006, 0x02, b"")
OFF = (1, 0x0006, 0x00, b"")


@pytest.fixture
def remote():
    # First prototype assigned reset to PC2. Reject any saved copy of that profile.
    old = "ja5osu5g;TS004F-SB0;BC2u;SB6u;IC4i;BTB5;M;"
    with StubProc(cmd=["./build/sb0/stub_end_device"], device_config=old) as proc:
        dev = Device(proc)
        dev.set_network(1)
        dev.clear_events()
        yield dev


def sent(dev):
    dev.status()  # Synchronize with the simulator event stream.
    return [(c.ep, c.cluster, c.cmd, c.data) for c in dev.zcl_list_cmds()]


@pytest.mark.parametrize("ms", [60, 120, 800, 998, 999, 1000, 1001, 1999, 2000, 2001, 5000])
def test_cutoff(remote, ms):
    remote.press_button(FRONT)  # consumes 60 ms in the fixture
    assert sent(remote) == []
    remote.step_time(ms - 60)
    assert sent(remote) == ([OFF] if ms >= 1000 else [])
    remote.release_button(FRONT)
    remote.step_time(1500)
    assert sent(remote) == [OFF if ms >= 1000 else TOGGLE]
    assert remote.is_joined()


def test_hold_does_not_repeat_or_toggle_on_release(remote):
    remote.press_button(FRONT)
    remote.step_time(939)
    assert sent(remote) == []
    remote.step_time(1)
    assert sent(remote) == [OFF]
    for _ in range(5):
        remote.step_time(2000)
    remote.release_button(FRONT)
    assert sent(remote) == [OFF]
    remote.click_button(FRONT)
    assert sent(remote) == [OFF, TOGGLE]


def test_taps_never_trigger_front_factory_reset(remote):
    for _ in range(12):
        remote.click_button(FRONT)
    assert remote.is_joined()
    assert sent(remote) == [TOGGLE] * 12


def test_unassigned_pb6_neither_sends_nor_resets(remote):
    remote.set_gpio(UNUSED, 1)
    remote.click_button(UNUSED)
    remote.long_click_button(UNUSED, 3100)
    assert sent(remote) == []
    assert remote.is_joined()


def test_pc2_long_hold_keeps_pairing_and_next_tap(remote):
    remote.press_button("C2")
    for _ in range(30):
        remote.step_time(1000)
        assert remote.is_joined()
        assert sent(remote) == [OFF]
    remote.release_button("C2")
    assert sent(remote) == [OFF]
    remote.click_button("C2")
    assert sent(remote) == [OFF, TOGGLE]


def test_bounce(remote):
    for _ in range(5):
        remote.set_gpio(FRONT, 0)
        remote.step_time(5)
        remote.set_gpio(FRONT, 1)
        remote.step_time(5)
    remote.step_time(80)
    assert sent(remote) == []
    remote.click_button(FRONT)
    assert sent(remote) == [TOGGLE]


def test_unjoined_ignores_actions_and_does_not_replay(remote):
    remote.set_network(0)
    remote.click_button(FRONT)
    remote.long_click_button(FRONT)
    remote.press_button(FRONT)
    remote.set_network(1)
    remote.release_button(FRONT)
    assert sent(remote) == []


def test_lost_network_at_hold(remote):
    remote.press_button(FRONT)
    remote.set_network(0)
    remote.step_time(1500)
    remote.set_network(1)
    remote.release_button(FRONT)
    assert sent(remote) == []


def test_held_twice_is_absolute_off(remote):
    for _ in range(2):
        remote.long_click_button(FRONT, 1200)
    assert sent(remote) == [OFF, OFF]


def test_transient_loss_cancels_in_progress_press(remote):
    remote.press_button(FRONT)
    remote.set_network(0)
    remote.set_network(1)
    remote.release_button(FRONT)
    assert sent(remote) == []
    remote.click_button(FRONT)
    assert sent(remote) == [TOGGLE]


def test_device_identity_and_button_profile(remote):
    assert remote.read_zigbee_attr(1, 0, 4) == "ja5osu5g"
    assert remote.read_zigbee_attr(1, 0, 5) == "TS004F-SB0"
    assert int(remote.read_zigbee_attr(1, 0, 7)) == 3  # battery
    assert int(remote.read_zigbee_attr(1, 7, 0xff03)) == 1000
    assert remote.read_zigbee_attr(1, 0, 0xff00) == "ja5osu5g;TS004F-SB0;SC2u;M;"


def test_press_bounce_around_threshold(remote):
    remote.press_button(FRONT)
    remote.step_time(935)
    remote.set_gpio(FRONT, 1)  # release at 995 ms, not stable
    remote.step_time(10)
    remote.set_gpio(FRONT, 0)  # bounce back at 1005 ms
    remote.step_time(60)
    remote.release_button(FRONT)
    assert sent(remote) == [OFF]


@pytest.mark.parametrize("cluster,attr", [(0,0xff00), (0,0xff02), (7,0xff03), (7,0xff00), (7,0x10)])
def test_fixed_attributes(remote, cluster, attr):
    before = remote.read_zigbee_attr(1,cluster,attr)
    assert not remote.p.exec(f"zcl_write 1 0x{cluster:x} 0x{attr:x} 10").ok
    assert before == remote.read_zigbee_attr(1,cluster,attr)
    remote.click_button(FRONT)
    assert sent(remote) == [TOGGLE]


@pytest.mark.parametrize("pin", ["B1","B5","B7","C4","A7"])
def test_isolated_pins(remote, pin):
    remote.click_button(pin)
    remote.long_click_button(pin, 1500)
    assert remote.is_joined() and sent(remote) == []


def test_battery_sleep_profile(remote):
    assert remote.poll_rate_ms() == 500
    remote.step_time(10020)
    assert remote.poll_rate_ms() == 120000
    assert int(remote.read_zigbee_attr(1,1,0x20)) == 30
    remote.click_button(FRONT)
    assert sent(remote) == [TOGGLE]


def test_ignore_short_glitch(remote):
    remote.set_gpio(FRONT,0)
    remote.step_time(49)
    remote.set_gpio(FRONT,1)
    remote.step_time(1010)
    assert sent(remote) == []


def test_mixed_gestures(remote):
    import random
    rng = random.Random(101)
    expected = []
    for _ in range(100):
        ms = rng.choice([61,75,999,1000,1001,1850])
        remote.press_button(FRONT)
        remote.step_time(ms-60)
        remote.release_button(FRONT)
        expected.append(OFF if ms >= 1000 else TOGGLE)
        assert sent(remote) == expected

def reports(d, cluster):
    d.status()
    return [(int(e.payload['attr']),int(e.payload['value'])) for e in d._events
            if e.kind=='sb_report' and int(e.payload['cluster'])==cluster]


def test_reports_final_gestures_only(remote):
    remote.press_button(FRONT)
    assert reports(remote,18)==[]
    remote.release_button(FRONT)
    remote.click_button(FRONT)
    remote.long_click_button(FRONT,1600)
    assert reports(remote,18)==[(85,1),(85,1),(85,2)]
    assert sent(remote)==[TOGGLE,TOGGLE,OFF]


def test_service_window_no_gesture(remote):
    assert remote.status()['service']=='1'
    remote.step_time(12010)
    assert remote.status()['service']=='0'
    remote.set_gpio("B7",0)
    remote.step_time(200)
    assert remote.status()['service']=='1'
    remote.step_time(12010)
    assert remote.status()['service']=='0'
    remote.set_gpio("B7",1)
    assert remote.status()['service']=='0'
    assert not reports(remote,18) and not sent(remote)


@pytest.mark.parametrize('mv,v,p',[(0,255,255),(1700,255,255),(1900,19,0),(2450,25,90),(2850,29,170),(3300,33,200),(3700,255,255)])
def test_battery(remote,mv,v,p):
    remote.set_battery_voltage(mv)
    remote.step_time(2010)
    assert int(remote.read_zigbee_attr(1,1,32))==v
    assert int(remote.read_zigbee_attr(1,1,33))==p
    assert reports(remote,1)==([] if v==255 else [(32,v),(33,p)])
    assert not remote.p.exec("zcl_write 1 0x1 0x20 10").ok


def test_battery_intervals(remote):
    remote.step_time(2100)
    assert reports(remote,1)==[(32,30),(33,200)]
    remote.clear_events()
    for _ in range(29):
        remote.step_time(120000)
    assert not reports(remote,1)
    remote.step_time(120000)
    assert reports(remote,1)==[(32,30),(33,200)]
    remote.set_battery_voltage(2700)
    remote.step_time(120000)
    assert reports(remote,1)[-2:]==[(32,27),(33,140)]


def test_rejoin_announce_no_replay(remote):
    remote.set_network(0)
    remote.long_click_button(FRONT,1300)
    assert not sent(remote) and not reports(remote,18)
    remote.clear_events()
    remote.set_network(1)
    remote.step_time(40)
    remote.wait_for_announce()
    remote.click_button(FRONT)
    assert sent(remote)==[TOGGLE] and reports(remote,18)==[(85,1)]
