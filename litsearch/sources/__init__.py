"""One module per database. Each exposes `async def search(spec) -> list[Paper]` and
raises on failure; the service layer catches errors and reports them per source."""
