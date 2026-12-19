"""common has no tables of its own.

The first migration installs the PostgreSQL extensions (btree_gist, pg_trgm) that every
other app's migration depends on.
"""
