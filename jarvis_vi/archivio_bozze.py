"""Archivio locale della casella personale. Mai serializzare token o timer di conferma."""
import json,os,sqlite3,time,uuid,tempfile,threading
from pathlib import Path
from contextlib import contextmanager,closing

LOCK=threading.RLock()
BASE=Path(__file__).parent
ACCOUNT='info@andreadesign.it'
def percorso(db):
    return Path(db).resolve().parent/'bozze-mark.sqlite3'

def backup(db):
    p=percorso(db)
    if not p.exists(): return
    with LOCK:
        fd,name=tempfile.mkstemp(dir=p.parent,prefix='.bozze-')
        os.close(fd)
        try:
            with closing(sqlite3.connect(p)) as src, closing(sqlite3.connect(name)) as dest:
                src.backup(dest)
                if dest.execute('pragma quick_check').fetchone()[0]!='ok':
                    raise OSError('Copia non valida')
            os.replace(name,str(p)+'.bak')
        finally:
            Path(name).unlink(missing_ok=True)

def apri(db):
    p=percorso(db)
    if not p.exists():
        os.close(os.open(p,os.O_CREAT|os.O_EXCL|os.O_RDWR,0o600))
    con=sqlite3.connect(p,timeout=8)
    con.row_factory=sqlite3.Row
    if con.execute('pragma user_version').fetchone()[0]==0:
        con.execute('pragma journal_mode=WAL')
        con.executescript((BASE/'bozze.sql').read_text())
    return con

class Archivio:
    def __init__(self,con,owner,fonte):
        self.con,self.owner,self.fonte=con,owner,fonte
        row=con.execute('select state from working_memory where owner=?',(owner,)).fetchone()
        self.mem=json.loads(row[0]) if row else {}
        self.righe=list(con.execute("select draft_id,ordinal,recipient,subject,status,revision,updated_at,delivery,idempotency_key from email_drafts where owner=? and status in ('draft','pending_confirmation','failed') order by ordinal",(owner,)))
        live={r['draft_id'] for r in self.righe}
        self.stack=[k for k in self.mem.get('active_thread_stack',[]) if k in live]
        self.active=self.mem.get("active_entity")
        if self.active not in live:self.active=None

    def focus(self,k):
        self.active=k
        if k:self.stack=[k]+[x for x in self.stack if x!=k]
    def get(self,k):
        if not k:return
        r=self.con.execute('select * from email_drafts where owner=? and draft_id=?',(self.owner,k)).fetchone()
        if not r:return
        memo=json.loads(r['memo'])
        if 'risultati' in memo:memo['risultati']=[Path(p) for p in memo['risultati']]
        return dict(memo,a=r['recipient'] or '',oggetto=r['subject'] or '',corpo=r['body'] or '')
    def save(self,s,k=None,status='draft',fingerprint=None):
        now=int(time.time())
        self.con.execute("update email_drafts set status='draft' where owner=? and status='pending_confirmation'",(self.owner,))
        memo={x:s[x] for x in ('files','attende_file','attende_scelta_allegati','oggetto_proposto','stato','da_assegnare','frammento','richiesta','tono','ultimo_passo') if x in s}
        memo.setdefault('files',[])
        if 'risultati' in s:memo['risultati']=[str(p) for p in s['risultati']]
        if 'stato' in memo:
            memo['stato']={x:v for x,v in memo['stato'].items() if x not in ('dettatura_fino','codice','uscita')}
        if not k:
            k=uuid.uuid4().hex
            n=self.con.execute("select coalesce(max(ordinal),0)+1 from email_drafts where owner=?",(self.owner,)).fetchone()[0]
            self.con.execute("""insert into email_drafts(draft_id,thread_id,owner,account_id,status,source_channel,created_at,updated_at,ordinal,revision,memo)
                values(?,?,?,?,'draft',?,?,?,?,0,'{}')""",(k,uuid.uuid4().hex,self.owner,ACCOUNT,self.fonte,now,now,n))
        self.con.execute("""update email_drafts set recipient=?,subject=?,body=?,status=?,updated_at=?,memo=?,revision=revision+1,idempotency_key=?,delivery=NULL where owner=? and draft_id=?""",
                (s.get('a'),s.get('oggetto'),s.get('corpo'),status,now,json.dumps(memo,ensure_ascii=False),fingerprint,self.owner,k))
        self.focus(k)
        return k
    def stato(self,k,stato,esito=None):
        self.con.execute("update email_drafts set status=?,delivery=?,updated_at=?,revision=revision+1 where draft_id=? and owner=?",
                         (stato,esito,int(time.time()),k,self.owner))
        if stato in ('sent','discarded','archived'):
            self.stack=[x for x in self.stack if x!=k]
            if self.active==k:self.active=None
    def commit(self):
        self.mem.update(active_entity=self.active,active_thread_stack=self.stack)
        self.mem['queue']=[k for k in self.mem.get('queue',[]) if k in self.stack]
        if self.mem.get('discard') not in self.stack:self.mem.pop('discard',None)
        self.mem["threads"]=len(self.stack)
        self.con.execute('insert or replace into working_memory values(?,?)',(self.owner,json.dumps(self.mem,ensure_ascii=False)))
        self.con.commit()

@contextmanager
def sessione(db,owner,fonte,*,copia=False):
    with LOCK, closing(apri(db)) as con:
        con.execute("begin immediate")
        arch=Archivio(con,owner,fonte)
        yield arch
        arch.commit()
        if copia:
            try:backup(db)
            except (OSError,sqlite3.Error):
                print("Copia delle bozze non aggiornata",flush=True)
