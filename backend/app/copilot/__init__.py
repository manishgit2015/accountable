"""The copilot (section 3.14): answers questions about the team's data, and proposes changes for the person to confirm.

It reaches data only through the app's own API, as the signed-in person (R137, ADR-029): nothing in this package
imports the data layer (`app.db`), the services, SQLAlchemy or the database driver, which
`tests/test_copilot_boundary.py` checks on the import graph (V-B22). It never sends a change either: the browser
sends a confirmed change itself (R143, ADR-030).
"""
