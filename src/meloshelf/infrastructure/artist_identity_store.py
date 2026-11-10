"""Stored provider links from a credit to a MusicBrainz artist ID.

One row per normalised credit. A new lookup replaces the provider row; it never touches a user decision, which
lives in the correction log and takes precedence when identities are grouped.
"""
from meloshelf.domain.artists import canonical_key


class ArtistLinks:
    def __init__(self, database):
        self.database = database

    def record(self, credit: str, decision, *, looked_up_at: float) -> None:
        key = canonical_key(credit)
        if not key:
            return
        with self.database.write() as db:
            db.execute('''INSERT INTO artist_links(credit_key,credit,mb_artist_id,mb_name,status,provenance,reason,looked_up_at)
                          VALUES(?,?,?,?,?,?,?,?)
                          ON CONFLICT(credit_key) DO UPDATE SET credit=excluded.credit, mb_artist_id=excluded.mb_artist_id,
                            mb_name=excluded.mb_name, status=excluded.status, provenance=excluded.provenance,
                            reason=excluded.reason, looked_up_at=excluded.looked_up_at''',
                       (key, ' '.join(credit.split()), decision.mb_id, decision.name, decision.status,
                        decision.provenance, decision.reason, looked_up_at))

    def get(self, credit: str) -> dict | None:
        with self.database.read() as db:
            row = db.execute('SELECT * FROM artist_links WHERE credit_key=?', (canonical_key(credit),)).fetchone()
        return dict(row) if row else None

    def all(self) -> dict:
        """Every stored link, keyed by normalised credit."""
        with self.database.read() as db:
            rows = db.execute('SELECT * FROM artist_links').fetchall()
        return {r['credit_key']: dict(r) for r in rows}
