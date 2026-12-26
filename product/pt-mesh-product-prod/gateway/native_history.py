"""Host-local Mesh chat transcript; native memories and task ledgers stay separate."""
import hashlib
from pathlib import Path
import secrets
import sqlite3
import threading
import time


class NativeHistory:
    def __init__(self, home, gateway):
        root=Path(home)/'.progretech-mesh/native-chat'
        root.mkdir(parents=True,exist_ok=True,mode=0o700)
        path=root/(hashlib.sha256(gateway.encode()).hexdigest()+'.sqlite3')
        self.db=sqlite3.connect(path,check_same_thread=False)
        path.chmod(0o600)
        self.lock=threading.RLock()
        self.db.row_factory=sqlite3.Row
        self.db.executescript('''
            PRAGMA journal_mode=WAL;
            CREATE TABLE IF NOT EXISTS threads(agent TEXT PRIMARY KEY, thread TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS events(seq INTEGER PRIMARY KEY, agent TEXT NOT NULL,
                thread TEXT NOT NULL, speaker TEXT NOT NULL, text TEXT NOT NULL, created REAL NOT NULL);
            CREATE INDEX IF NOT EXISTS agent_events ON events(agent,seq);
        ''')

    def thread(self, agent):
        with self.lock, self.db:
            self.db.execute('INSERT OR IGNORE INTO threads VALUES(?,?)',(agent,secrets.token_hex(16)))
            return self.db.execute('SELECT thread FROM threads WHERE agent=?',(agent,)).fetchone()[0]

    def new(self, agent):
        with self.lock,self.db:
            self.db.execute('INSERT OR REPLACE INTO threads VALUES(?,?)',(agent,secrets.token_hex(16)))
        return {'started':True,'history_preserved':True}

    def append(self, agent, thread, speaker, text):
        if not isinstance(text,str) or not text.strip():return
        with self.lock,self.db:
            self.db.execute('INSERT INTO events(agent,thread,speaker,text,created) VALUES(?,?,?,?,?)',
                            (agent,thread,speaker,text[:100000],time.time()))

    def history(self, agent):
        with self.lock:
            rows=self.db.execute('SELECT * FROM events WHERE agent=? ORDER BY seq DESC LIMIT 100',(agent,)).fetchall()
        return {'enabled':True,'events':[{**dict(row),'origin':'mesh'} for row in reversed(rows)],
                'scope':'Mesh conversations on this native host; external sessions remain native'}

    def messages(self, agent, thread):
        with self.lock:
            rows=self.db.execute("SELECT speaker,text FROM events WHERE agent=? AND thread=? AND speaker IN ('user','assistant') ORDER BY seq DESC LIMIT 20",(agent,thread)).fetchall()
        selected=[];size=0
        for row in rows:
            if size+len(row['text'])>16000:break
            size+=len(row['text']);selected.append({'role':row['speaker'],'content':row['text']})
        return list(reversed(selected))
