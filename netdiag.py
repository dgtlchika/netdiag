#!/usr/bin/env python3
"""netdiag - Wi-Fi / ネットワーク「つながらない」の段階切り分けCLI。

読み取り専用：設定変更は一切しません。各段階を順にチェックし、
どこで詰まっているかの所見（日本語）を出します。

Stages:
  1. リンク      : 端末にIPアドレスが付いているか
  2. ゲートウェイ: デフォルトゲートウェイへ ping が通るか
  3. DNS         : 名前解決ができるか
  4. 外部到達性  : HTTPS で外部サイトへ届くか
  5. 所見        : 上記の組み合わせから切り分け結果を提示

Exit codes: 0 = 全段OK, 1 = 一部失敗, 2 = 実行不能
Python 標準ライブラリのみ。Linux / Termux / macOS / Windows 対応。
"""

import argparse
import http.client
import json
import platform
import re
import socket
import subprocess
import sys
from dataclasses import dataclass, field

VERSION = "0.1.0"
DNS_TARGET = "example.com"
HTTPS_HOST = "example.com"

STATUS_OK = "ok"
STATUS_NG = "ng"
STATUS_UNKNOWN = "unknown"
STATUS_ERROR = "error"

STATUS_LABEL = {
    STATUS_OK: "OK",
    STATUS_NG: "NG",
    STATUS_UNKNOWN: "未確認",
    STATUS_ERROR: "エラー",
}


@dataclass
class StageResult:
    name: str
    status: str
    detail: str
    data: dict = field(default_factory=dict)

    def to_dict(self):
        return {
            "stage": self.name,
            "status": self.status,
            "detail": self.detail,
            "data": self.data,
        }


# ---------------------------------------------------------------- pure helpers

def ping_args(host, system, timeout_sec):
    """OSごとの ping コマンド引数を返す（純粋関数）。"""
    if system == "Windows":
        return ["ping", "-n", "1", "-w", str(int(timeout_sec * 1000)), host]
    if system == "Darwin":
        # macOS の -W はミリ秒
        return ["ping", "-c", "1", "-W", str(int(timeout_sec * 1000)), host]
    # Linux / Termux など: -W は秒
    return ["ping", "-c", "1", "-W", str(max(1, int(timeout_sec))), host]


def parse_gateway_linux(text):
    """`ip route show default` の出力からゲートウェイIPを取り出す。"""
    m = re.search(r"default\s+via\s+(\d{1,3}(?:\.\d{1,3}){3})", text or "")
    return m.group(1) if m else None


def parse_gateway_macos(text):
    """`route -n get default` の出力からゲートウェイIPを取り出す。"""
    m = re.search(r"gateway:\s*(\d{1,3}(?:\.\d{1,3}){3})", text or "")
    return m.group(1) if m else None


def parse_gateway_windows(text):
    """`ipconfig` の出力からデフォルトゲートウェイを取り出す（日英両対応）。"""
    for line in (text or "").splitlines():
        if "Gateway" in line or "ゲートウェイ" in line:
            m = re.search(r"(\d{1,3}(?:\.\d{1,3}){3})\s*$", line.strip())
            if m:
                return m.group(1)
    return None


def is_usable_ipv4(ip):
    """ループバック等を除く、実際に使えそうなIPv4かどうか。"""
    if not ip:
        return False
    if ip.startswith("127.") or ip == "0.0.0.0":
        return False
    if ip.startswith("169.254."):
        return False  # APIPA = DHCP失敗の典型
    return True


