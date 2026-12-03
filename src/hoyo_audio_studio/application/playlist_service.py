class PlaylistService:
    def __init__(self, database):
        self.db = database

    def list(self):
        with self.db.connect() as con:
            return [dict(r) for r in con.execute('SELECT p.*,count(i.audio_id) AS count FROM playlists p LEFT JOIN playlist_items i ON p.id=i.playlist_id GROUP BY p.id ORDER BY p.id')]

    def create(self, name):
        if not name.strip():
            raise ValueError('歌单名称不能为空')
        with self.db.connect() as con:
            return con.execute('INSERT INTO playlists(name) VALUES(?)', (name.strip(),)).lastrowid

    def rename(self, playlist_id, name):
        if not name.strip():
            raise ValueError('歌单名称不能为空')
        with self.db.connect() as con:
            con.execute('UPDATE playlists SET name=? WHERE id=?', (name.strip(), playlist_id))

    def delete(self, playlist_id):
        with self.db.connect() as con:
            con.execute('DELETE FROM playlists WHERE id=?', (playlist_id,))

    def items(self, playlist_id=None, special=None):
        with self.db.connect() as con:
            if special == 'favorites':
                join, where, args, order = 'JOIN favorites i ON i.audio_id=a.id', '', (), 'a.id'
            elif special == 'recent':
                join, where, args, order = 'JOIN (SELECT audio_id,max(id) AS last_play FROM playback_history GROUP BY audio_id) i ON i.audio_id=a.id', '', (), 'i.last_play DESC'
            else:
                join, where, args, order = 'JOIN playlist_items i ON i.audio_id=a.id', 'WHERE i.playlist_id=?', (playlist_id,), 'i.position'
            return [dict(r) for r in con.execute("SELECT a.*,COALESCE(b.display_name,m.media_id,a.path) AS name,COALESCE(b.category,'音频') AS category FROM audio_files a LEFT JOIN bgm_tracks b ON b.audio_id=a.id LEFT JOIN media_versions v ON v.id=a.version_id LEFT JOIN media_assets m ON m.id=v.asset_id " + join + ' ' + where + ' ORDER BY ' + order, args)]

    def add(self, playlist_id, audio_ids):
        with self.db.connect() as con:
            position = con.execute('SELECT COALESCE(max(position),-1)+1 FROM playlist_items WHERE playlist_id=?', (playlist_id,)).fetchone()[0]
            for aid in dict.fromkeys(audio_ids):
                if not con.execute('SELECT 1 FROM playlist_items WHERE playlist_id=? AND audio_id=?', (playlist_id, aid)).fetchone():
                    con.execute('INSERT INTO playlist_items VALUES(?,?,?)', (playlist_id, position, aid))
                    position += 1

    def reorder(self, playlist_id, audio_ids):
        with self.db.connect() as con:
            existing = [r[0] for r in con.execute('SELECT audio_id FROM playlist_items WHERE playlist_id=?', (playlist_id,))]
            if set(existing) != set(audio_ids) or len(existing) != len(audio_ids):
                raise ValueError('重排列表必须包含歌单中全部音乐且不能重复')
            con.execute('DELETE FROM playlist_items WHERE playlist_id=?', (playlist_id,))
            con.executemany('INSERT INTO playlist_items VALUES(?,?,?)', [(playlist_id, i, aid) for i, aid in enumerate(audio_ids)])

    def remove(self, playlist_id, audio_ids):
        with self.db.connect() as con:
            con.executemany('DELETE FROM playlist_items WHERE playlist_id=? AND audio_id=?', [(playlist_id, aid) for aid in audio_ids])
