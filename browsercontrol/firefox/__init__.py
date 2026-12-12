"""BrowserControl in the user's own Firefox, through the BrowserControl extension.

The extension connects out to a loopback WebSocket bridge (``bridge.py``), pairs
once (``pairing.py``), and runs a fixed list of operations in the tabs the user
shared. ``attachment.py`` turns those operations into what the tools need.
"""
