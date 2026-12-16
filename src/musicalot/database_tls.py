"""Explicit database trust anchors; certificate and hostname checks remain required."""
import hashlib
import os
import tempfile
from pathlib import Path
from urllib.parse import urlsplit

from cryptography import x509

from .files import atomic_write


def database_ssl_options(database_url):
    root = os.getenv('PGSSLROOTCERT')
    pem = os.getenv('MUSICALOT_DATABASE_CA_CERT','')
    if not root and pem:
        pem = pem.replace('\\n','\n').replace('\r\n','\n').strip()+'\n'
        if '\n' not in pem.strip():
            pem = pem.replace('-----BEGIN CERTIFICATE-----','-----BEGIN CERTIFICATE-----\n').replace('-----END CERTIFICATE-----','\n-----END CERTIFICATE-----\n')
        try:
            certificates = x509.load_pem_x509_certificates(pem.encode())
            if not certificates or not all(c.extensions.get_extension_for_class(x509.BasicConstraints).value.ca for c in certificates):
                raise ValueError()
        except (ValueError,x509.ExtensionNotFound):
            raise ValueError('MUSICALOT_DATABASE_CA_CERT deve conter o certificado CA completo baixado do painel do banco.') from None
        directory = Path(os.getenv('MUSICALOT_CACHE_DIR',str(Path(tempfile.gettempdir())/'musicalot')))/'trusted-ca'
        directory.mkdir(parents=True,exist_ok=True)
        path = directory / (hashlib.sha256(pem.encode()).hexdigest()+'.pem')
        if not path.exists():
            atomic_write(path,pem)
        root = str(path)
    if not root and (urlsplit(database_url).hostname or '').endswith('.pooler.supabase.com'):
        raise ValueError('Configure MUSICALOT_DATABASE_CA_CERT com o certificado de Database Settings → SSL Configuration → Download certificate no Supabase.')
    return {'sslmode':'verify-full','sslrootcert':root or 'system'}
