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

    _UPSERT = """
        INSERT INTO metadata_facts(entity_kind,entity_key,field,value,provider,provider_id,source_url,level,status,evidence,retrieved_at)
        VALUES(?,?,?,?,?,?,?,?,?,?,?)
        ON CONFLICT(entity_kind,entity_key,field,provider) DO UPDATE SET value=excluded.value,
            provider_id=excluded.provider_id, source_url=excluded.source_url, level=excluded.level,
            status=excluded.status, evidence=excluded.evidence, retrieved_at=excluded.retrieved_at
        WHERE excluded.retrieved_at >= metadata_facts.retrieved_at"""

    def put_many(self, facts) -> int:
        """All the facts in one transaction. Committing is what costs time (one disk flush per transaction), so callers with
        many facts hand them over in large batches rather than a few at a time."""
        facts = list(facts)
        if not facts:
            return 0
        rows = [(f.entity_kind, f.entity_key, f.field, str(f.value), f.provider, f.provider_id, f.source_url, f.level, f.status,
                 json.dumps(f.evidence, ensure_ascii=False, sort_keys=True), f.retrieved_at) for f in facts]
        with self.database.write() as db:
            before = db.total_changes
            db.executemany(self._UPSERT, rows)
            return db.total_changes - before

    @staticmethod
    def _fact(row) -> Fact:
        return Fact(row['entity_kind'], row['entity_key'], row['field'], row['value'], provider=row['provider'],
                    provider_id=row['provider_id'], level=row['level'], status=row['status'],
                    evidence=json.loads(row['evidence'] or '{}'), source_url=row['source_url'],
                    retrieved_at=row['retrieved_at'])

    def facts(self, kind: str, key: str, db=None) -> list[Fact]:
        """The facts of one entity. ``db`` is an open read connection to reuse (opening one costs a few milliseconds)."""
        sql = 'SELECT * FROM metadata_facts WHERE entity_kind=? AND entity_key=? ORDER BY field, level'
        if db is not None:
            return [self._fact(r) for r in db.execute(sql, (kind, key)).fetchall()]
        with self.database.read() as own:
            return [self._fact(r) for r in own.execute(sql, (kind, key)).fetchall()]

    def facts_for(self, kind: str, keys, db=None) -> dict:
        """{key: [Fact]} for many entities, 500 per query; ``db`` is an open read connection to reuse."""
        keys = sorted(set(keys))
        out = {k: [] for k in keys}
        own = None
        if db is None:
            own = self.database.read()
            db = own.__enter__()
        try:
            for start in range(0, len(keys), 500):
                chunk = keys[start:start + 500]
                rows = db.execute(f"""SELECT * FROM metadata_facts WHERE entity_kind=? AND entity_key IN
                                      ({','.join('?' * len(chunk))}) ORDER BY field, level""", (kind, *chunk)).fetchall()
                for r in rows:
                    out[r['entity_key']].append(self._fact(r))
        finally:
            if own is not None:
                own.__exit__(None, None, None)
        return out

    def current(self, kind: str, key: str) -> dict:
        """{field: value} of the current facts, the highest precedence (lowest level) first."""
        out = {}
        for f in sorted(self.facts(kind, key), key=lambda f: f.level):
            if f.status == CURRENT and f.field not in out:
                out[f.field] = f.value
        return out

    FILL = ('album', 'albumartist', 'tracknumber', 'tracktotal', 'discnumber', 'date', 'isrc', 'release_id')

    def fill_facts(self, paths=None) -> dict:
        """{path: {field: value}} of the facts a file's tags may be filled in from: CURRENT, from a verified release (level 3 or
        stronger) and supplied by MusicBrainz. A suggested or conflicting fact is never in the answer, so it can never be written.
        The disc count of the release is added as ``disctotal``. ``paths`` limits the answer (a set), else every track."""
        marks = ','.join('?' * len(self.FILL))
        with self.database.read() as db:
            rows = db.execute(f"""SELECT entity_key, field, value FROM metadata_facts AS fact
                                  WHERE entity_kind='track' AND status='current' AND level<=3 AND provider='musicbrainz'
                                    AND field IN ({marks})
                                    AND EXISTS (SELECT 1 FROM tracks AS t JOIN match_results AS m ON m.path=t.path
                                        WHERE t.path=fact.entity_key AND m.recording_status IN ('AUTO_APPROVED','USER_APPROVED')
                                          AND m.file_size=t.size AND m.file_mtime_ns=t.mtime_ns
                                          AND (NOT EXISTS (SELECT 1 FROM file_instances AS fi
                                                           WHERE fi.path=t.path AND fi.state='present')
                                               OR EXISTS (SELECT 1 FROM file_instances AS fi
                                                          WHERE fi.path=t.path AND fi.state='present'
                                                            AND fi.instance_id=m.instance_id)))""", self.FILL).fetchall()
            totals = {r['entity_key']: r['value'] for r in db.execute(
                """SELECT entity_key, value FROM metadata_facts WHERE entity_kind='release' AND field='disctotal'
                   AND status='current' AND provider='musicbrainz'""")}
        out = {}
        for r in rows:
            if paths is None or r['entity_key'] in paths:
                out.setdefault(r['entity_key'], {})[r['field']] = r['value']
        for facts in out.values():
            if facts.get('release_id') in totals:
                facts['disctotal'] = totals[facts['release_id']]
        return out

    def drop_missing_tracks(self) -> int:
        """Forget track facts whose path is no longer in the library (a file removed, or moved and re-scanned). They are
        derived data: a later enrichment rebuilds them from the stored results and the cache, without a request."""
        with self.database.write() as db:
            return db.execute("""DELETE FROM metadata_facts WHERE entity_kind='track'
                                 AND entity_key NOT IN (SELECT path FROM tracks)""").rowcount

    def mark_stale_tracks(self) -> int:
        """Retire provider facts when the approved recording no longer belongs to this file instance.

        Human facts remain as history; a new approval can rebuild provider facts. Legacy
        path-only matches are not trusted once a file instance is registered.
        """
        with self.database.write() as db:
            return db.execute("""UPDATE metadata_facts SET status='suggested'
                WHERE entity_kind='track' AND provider='musicbrainz' AND status='current'
                  AND EXISTS (SELECT 1 FROM tracks t WHERE t.path=metadata_facts.entity_key)
                  AND NOT EXISTS (SELECT 1 FROM tracks t JOIN match_results m ON m.path=t.path
                    WHERE t.path=metadata_facts.entity_key
                      AND m.recording_status IN ('AUTO_APPROVED','USER_APPROVED')
                      AND m.file_size=t.size AND m.file_mtime_ns=t.mtime_ns
                      AND (NOT EXISTS (SELECT 1 FROM file_instances fi
                                       WHERE fi.path=t.path AND fi.state='present')
                           OR EXISTS (SELECT 1 FROM file_instances fi
                                      WHERE fi.path=t.path AND fi.state='present'
                                        AND fi.instance_id=m.instance_id)))""").rowcount

    def mark_stale_human_facts(self) -> int:
        """Keep historical corrections but stop presenting one for a replaced file."""
        with self.database.write() as db:
            return db.execute("""UPDATE metadata_facts SET status='suggested'
                WHERE entity_kind='track' AND provider='human' AND field IN ('title','artist','album')
                  AND status='current' AND evidence LIKE '%manual identity%'
                  AND NOT EXISTS (SELECT 1 FROM manual_identities m
                    JOIN tracks t ON t.path=m.path AND t.size=m.size AND t.mtime_ns=m.mtime_ns
                    LEFT JOIN file_instances fi ON fi.path=m.path AND fi.state='present'
                    WHERE m.path=metadata_facts.entity_key
                      AND (fi.instance_id=m.instance_id OR fi.instance_id IS NULL))""").rowcount

    def drop_signatures(self, keys) -> int:
        """Forget the settled-album markers of albums that left the library."""
        keys, removed = list(keys), 0
        for start in range(0, len(keys), 500):
            chunk = keys[start:start + 500]
            with self.database.write() as db:
                removed += db.execute(f"""DELETE FROM metadata_facts WHERE entity_kind='release' AND field='signature'
                                       AND provider='meloshelf' AND entity_key IN ({','.join('?' * len(chunk))})""", chunk).rowcount
        return removed

    def counts(self) -> dict:
        """{(field, status): rows} over every track, for reports."""
        with self.database.read() as db:
            rows = db.execute("""SELECT field, status, COUNT(DISTINCT entity_key) AS n FROM metadata_facts
                                 WHERE entity_kind='track' GROUP BY field, status""").fetchall()
        return {(r['field'], r['status']): r['n'] for r in rows}
