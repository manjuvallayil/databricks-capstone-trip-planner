"""
One-time setup: creates the Databricks secret scope and stores the
Lakebase connection URL.

If you already have the 'weather-vector-search' scope from Day 2, you
don't need to run this again — the capstone reuses the same secret.

Usage (from a Databricks notebook or locally with CLI configured):
    python setup_secrets.py
"""
from databricks.sdk import WorkspaceClient
from databricks.sdk.service import workspace
import getpass

w = WorkspaceClient()

SCOPE = "weather-vector-search"

# Create the scope (skip if it already exists)
try:
    w.secrets.create_scope(scope=SCOPE)
    print(f"Created scope '{SCOPE}'")
except Exception as e:
    if "already exists" in str(e).lower():
        print(f"Scope '{SCOPE}' already exists, continuing...")
    else:
        raise

# Store the Lakebase connection URL
w.secrets.put_secret(
    scope=SCOPE,
    key="lakebase-url",
    string_value=getpass.getpass("Paste your full Lakebase connection URL: "),
)

# Grant read access
w.secrets.put_acl(scope=SCOPE, principal="users", permission=workspace.AclPermission.READ)

print(f"Done. Secret scope '{SCOPE}' is configured.")
