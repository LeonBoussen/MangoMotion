# Copyright 2026 Leon Boussen. All Rights Reserved.
"""Self-signed certificate, made once per address and reused so that a phone is warned as rarely as possible."""
import datetime as dt
import ipaddress
import os

DAYS = 390


def data_dir():
    d = os.environ.get("MANGOMOTION_STUDIO_DIR") or os.path.join(
        os.environ.get("LOCALAPPDATA") or os.path.expanduser("~/.local/share"), "MangoMotion", "studio")
    os.makedirs(d, exist_ok=True)
    return d


def _usable(cert_file, key_file, ip):
    from cryptography import x509
    from cryptography.hazmat.primitives.serialization import load_pem_private_key
    try:
        with open(cert_file, "rb") as f:
            c = x509.load_pem_x509_certificate(f.read())
        with open(key_file, "rb") as f:
            key = load_pem_private_key(f.read(), None)
        san = c.extensions.get_extension_for_class(x509.SubjectAlternativeName).value
        now = dt.datetime.now(dt.timezone.utc)
        return (ipaddress.ip_address(ip) in san.get_values_for_type(x509.IPAddress)
                and key.public_key() == c.public_key()
                and c.not_valid_before_utc <= now <= c.not_valid_after_utc - dt.timedelta(days=7))
    except (OSError, ValueError, x509.ExtensionNotFound):
        return False


def ensure(ip, folder=None):
    """(certificate file, key file) for this address."""
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID
    folder, addr = folder or data_dir(), ipaddress.ip_address(ip)
    stem = os.path.join(folder, "studio_" + str(addr).replace(":", "-").replace(".", "_"))
    cert_file, key_file = stem + ".crt", stem + ".key"
    if _usable(cert_file, key_file, ip):
        return cert_file, key_file
    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, f"Mango Motion Studio {ip}")])
    now = dt.datetime.now(dt.timezone.utc)
    c = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key())
         .serial_number(x509.random_serial_number()).not_valid_before(now - dt.timedelta(days=1))
         .not_valid_after(now + dt.timedelta(days=DAYS))
         .add_extension(x509.SubjectAlternativeName([x509.IPAddress(addr)]), False)
         .add_extension(x509.BasicConstraints(ca=False, path_length=None), True)
         .add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]), False)
         .sign(key, hashes.SHA256()))
    with os.fdopen(os.open(key_file, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "wb") as f:
        f.write(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                  serialization.NoEncryption()))
    with open(cert_file, "wb") as f:
        f.write(c.public_bytes(serialization.Encoding.PEM))
    return cert_file, key_file


def ssl_context(ip, folder=None):
    import ssl
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.minimum_version = ssl.TLSVersion.TLSv1_2
    ctx.load_cert_chain(*ensure(ip, folder))
    return ctx
