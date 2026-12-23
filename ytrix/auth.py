"""OAuth credentials for legacy and named YouTube projects."""
# this_file: ytrix/auth.py

import json
import sys
from contextlib import redirect_stdout
from pathlib import Path

from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow

from ytrix.config import OAuthConfig, ProjectConfig, write_text_atomic

SCOPES = ["https://www.googleapis.com/auth/youtube"]


def load_credentials(token_path: Path, oauth: OAuthConfig | ProjectConfig | None) -> Credentials:
    """Reuse a valid token, refresh it, or authorize a new one locally."""
    creds: Credentials | None = None
    if token_path.exists():
        token_path.chmod(0o600)
        info = json.loads(token_path.read_text(encoding="utf-8"))
        if oauth is None or info.get("client_id") == oauth.client_id:
            creds = Credentials.from_authorized_user_info(info, SCOPES)
            if creds.valid:
                return creds

    if creds and creds.expired and creds.refresh_token:
        from google.auth.transport.requests import Request

        creds.refresh(Request())
    else:
        if oauth is None:
            raise ValueError("No OAuth credentials configured. Add [oauth] section to config.toml")
        client_config = {
            "installed": {
                "client_id": oauth.client_id,
                "client_secret": oauth.client_secret,
                "auth_uri": "https://accounts.google.com/o/oauth2/auth",
                "token_uri": "https://oauth2.googleapis.com/token",
                "redirect_uris": ["http://localhost"],
            }
        }
        flow = InstalledAppFlow.from_client_config(client_config, SCOPES)
        with redirect_stdout(sys.stderr):
            creds = flow.run_local_server(port=0)
        if creds is None:
            project = f" for project '{oauth.name}'" if isinstance(oauth, ProjectConfig) else ""
            raise RuntimeError(f"Failed to obtain credentials{project}")

    write_text_atomic(token_path, creds.to_json())
    return creds
