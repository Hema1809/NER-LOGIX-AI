"""TEST-ONLY minimal stand-in for FastAPI, used when the real package is not installed (e.g. offline sandbox).
It records routes so tests can call handler functions directly. It is NOT used when real FastAPI is installed
and it is NOT part of the application. It cannot test HTTP behaviour (serialisation, status codes, validation)."""
class Depends:
    def __init__(self, dependency=None):
        self.dependency = dependency
def Header(default=None, **k): return default
def Query(default=None, **k): return default
class APIRouter:
    def __init__(self, *a, **k): self.routes = []
    def _reg(self, method):
        def deco(path, **kw):
            def wrap(fn):
                self.routes.append({"method": method, "path": path, "fn": fn, "tags": kw.get("tags")}); return fn
            return wrap
        return deco
    def __getattr__(self, name):
        if name in ("get", "post", "patch", "put", "delete"): return self._reg(name.upper())
        raise AttributeError(name)
class FastAPI:
    def __init__(self, *a, **k): self.routers = []; self.handlers = {}
    def add_middleware(self, *a, **k): pass
    def exception_handler(self, exc):
        def deco(fn): self.handlers[exc] = fn; return fn
        return deco
    def include_router(self, r, prefix=""): self.routers.append((prefix, r))
class Request: pass
