# Corporate CA certificates

If your network inspects TLS (common in enterprise and defence networks), put your root
CA certificate(s) here as `*.crt` (PEM). Both images trust them at build time (pip) and run
time (GitLab, LiteLLM/Azure, Teams calls). Files here are git-ignored.
