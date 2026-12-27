# Claude Code (one-liner, run in a terminal)
#   claude mcp add --scope user shadevane -- python "C:/path/to/shadevane/mcp_server/shadevane_mcp_server.py"
#
# Other MCP-capable clients (Windsurf, Cline, Roo Code, Zed, ...) all accept the same
# stdio server definition as claude_desktop_config.json:
#   command: python
#   args:    ["C:/path/to/shadevane/mcp_server/shadevane_mcp_server.py"]
#
# scripts/install_mcp.py fills in the real paths and merges the entry into the
# config files of the agents installed on your machine (with backups).
