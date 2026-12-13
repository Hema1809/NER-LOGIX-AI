class Response:
    def __init__(self, content=None, media_type=None, headers=None, status_code=200): self.body, self.media_type, self.headers, self.status_code = content, media_type, headers or {}, status_code
class JSONResponse(Response):
    def __init__(self, content=None, status_code=200): super().__init__(content, "application/json", None, status_code)
class FileResponse(Response):
    def __init__(self, path): super().__init__(path, "file")
