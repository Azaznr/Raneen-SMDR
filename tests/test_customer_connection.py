"""Customer-experience connection fixes (field case 2026-12-27):
service Running, listening, zero calls because Windows classified
the LAN as Public and the installer rule was private/domain only.
A non-technical customer must never need to know what a firewall
profile is."""
import pathlib

from raneen_smdr.firewall import (ensure_firewall, netsh_commands,
                                  parse_network_profiles,
                                  repair_script)
from raneen_smdr.ui.i18n import STRINGS

ROOT = pathlib.Path(__file__).resolve().parents[1]


def test_installer_rules_cover_public_profile():
    iss = (ROOT / "packaging" / "installer.iss").read_text()
    assert "profile=private,domain" not in iss
    assert iss.count("profile=any") >= 2
    assert 'name=""Raneen SMDR Port""' in iss
    assert "localport=7082,9000" in iss
    assert "remoteip=localsubnet" in iss
    # uninstall removes both rules
    assert iss.count('delete rule name="Raneen SMDR') >= 2


def test_netsh_commands_scoped_and_all_profiles():
    cmds = netsh_commands(7082, r"C:\App\service\RaneenSMDRCollector.exe")
    flat = [" ".join(c) for c in cmds]
    adds = [c for c in flat if " add " in c]
    assert len(adds) == 2
    assert all("profile=any" in c for c in adds)
    assert any("program=C:\\App\\service\\RaneenSMDRCollector.exe" in c
               for c in adds)
    assert any("localport=7082,9000" in c
               and "remoteip=localsubnet" in c for c in adds)
    # port change is included alongside the standard ports
    cmds = netsh_commands(7777)
    assert any("localport=7082,7777,9000" in " ".join(c) for c in cmds)


def test_ensure_firewall_reports_denied_honestly():
    ok = ensure_firewall(7082, "x.exe", runner=lambda cmd: 0)
    assert ok == {"ok": True, "reason": "rules_applied"}
    denied = ensure_firewall(7082, "x.exe", runner=lambda cmd: 1)
    assert denied["ok"] is False


def test_parse_network_profiles_public():
    out = ("Name : Network\nInterfaceAlias : Wi-Fi\n"
           "NetworkCategory : Public\nIPv4Connectivity : Internet\n")
    profiles = parse_network_profiles(out)
    assert profiles[0]["NetworkCategory"] == "Public"
    assert profiles[0]["InterfaceAlias"] == "Wi-Fi"


def test_repair_script_contains_both_rules():
    script = repair_script(7082, r"C:\App\RaneenSMDRCollector.exe")
    assert 'name="Raneen SMDR Collector"' in script
    assert 'name="Raneen SMDR Port"' in script
    assert "profile=any" in script


def test_diagnosis_strings_both_languages():
    for lang in ("ar", "en"):
        for key in ("avaya_values_title", "avaya_values_body",
                    "copy_avaya_values", "group_diagnosis",
                    "diagnosis_waiting", "diagnosis_public_network",
                    "repair_connection", "repair_started",
                    "repair_failed"):
            assert STRINGS[lang][key], (lang, key)
    assert "{ip}" in STRINGS["ar"]["diagnosis_waiting"]
    assert "Merge" in STRINGS["ar"]["diagnosis_waiting"]


def test_ui_wiring_present():
    ui = (ROOT / "src/raneen_smdr/ui/main_window.py").read_text()
    assert "setup_avaya_values" in ui       # wizard copyable values
    assert "_render_diagnosis" in ui        # guided checklist
    assert "launch_elevated_repair" in ui   # one-click repair
    assert 'status.get("frames_received")' in ui
