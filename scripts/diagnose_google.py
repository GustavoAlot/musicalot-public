"""Read-only Google/YouTube diagnostic. Never print tokens or arbitrary HTTP bodies."""
import json
from pathlib import Path
from urllib.parse import urlparse

from musicalot.official_youtube import OfficialYouTube
from musicalot.youtube import TimeoutSession


class DiagnosticSession(TimeoutSession):
    def request(self, method, url, **kwargs):
        response = super().request(method, url, **kwargs)
        parsed = urlparse(url)
        summary = {'method': method, 'host': parsed.hostname, 'path': parsed.path, 'http': response.status_code}
        if response.status_code >= 400:
            try:
                error = response.json().get('error', {})
                if isinstance(error, dict):
                    summary['code'] = error.get('code')
                    summary['status'] = error.get('status')
                    summary['reasons'] = [item.get('reason') for item in error.get('errors', [])]
                    summary['details_reasons'] = [item.get('reason') for item in error.get('details', []) if isinstance(item, dict)]
            except (ValueError, AttributeError):
                pass
        print(json.dumps(summary), flush=True)
        return response


def main():
    path = Path('secrets/oauth.json')
    session = DiagnosticSession()
    client = OfficialYouTube(path, session)
    client.account()
    print(json.dumps({'operation': 'official_account', 'ok': True}), flush=True)
    library = client.library()
    print(json.dumps({'operation': 'official_library', 'ok': True, 'playlists': len(library)}), flush=True)


if __name__ == '__main__':
    try:
        main()
    except Exception as exc:
        print(json.dumps({'diagnostic_failed': type(exc).__name__}), flush=True)
        raise SystemExit(1)
