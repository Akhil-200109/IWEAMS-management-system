from django.contrib.auth.hashers import Argon2PasswordHasher


class Argon2Hasher(Argon2PasswordHasher):
    """Argon2id with OWASP's recommended settings (19 MiB), which small web hosts can handle."""

    time_cost = 2
    memory_cost = 19456
    parallelism = 1
