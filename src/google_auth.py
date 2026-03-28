"""
Google OAuth2 Authentication Module
Handles token creation, refresh, and service client initialization.
"""

import os
import json
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build

import sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from config.settings import GOOGLE_SCOPES, CREDENTIALS_PATH, TOKEN_PATH


def get_credentials() -> Credentials:
    """Return valid Google OAuth2 credentials, prompting login if needed."""
    creds = None

    if os.path.exists(TOKEN_PATH):
        creds = Credentials.from_authorized_user_file(TOKEN_PATH, GOOGLE_SCOPES)

    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            creds.refresh(Request())
        else:
            flow = InstalledAppFlow.from_client_secrets_file(CREDENTIALS_PATH, GOOGLE_SCOPES)
            creds = flow.run_local_server(port=0)

        os.makedirs(os.path.dirname(TOKEN_PATH), exist_ok=True)
        with open(TOKEN_PATH, "w") as token_file:
            token_file.write(creds.to_json())

    return creds


def get_sheets_service():
    """Return authenticated Google Sheets API service."""
    creds = get_credentials()
    return build("sheets", "v4", credentials=creds)


def get_docs_service():
    """Return authenticated Google Docs API service."""
    creds = get_credentials()
    return build("docs", "v1", credentials=creds)


def get_drive_service():
    """Return authenticated Google Drive API service."""
    creds = get_credentials()
    return build("drive", "v3", credentials=creds)
