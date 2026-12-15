"""Validated operator configuration for the public deployment."""
from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlsplit


@dataclass(frozen=True)
class PublicSettings:
    public_url: str
    database_url: str = field(repr=False)
    encryption_key: str = field(repr=False)
    client_id: str
    client_secret: str = field(repr=False)
    contact_email: str
    cache_dir: Path = Path('/tmp/musicalot')
    verification: str = ''
    max_tasks: int = 10
    max_upload_bytes: int = 10_000_000

    def __post_init__(self):
        from cryptography.fernet import Fernet
        parsed = urlsplit(self.public_url)
        if parsed.scheme != 'https' or not parsed.hostname or parsed.username or parsed.password or parsed.query or parsed.fragment or parsed.path not in ('', '/'):
            raise ValueError('MUSICALOT_PUBLIC_URL deve ser uma origem HTTPS, sem caminho ou credenciais.')
        db = urlsplit(self.database_url)
        if db.scheme not in ('postgres', 'postgresql') or not db.hostname:
            raise ValueError('MUSICALOT_DATABASE_URL deve apontar para PostgreSQL.')
        if db.port == 6543:
            raise ValueError('Use conexão direta ou o Session pooler do Supabase (porta 5432), não Transaction mode.')
        if not re.fullmatch(r'[A-Za-z0-9._-]+\.apps\.googleusercontent\.com', self.client_id) or not self.client_secret:
            raise ValueError('Configure o cliente OAuth Web no ambiente do servidor.')
        if not re.fullmatch(r'[^\s@<>]+@[^\s@<>]+\.[^\s@<>]+', self.contact_email):
            raise ValueError('Configure MUSICALOT_CONTACT_EMAIL para as páginas públicas de suporte e privacidade.')
        if self.verification and not re.fullmatch(r'[A-Za-z0-9_-]{1,200}', self.verification):
            raise ValueError('Código de verificação de domínio inválido.')
        try:
            Fernet(self.encryption_key.encode())
        except (ValueError, TypeError):
            raise ValueError('MUSICALOT_ENCRYPTION_KEY deve ser uma chave Fernet válida.') from None

    @property
    def origin(self):
        return self.public_url.rstrip('/')

    @property
    def oauth_config(self):
        return {'kind':'web', 'client_id':self.client_id, 'client_secret':self.client_secret,
                'redirect_uris':[self.origin + '/api/auth/callback']}

    @classmethod
    def from_env(cls):
        names = ('PUBLIC_URL','DATABASE_URL','ENCRYPTION_KEY','GOOGLE_CLIENT_ID','GOOGLE_CLIENT_SECRET','CONTACT_EMAIL')
        values = [os.getenv('MUSICALOT_'+name, '') for name in names]
        values[0] = values[0] or os.getenv('RENDER_EXTERNAL_URL','')
        if not all(values):
            raise ValueError('Configure as variáveis obrigatórias de produção descritas em docs/PRODUCTION.md.')
        return cls(*values, cache_dir=Path(os.getenv('MUSICALOT_CACHE_DIR','/tmp/musicalot')),
                   verification=os.getenv('MUSICALOT_GOOGLE_SITE_VERIFICATION',''))
