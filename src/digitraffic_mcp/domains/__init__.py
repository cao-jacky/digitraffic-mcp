"""Digitraffic domains. Each one is a package with register(server, client) and INSTRUCTIONS.

Only "road" exists today. To add rail or marine later, create domains/rail/ or
domains/marine/ with the same register() function, add it to DOMAINS below, and
enable it with DIGITRAFFIC_DOMAINS=road,rail. Prefix tool names with the domain
(rail_*, marine_*) so they never clash.
"""

from __future__ import annotations

from types import ModuleType

from . import road

# name -> package exposing register(server, client) and INSTRUCTIONS
DOMAINS: dict[str, ModuleType] = {
    "road": road,
}
