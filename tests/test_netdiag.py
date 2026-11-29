"""netdiag の純粋関数（整形・判定ロジック）のユニットテスト。

実行: python3 -m unittest discover -s tests -v
     または python3 tests/run_tests.py
"""
import json
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import netdiag
from netdiag import StageResult


def R(name, status):
    return StageResult(name, status, "detail")


class TestPingArgs(unittest.TestCase):
    def test_linux(self):
        args = netdiag.ping_args("192.168.1.1", "Linux", 5)
        self.assertEqual(args[0], "ping")
        self.assertIn("-c", args)
        self.assertEqual(args[-1], "192.168.1.1")

    def test_macos_timeout_is_milliseconds(self):
        args = netdiag.ping_args("192.168.1.1", "Darwin", 5)
        idx = args.index("-W")
        self.assertEqual(args[idx + 1], "5000")

    def test_windows(self):
        args = netdiag.ping_args("192.168.1.1", "Windows", 3)
        self.assertIn("-n", args)
        idx = args.index("-w")
        self.assertEqual(args[idx + 1], "3000")


class TestGatewayParsers(unittest.TestCase):
    def test_linux(self):
        out = "default via 192.168.1.1 dev wlan0 proto dhcp metric 600\n"
        self.assertEqual(netdiag.parse_gateway_linux(out), "192.168.1.1")

    def test_linux_none(self):
        self.assertIsNone(netdiag.parse_gateway_linux("10.0.0.0/24 dev eth0\n"))

    def test_macos(self):
        out = "   route to: default\n    gateway: 192.168.0.1\n"
        self.assertEqual(netdiag.parse_gateway_macos(out), "192.168.0.1")

    def test_windows_en(self):
        out = "   Default Gateway . . . . . . . . . : 192.168.1.1\n"
        self.assertEqual(netdiag.parse_gateway_windows(out), "192.168.1.1")

    def test_windows_ja(self):
        out = "   デフォルト ゲートウェイ . . . . . . . : 192.168.11.1\n"
        self.assertEqual(netdiag.parse_gateway_windows(out), "192.168.11.1")

    def test_windows_none(self):
        self.assertIsNone(netdiag.parse_gateway_windows("何もなし\n"))


class TestUsableIpv4(unittest.TestCase):
    def test_normal(self):
        self.assertTrue(netdiag.is_usable_ipv4("192.168.1.10"))

    def test_loopback(self):
        self.assertFalse(netdiag.is_usable_ipv4("127.0.0.1"))

    def test_apipa(self):
        self.assertFalse(netdiag.is_usable_ipv4("169.254.1.2"))

    def test_empty(self):
        self.assertFalse(netdiag.is_usable_ipv4(""))
        self.assertFalse(netdiag.is_usable_ipv4(None))


class TestJudge(unittest.TestCase):
    def test_all_ok(self):
        rs = [R("link", "ok"), R("gateway", "ok"), R("dns", "ok"), R("https", "ok")]
        self.assertIn("問題は見当たりません", netdiag.judge(rs))

    def test_link_ng(self):
        rs = [R("link", "ng"), R("gateway", "unknown"), R("dns", "ng"), R("https", "ng")]
        self.assertIn("IPアドレスが付いていません", netdiag.judge(rs))

    def test_gateway_ng(self):
        rs = [R("link", "ok"), R("gateway", "ng"), R("dns", "ng"), R("https", "ng")]
        self.assertIn("ゲートウェイ", netdiag.judge(rs))

    def test_dns_only_ng(self):
        rs = [R("link", "ok"), R("gateway", "ok"), R("dns", "ng"), R("https", "ng")]
        self.assertIn("DNS", netdiag.judge(rs))

    def test_https_only_ng(self):
        rs = [R("link", "ok"), R("gateway", "ok"), R("dns", "ok"), R("https", "ng")]
        self.assertIn("HTTPS", netdiag.judge(rs))


class TestExitCode(unittest.TestCase):
    def test_all_ok_zero(self):
        rs = [R("link", "ok"), R("gateway", "ok")]
        self.assertEqual(netdiag.exit_code_for(rs), 0)

    def test_any_ng_one(self):
        rs = [R("link", "ok"), R("dns", "ng")]
        self.assertEqual(netdiag.exit_code_for(rs), 1)

    def test_all_unknown_two(self):
        rs = [R("gateway", "unknown"), R("dns", "error")]
        self.assertEqual(netdiag.exit_code_for(rs), 2)

    def test_empty_two(self):
        self.assertEqual(netdiag.exit_code_for([]), 2)


class TestFormat(unittest.TestCase):
    def test_text_contains_verdict(self):
        rs = [R("link", "ok")]
        out = netdiag.format_text(rs, "所見テスト")
        self.assertIn("所見テスト", out)
        self.assertIn("netdiag", out)

    def test_json_structure(self):
        rs = [StageResult("dns", "ok", "解決OK", {"ips": ["93.184.216.34"]})]
        payload = json.loads(netdiag.format_json(rs, "v", 0))
        self.assertEqual(payload["tool"], "netdiag")
        self.assertEqual(payload["stages"][0]["stage"], "dns")
        self.assertEqual(payload["stages"][0]["data"]["ips"], ["93.184.216.34"])
        self.assertEqual(payload["exit_code"], 0)


if __name__ == "__main__":
    unittest.main()
