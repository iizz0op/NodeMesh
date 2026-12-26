# Security

Use a dedicated management account and project, verified SSH host keys, and a restricted private network. The dstack controller and optional file service bind to loopback. The rsync daemon example binds to the configured internal address and authorizes only configured destination addresses.

Do not commit real machine inventories, private keys, tokens, rsync password files, output logs, model caches, or dstack databases. Keep the management SSH credentials outside task containers. Treat node registration, runtime installation, disk mounting and firewall changes as administrative operations.

When reporting a vulnerability, use GitHub's private vulnerability reporting if enabled. Otherwise, ask the repository maintainer for a private channel before sharing configuration or details that could expose credentials.
