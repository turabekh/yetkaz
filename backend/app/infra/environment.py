import os


class ProcessEnvironment:
    def read(self, name: str) -> str | None:
        return os.environ.get(name) or None
