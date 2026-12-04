"""生成本地 CA 与服务器证书，用于让手机通过 https 访问本机页面。

为什么要两级证书（而不是自签一张）：
浏览器只接受「受信任的 https」。自签证书即使点「继续访问」，页面仍被判定为不安全上下文，
getUserMedia 依然被禁用。必须让手机主动信任一个 CA，再由这个 CA 签发服务器证书，
浏览器才认为连接是安全的，摄像头才放行。

用法：
    python tools/make_cert.py            # 自动取当前局域网 IP
    python tools/make_cert.py 10.1.2.3   # 手动指定 IP

行为：
- CA 只生成一次，之后复用（换 IP 不需要重装手机证书）
- 服务器证书每次都重新签发（含当前 IP）
- 输出到 codex/certs/
"""

from __future__ import annotations

import datetime
import ipaddress
import shutil
import socket
import sys
from pathlib import Path

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID

CERT_DIR = Path(__file__).resolve().parent.parent / "certs"

# 除了当前 IP，把这些常见地址也写进证书，减少换网重签的次数。
# 对不上也没关系，重跑本脚本即可。
EXTRA_IPS = [
    "127.0.0.1",
    "192.168.43.1",
    "192.168.1.100",
    "192.168.0.100",
    "172.20.10.2",
]

CA_DAYS = 3650      # 根证书 10 年
SERVER_DAYS = 825   # 服务器证书 825 天（浏览器对这个上限比较宽容）


def lan_ip() -> str:
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        sock.connect(("8.8.8.8", 80))
        return sock.getsockname()[0]
    except Exception:
        return "127.0.0.1"
    finally:
        sock.close()


def write_private_key(path: Path, key) -> None:
    path.write_bytes(
        key.private_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PrivateFormat.TraditionalOpenSSL,
            encryption_algorithm=serialization.NoEncryption(),
        )
    )
    try:
        path.chmod(0o600)
    except Exception:
        pass  # Windows 上 chmod 作用有限，忽略


def load_or_create_ca():
    """CA 存在就复用，保证手机装一次之后换网不用重装。"""

    key_path = CERT_DIR / "ca.key"
    cert_path = CERT_DIR / "ca.crt"
    if key_path.is_file() and cert_path.is_file():
        key = serialization.load_pem_private_key(key_path.read_bytes(), password=None)
        cert = x509.load_pem_x509_certificate(cert_path.read_bytes())
        return key, cert, False

    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    name = x509.Name(
        [
            x509.NameAttribute(NameOID.COUNTRY_NAME, "CN"),
            x509.NameAttribute(NameOID.ORGANIZATION_NAME, "Smart Camera Dev"),
            x509.NameAttribute(NameOID.COMMON_NAME, "Smart Camera Local CA"),
        ]
    )
    now = datetime.datetime.now(datetime.timezone.utc)
    cert = (
        x509.CertificateBuilder()
        .subject_name(name)
        .issuer_name(name)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - datetime.timedelta(days=1))
        .not_valid_after(now + datetime.timedelta(days=CA_DAYS))
        .add_extension(x509.BasicConstraints(ca=True, path_length=0), critical=True)
        .add_extension(
            x509.KeyUsage(
                digital_signature=True,
                content_commitment=False,
                key_encipherment=False,
                data_encipherment=False,
                key_agreement=False,
                key_cert_sign=True,
                crl_sign=True,
                encipher_only=False,
                decipher_only=False,
            ),
            critical=True,
        )
        .sign(key, hashes.SHA256())
    )
    write_private_key(key_path, key)
    cert_path.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    return key, cert, True


def build_san(primary_ip: str) -> x509.SubjectAlternativeName:
    entries: list[x509.GeneralName] = [x509.DNSName("localhost")]
    seen: set[str] = set()
    for raw in [primary_ip, *EXTRA_IPS]:
        try:
            ip = ipaddress.ip_address(raw)
        except ValueError:
            continue
        if str(ip) in seen:
            continue
        seen.add(str(ip))
        entries.append(x509.IPAddress(ip))
    return x509.SubjectAlternativeName(entries)


def issue_server_cert(ca_key, ca_cert, primary_ip: str):
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    now = datetime.datetime.now(datetime.timezone.utc)
    cert = (
        x509.CertificateBuilder()
        .subject_name(
            x509.Name(
                [
                    x509.NameAttribute(NameOID.COUNTRY_NAME, "CN"),
                    x509.NameAttribute(NameOID.ORGANIZATION_NAME, "Smart Camera Dev"),
                    x509.NameAttribute(NameOID.COMMON_NAME, "smart-camera"),
                ]
            )
        )
        .issuer_name(ca_cert.subject)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - datetime.timedelta(days=1))
        .not_valid_after(now + datetime.timedelta(days=SERVER_DAYS))
        .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
        .add_extension(
            x509.KeyUsage(
                digital_signature=True,
                content_commitment=False,
                key_encipherment=True,
                data_encipherment=False,
                key_agreement=False,
                key_cert_sign=False,
                crl_sign=False,
                encipher_only=False,
                decipher_only=False,
            ),
            critical=True,
        )
        .add_extension(
            x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]), critical=False
        )
        .add_extension(build_san(primary_ip), critical=False)
        .sign(ca_key, hashes.SHA256())
    )
    write_private_key(CERT_DIR / "server.key", key)
    (CERT_DIR / "server.crt").write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    return cert


def main() -> int:
    primary = sys.argv[1] if len(sys.argv) > 1 else lan_ip()
    CERT_DIR.mkdir(parents=True, exist_ok=True)

    ca_key, ca_cert, created = load_or_create_ca()
    server_cert = issue_server_cert(ca_key, ca_cert, primary)

    (CERT_DIR / ".gitignore").write_text("*\n!.gitignore\n", encoding="utf-8")

    san = server_cert.extensions.get_extension_for_class(x509.SubjectAlternativeName).value
    names = []
    for entry in san:
        if isinstance(entry, x509.IPAddress):
            names.append(str(entry.value))
        elif isinstance(entry, x509.DNSName):
            names.append(entry.value)

    line = "=" * 68
    print(line)
    print("  证书已就绪")
    print(f"  目录：{CERT_DIR}")
    print()
    print(f"  ca.crt      {'新生成' if created else '沿用已有（手机不用重装）'}")
    print("  server.crt  已按当前地址重新签发")
    print()
    print(f"  本次主地址：{primary}")
    print(f"  证书覆盖：{', '.join(names)}")
    print(f"  有效期至：{server_cert.not_valid_after_utc.date()}")
    print()
    print("  手机要装的是 ca.crt，server.* 只留给服务端用。")
    print(line)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
