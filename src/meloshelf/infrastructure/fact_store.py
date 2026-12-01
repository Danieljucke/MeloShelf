"""metadata_facts: field-level facts with provenance, one row per entity, field and provider.

A stored row is replaced only by an answer retrieved at the same time or later: an older answer never overwrites a newer
one. Writes are batched in one transaction. The precedence between providers (domain.provider_facts.settle) is decided
by the caller before writing; this store only keeps what it is given.
"""
import json

from meloshelf.domain.provider_facts import CURRENT, Fact


class FactStore:
    def __init__(self, database):
        self.database = database

    def put_many(self, facts) -> int:
        written = 0
        with self.database.write() as db:
            for f in facts:
                cursor = db.execute("""
                    INSERT INTO metadata_facts(entity_kind,entity_key,field,value,provider,provider_id,source_url,level,status,
                                               evidence,retrieved_at)
                    VALUES(?,?,?,?,?,?,?,?,?,?,?)
                    ON CONFLICT(entity_kind,entity_key,field,provider) DO UPDATE SET value=excluded.value,
                        provider_id=excluded.provider_id, source_url=excluded.source_url, level=excluded.level,
                        status=excluded.status, evidence=excluded.evidence, retrieved_at=excluded.retrieved_at
                    WHERE excluded.retrieved_at >= metadata_facts.retrieved_at""",
                    (f.entity_kind, f.entity_key, f.field, str(f.value), f.provider, f.provider_id, f.source_url, f.level,
                     f.status, json.dumps(f.evidence, ensure_ascii=False, sort_keys=True), f.retrieved_at))
                written += cursor.rowcount
        return written

    @staticmethod
    def _fact(row) -> Fact:
        return Fact(row['entity_kind'], row['entity_key'], row['field'], row['value'], provider=row['provider'],
                    provider_id=row['provider_id'], level=row['level'], status=row['status'],
                    evidence=json.loads(row['evidence'] or '{}'), source_url=row['source_url'],
                    retrieved_at=row['retrieved_at'])

    def facts(self, kind: str, key: str) -> list[Fact]:
        with self.database.read() as db:
            rows = db.execute('SELECT * FROM metadata_facts WHERE entity_kind=? AND entity_key=? ORDER BY field, level',
                              (kind, key)).fetchall()
        return [self._fact(r) for r in rows]

    def facts_for(self, kind: str, keys) -> dict:
        """{key: [Fact]} for many entities in one query."""
        keys = sorted(set(keys))
        out = {k: [] for k in keys}
        for start in range(0, len(keys), 500):
            chunk = keys[start:start + 500]
            with self.database.read() as db:
                rows = db.execute(f"""SELECT * FROM metadata_facts WHERE entity_kind=? AND entity_key IN
                                      ({','.join('?' * len(chunk))}) ORDER BY field, level""", (kind, *chunk)).fetchall()
            for r in rows:
                out[r['entity_key']].append(self._fact(r))
        return out

    def current(self, kind: str, key: str) -> dict:
        """{field: value} of the current facts, the highest precedence (lowest level) first."""
        out = {}
        for f in sorted(self.facts(kind, key), key=lambda f: f.level):
            if f.status == CURRENT and f.field not in out:
                out[f.field] = f.value
        return out

    def drop_missing_tracks(self) -> int:
        """Forget track facts whose path is no longer in the library (a file removed, or moved and re-scanned). They are
        derived data: a later enrichment rebuilds them from the stored results and the cache, without a request."""
        with self.database.write() as db:
            return db.execute("""DELETE FROM metadata_facts WHERE entity_kind='track'
                                 AND entity_key NOT IN (SELECT path FROM tracks)""").rowcount

    def counts(self) -> dict:
        """{(field, status): rows} over every track, for reports."""
        with self.database.read() as db:
            rows = db.execute("""SELECT field, status, COUNT(DISTINCT entity_key) AS n FROM metadata_facts
                                 WHERE entity_kind='track' GROUP BY field, status""").fetchall()
        return {(r['field'], r['status']): r['n'] for r in rows}
