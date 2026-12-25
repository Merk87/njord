"""Which network this computer is on, read from the system's own commands, and whether it is home."""

from pathlib import Path

from njord.sharing.network import (
    HomeNetwork,
    current_network,
    parse_arp,
    parse_macos_default_route,
    parse_macos_ifconfig,
    parse_windows_routes,
    same_home,
)

FIXTURES = Path(__file__).parent / "fixtures" / "network"
ROUTER = "02:00:5e:10:00:01"
SCUTIL_GLOBAL = "show State:/Network/Global/IPv4\n"
SCUTIL_SERVICE = "show State:/Network/Service/11111111-2222-3333-4444-555555555555/IPv4\n"


def text(name: str) -> str:
    return (FIXTURES / name).read_text()


def test_the_macos_default_route_gives_the_gateway_and_interface():
    assert parse_macos_default_route(text("macos_route.txt")) == ("192.168.1.1", "en0")


def test_macos_ifconfig_gives_the_address_and_prefix():
    assert parse_macos_ifconfig(text("macos_ifconfig.txt")) == ("192.168.1.20", 24)


def test_windows_routes_give_the_gateway_address_and_prefix():
    assert parse_windows_routes(text("windows_route.txt")) == ("192.168.1.1", "192.168.1.20", 24)


def test_arp_gives_the_routers_hardware_address_on_both_systems():
    assert parse_arp(text("macos_arp.txt"), "192.168.1.1") == ROUTER  # macOS drops leading zeros
    assert parse_arp(text("windows_arp.txt"), "192.168.1.1") == ROUTER
    assert parse_arp(text("windows_arp.txt"), "192.168.1.9") is None


def test_current_network_on_macos_combines_the_commands():
    answers = {
        ("route", "-n", "get", "default"): text("macos_route.txt"),
        ("ifconfig", "en0"): text("macos_ifconfig.txt"),
        ("arp", "-an"): text("macos_arp.txt"),
    }

    def run(args, stdin=None):  # the system's own record says nothing: the ARP table is read
        return "" if args[0] == "scutil" else answers[tuple(args)]

    net = current_network(run=run, system="Darwin")
    assert net == HomeNetwork(address="192.168.1.20", prefix=24, gateway_mac=ROUTER)


def test_current_network_on_windows_combines_the_commands():
    answers = {
        ("route", "print", "-4"): text("windows_route.txt"),
        ("arp", "-a", "192.168.1.1"): text("windows_arp.txt"),
    }
    net = current_network(run=lambda args: answers[tuple(args)], system="Windows")
    assert net == HomeNetwork(address="192.168.1.20", prefix=24, gateway_mac=ROUTER)


def test_no_network_is_none_not_an_error():
    def offline(args, stdin=None):
        raise OSError("no route")

    assert current_network(run=offline, system="Darwin") is None
    assert current_network(run=lambda args: "", system="Windows") is None


def test_another_network_with_the_same_range_is_not_home():
    home = HomeNetwork("192.168.1.20", 24, ROUTER)
    cafe = HomeNetwork("192.168.1.57", 24, "02:00:5e:99:99:99")
    assert not same_home(home, cafe)


def test_home_is_home_when_only_the_address_changes():
    home = HomeNetwork("192.168.1.20", 24, ROUTER)
    assert same_home(home, HomeNetwork("192.168.1.31", 24, ROUTER))
    assert not same_home(home, HomeNetwork("10.0.0.5", 8, ROUTER))


def test_an_expired_router_entry_is_refreshed_with_a_nudge_and_read_again():
    arp = iter(
        ["? (192.168.1.9) at 2:0:5e:0:0:9 on en0 ifscope [ethernet]\n", text("macos_arp.txt")]
    )
    answers = {
        ("route", "-n", "get", "default"): text("macos_route.txt"),
        ("ifconfig", "en0"): text("macos_ifconfig.txt"),
    }
    nudged = []

    def run(args, stdin=None):
        if args[0] == "scutil":
            return ""
        return next(arp) if args[0] == "arp" else answers[tuple(args)]

    net = current_network(run=run, system="Darwin", nudge=nudged.append, wait=0)
    assert nudged == ["192.168.1.1"]
    assert net == HomeNetwork(address="192.168.1.20", prefix=24, gateway_mac=ROUTER)


def test_windows_in_another_language_is_read_too():
    assert parse_windows_routes(text("windows_route_es.txt")) == ("192.168.1.1", "192.168.1.20", 24)
    assert parse_arp(text("windows_arp_es.txt"), "192.168.1.1") == ROUTER


def test_console_output_in_the_windows_code_page_is_decoded_not_refused():
    from njord.sharing.network import decode_output

    raw = "Dirección física  dinámico 192.168.1.1".encode("cp850")
    out = decode_output(raw, "Windows")
    assert "192.168.1.1" in out


def macos_answers(service: str) -> dict:
    return {
        ("route", "-n", "get", "default"): text("macos_route.txt"),
        ("ifconfig", "en0"): text("macos_ifconfig.txt"),
        ("scutil", SCUTIL_GLOBAL): text("macos_scutil_global.txt"),
        ("scutil", SCUTIL_SERVICE): service,
        ("arp", "-an"): text("macos_arp.txt"),
    }


def test_macos_takes_the_routers_address_from_the_system_not_the_arp_table():
    """The packaged app saw an empty ARP table (2026-12-06): macOS hides it from apps without Local
    Network access. Its own record of the connection, with the router's address, is not hidden."""
    answers = macos_answers(text("macos_scutil_service.txt"))
    nudged = []

    def run(args, stdin=None):
        assert args[0] != "arp", "the ARP table is not needed"
        return answers[(*args, stdin) if stdin else tuple(args)]

    net = current_network(run=run, system="Darwin", nudge=nudged.append, wait=0)
    assert net == HomeNetwork(address="192.168.1.20", prefix=24, gateway_mac=ROUTER)
    assert nudged == []


def test_the_systems_record_counts_only_for_the_default_router():
    service = (
        text("macos_scutil_service.txt")
        .replace("ARPResolvedIPAddress : 192.168.1.1", "ARPResolvedIPAddress : 192.168.1.254")
        .replace(ROUTER, "02:00:5e:99:99:99")
    )
    answers = macos_answers(service)
    net = current_network(
        run=lambda args, stdin=None: answers[(*args, stdin) if stdin else tuple(args)],
        system="Darwin",
    )
    assert net == HomeNetwork(address="192.168.1.20", prefix=24, gateway_mac=ROUTER)  # from arp
