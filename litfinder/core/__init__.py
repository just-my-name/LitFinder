"""Pure-Python core of LitFinder (no Qt dependency).

Keeping this layer free of Qt means it can be reused later by a CLI, a
script, or an AI/agent integration without starting a GUI.
"""

# LitFinder talks to public academic APIs directly (default network route);
# ignore proxy settings inherited from the launching shell or Windows system
# proxy so a globally configured local proxy cannot break every source.
from .net import force_direct_connections as _force_direct_connections

_force_direct_connections()
