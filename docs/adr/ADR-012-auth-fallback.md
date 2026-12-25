# ADR-012 Password hashing
Status: accepted. Argon2id via argon2-cffi is the shipped dependency
(64 MiB, t=3, p=2 starting parameters). PBKDF2-HMAC-SHA256 600k
iterations exists only as a fallback if the argon2 wheel is absent;
hashes are self-describing so verification works either way.
