import datetime
from pathlib import Path

import pytest
pytest.importorskip('cryptography')
from cryptography import x509
from cryptography.hazmat.primitives import hashes,serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID
from musicalot.database_tls import database_ssl_options


@pytest.fixture
def ca_pem():
    key=ec.generate_private_key(ec.SECP256R1())
    name=x509.Name([x509.NameAttribute(NameOID.COMMON_NAME,'Test CA')])
    now=datetime.datetime.now(datetime.timezone.utc)
    cert=(x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key())
          .serial_number(x509.random_serial_number()).not_valid_before(now-datetime.timedelta(minutes=1))
          .not_valid_after(now+datetime.timedelta(days=1)).add_extension(x509.BasicConstraints(ca=True,path_length=None),critical=True)
          .sign(key,hashes.SHA256()))
    return cert.public_bytes(serialization.Encoding.PEM).decode()


def test_supabase_requires_an_explicit_trust_anchor(monkeypatch):
    monkeypatch.delenv('PGSSLROOTCERT',raising=False)
    monkeypatch.delenv('MUSICALOT_DATABASE_CA_CERT',raising=False)
    with pytest.raises(ValueError,match='MUSICALOT_DATABASE_CA_CERT'):
        database_ssl_options('postgresql://aws-2-us-east-1.pooler.supabase.com/postgres')


@pytest.mark.parametrize('mode',['multiline','escaped','compact'])
def test_inline_ca_retains_full_verification(tmp_path,monkeypatch,ca_pem,mode):
    monkeypatch.delenv('PGSSLROOTCERT',raising=False)
    monkeypatch.setenv('MUSICALOT_CACHE_DIR',str(tmp_path))
    value=ca_pem.replace('\n','\\n') if mode=='escaped' else ca_pem.replace('\n','') if mode=='compact' else ca_pem
    monkeypatch.setenv('MUSICALOT_DATABASE_CA_CERT',value)
    options=database_ssl_options('postgresql://db.example/postgres')
    assert options['sslmode']=='verify-full'
    from cryptography.hazmat.primitives import hashes
    assert x509.load_pem_x509_certificate(Path(options['sslrootcert']).read_bytes()).fingerprint(hashes.SHA256())==x509.load_pem_x509_certificate(ca_pem.encode()).fingerprint(hashes.SHA256())


def test_malformed_ca_never_falls_back_to_system_or_insecure_tls(monkeypatch):
    monkeypatch.delenv('PGSSLROOTCERT',raising=False)
    monkeypatch.setenv('MUSICALOT_DATABASE_CA_CERT','incomplete certificate')
    with pytest.raises(ValueError,match='completo'):
        database_ssl_options('postgresql://db.example/postgres')


def test_operator_certificate_file_override_is_preserved(monkeypatch):
    monkeypatch.setenv('PGSSLROOTCERT','/run/secrets/root.crt')
    assert database_ssl_options('postgresql://db.example/postgres')=={'sslmode':'verify-full','sslrootcert':'/run/secrets/root.crt'}
