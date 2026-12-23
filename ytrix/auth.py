"""OAuth credentials for legacy and named YouTube projects."""
# this_file: ytrix/auth.py

import json
import os
from pathlib import Path

from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow

from ytrix.config import OAuthConfig, ProjectConfig

SCOPES = ["https://www.googleapis.com/auth/youtube"]


def load_credentials(token_path: Path, oauth: OAuthConfig | ProjectConfig | None) -> Credentials:
    """Reuse a valid token, refresh it, or authorize a new one locally."""
    creds: Credentials | None = None
    if token_path.exists():
        creds = Credentials.from_authorized_user_info(json.loads(token_path.read_text()), SCOPES)
        if creds and creds.valid:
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
        creds = flow.run_local_server(port=0)
        if creds is None:
            project = f" for project '{oauth.name}'" if isinstance(oauth, ProjectConfig) else ""
            raise RuntimeError(f"Failed to obtain credentials{project}")

    data = creds.to_json()
    fd = os.open(token_path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as token:
        token.write(data)
    # os.open applies the mode only to a new file, so tighten an existing one as well
    token_path.chmod(0o600)
    return creds