def judge(results):
    """段階結果の組み合わせから切り分け所見（日本語）を返す（純粋関数）。"""
    by_name = {r.name: r for r in results}
    link = by_name.get("link")
    gw = by_name.get("gateway")
    dns = by_name.get("dns")
    https = by_name.get("https")

    if link and link.status == STATUS_NG:
        return ("端末に有効なIPアドレスが付いていません。"
                "Wi-Fi未接続・機内モード・DHCP失敗あたりが疑わしいです。")
    if gw and gw.status == STATUS_NG:
        return ("デフォルトゲートウェイ（ルーター）まで届いていません。"
                "Wi-Fiの接続先と、ルーターの電源・再起動を確認してください。")
    if dns and dns.status == STATUS_NG and (gw is None or gw.status != STATUS_NG):
        return ("ルーター側までは届いていそうですが、DNSの名前解決ができていません。"
                "回線側のDNS障害か、端末のDNS設定が疑わしいです。")
    if https and https.status == STATUS_NG and dns and dns.status == STATUS_OK:
        return ("名前解決はできていますが、外部のHTTPSへ出られていません。"
                "回線側の障害、プロキシ、フィルタリングが疑わしいです。")
    if all(r.status == STATUS_OK for r in results):
        return ("ネットワーク経路に問題は見当たりませんでした。"
                "つながらない場合は、アプリ側や相手先サーバーの問題が疑わしいです。")
    return ("一部の段階が確認できませんでした。"
            "個別の段階結果を見て、詰まっている場所を絞ってください。")


def exit_code_for(results):
    """終了コードを決める（純粋関数）。0=全段OK, 1=一部失敗, 2=実行不能。"""
    if not results:
        return 2
    if all(r.status in (STATUS_UNKNOWN, STATUS_ERROR) for r in results):
        return 2
    if any(r.status in (STATUS_NG, STATUS_ERROR) for r in results):
        return 1
    if any(r.status == STATUS_UNKNOWN for r in results):
        return 1
    return 0


def format_text(results, verdict, version=VERSION):
    lines = [f"netdiag v{version} - ネットワーク段階切り分け", "=" * 44]
    for i, r in enumerate(results, 1):
        lines.append(f"[{i}] {r.name}: {STATUS_LABEL.get(r.status, r.status)}")
        lines.append(f"    {r.detail}")
    lines.append("-" * 44)
    lines.append(f"所見: {verdict}")
    return "\n".join(lines)


def format_json(results, verdict, code, version=VERSION):
    payload = {
        "tool": "netdiag",
        "version": version,
        "verdict": verdict,
        "exit_code": code,
        "stages": [r.to_dict() for r in results],
    }
    return json.dumps(payload, ensure_ascii=False, indent=2)


# ------------------------------------------------------------------- stages

def _run(cmd, timeout):
    """コマンドを実行して (returncode, stdout) を返す。失敗時は (None, '')。"""
    try:
        p = subprocess.run(cmd, capture_output=True, text=True,
                           timeout=timeout, errors="replace")
        return p.returncode, p.stdout or ""
    except (OSError, subprocess.SubprocessError):
        return None, ""


def stage_link(timeout):
    ips = set()
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None,
                                       socket.AF_INET):
            ips.add(info[4][0])
    except OSError:
        pass
    # 既定経路の送信元IP（UDP connect は実際には送信しない）
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            s.settimeout(timeout)
            s.connect(("8.8.8.8", 80))
            ips.add(s.getsockname()[0])
        finally:
            s.close()
    except OSError:
        pass
    usable = sorted(ip for ip in ips if is_usable_ipv4(ip))
    apipa = sorted(ip for ip in ips if ip.startswith("169.254."))
    if usable:
        return StageResult("link", STATUS_OK,
                           f"IPアドレス取得済み: {', '.join(usable)}",
                           {"ips": usable})
    if apipa:
        return StageResult("link", STATUS_NG,
                           "169.254.x.x（APIPA）しか付いていません。"
                           "DHCPでアドレスが取れていない状態です。",
                           {"ips": apipa})
    return StageResult("link", STATUS_NG,
                       "有効なIPアドレスが見つかりませんでした。",
                       {"ips": sorted(ips)})


def find_gateway(system, timeout):
    if system == "Windows":
        rc, out = _run(["ipconfig"], timeout)
        return parse_gateway_windows(out) if rc == 0 else None
    if system == "Darwin":
        rc, out = _run(["route", "-n", "get", "default"], timeout)
        return parse_gateway_macos(out) if rc == 0 else None
    rc, out = _run(["ip", "route", "show", "default"], timeout)
    if rc == 0:
        gw = parse_gateway_linux(out)
        if gw:
            return gw
    rc, out = _run(["route", "-n"], timeout)
    if rc == 0:
        m = re.search(r"^0\.0\.0\.0\s+(\d{1,3}(?:\.\d{1,3}){3})", out, re.M)
        if m:
            return m.group(1)
    return None


def stage_gateway(system, timeout):
    gw = find_gateway(system, timeout)
    if not gw:
        return StageResult("gateway", STATUS_UNKNOWN,
                           "デフォルトゲートウェイを特定できませんでした"
                           "（この段は未確認）。", {})
    rc, _ = _run(ping_args(gw, system, timeout), timeout + 3)
    if rc == 0:
        return StageResult("gateway", STATUS_OK,
                           f"ゲートウェイ {gw} へ ping が通りました。",
                           {"gateway": gw})
    if rc is None:
        return StageResult("gateway", STATUS_UNKNOWN,
                           f"ゲートウェイ {gw} への ping を実行できませんでした。",
                           {"gateway": gw})
    return StageResult("gateway", STATUS_NG,
                       f"ゲートウェイ {gw} へ ping が通りませんでした。",
                       {"gateway": gw})


def stage_dns(timeout):
    try:
        infos = socket.getaddrinfo(DNS_TARGET, 443, socket.AF_INET,
                                   socket.SOCK_STREAM)
        ips = sorted({info[4][0] for info in infos})
        return StageResult("dns", STATUS_OK,
                           f"{DNS_TARGET} を解決できました: {', '.join(ips)}",
                           {"target": DNS_TARGET, "ips": ips})
    except OSError as e:
        return StageResult("dns", STATUS_NG,
                           f"{DNS_TARGET} の名前解決に失敗しました（{e}）。",
                           {"target": DNS_TARGET})


def stage_https(timeout):
    conn = http.client.HTTPSConnection(HTTPS_HOST, 443, timeout=timeout)
    try:
        conn.request("HEAD", "/")
        resp = conn.getresponse()
        resp.read()
        return StageResult("https", STATUS_OK,
                           f"https://{HTTPS_HOST}/ へ到達できました"
                           f"（HTTP {resp.status}）。",
                           {"host": HTTPS_HOST, "status": resp.status})
    except OSError as e:
        return StageResult("https", STATUS_NG,
                           f"https://{HTTPS_HOST}/ へ到達できませんでした（{e}）。",
                           {"host": HTTPS_HOST})
    finally:
        conn.close()


def run_all(timeout):
    system = platform.system()
    results = [stage_link(timeout)]
    results.append(stage_gateway(system, timeout))
    results.append(stage_dns(timeout))
    results.append(stage_https(timeout))
    return results


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog="netdiag",
        description="Wi-Fi / ネットワークの段階切り分け（読み取り専用）")
    parser.add_argument("--json", action="store_true",
                        help="結果をJSONで出力する")
    parser.add_argument("--timeout", type=float, default=5.0,
                        help="各段階のタイムアウト秒（既定: 5）")
    parser.add_argument("--version", action="version",
                        version=f"netdiag {VERSION}")
    args = parser.parse_args(argv)

    try:
        results = run_all(args.timeout)
    except Exception as e:  # 実行そのものが不能な場合
        print(f"netdiag: 実行できませんでした（{e}）", file=sys.stderr)
        return 2
    verdict = judge(results)
    code = exit_code_for(results)
    if args.json:
        print(format_json(results, verdict, code))
    else:
        print(format_text(results, verdict))
    return code


if __name__ == "__main__":
    sys.exit(main())
