"""Compila le sole letture dell'indice usate da Mark. Nessun dato del Mac viene incorporato."""
from pathlib import Path
import ast,json,itertools
queries={}
def registra(testo):
    q=" ".join(testo.split())
    queries[q]='account' if "ZACCOUNT" in q else 'indice'
for file in ('posta_mac','commerciale','crm_fonti','resoconto','jarvis_vi/bollettino','jarvis_vi/invii'):
    tree=ast.parse(Path(file+'.py').read_text())
    for func in tree.body:
        if not isinstance(func,ast.FunctionDef) or func.name not in ('_caselle','leggi','storico','corrispondenza','posta','non_lette','disponibile'):continue
        for n in ast.walk(func):
            if isinstance(n,ast.Call) and getattr(n.func,'attr','')=='execute' and isinstance(n.args[0],ast.Constant):
                registra(n.args[0].value)
            if isinstance(n,ast.Assign) and getattr(n.targets[0],'id','')=='query' and func.name=='corrispondenza':
                # Le due forme del CRM dipendono da etichette Gmail o cartelle IMAP.
                for gmail,dettagli,mid in itertools.product((False,True),(False,True),("coalesce(nullif(m.message_id,0),'r'||m.rowid)","m.rowid")):
                    uscita='inv.message_id IS NOT NULL' if gmail else '(m.mailbox=? OR (m.mailbox!=? AND lower(a.address)=?))'
                    arrivo='ricevuti.message_id IS NOT NULL' if gmail else 'm.mailbox=?'
                    join='LEFT JOIN labels inv ON inv.message_id=m.rowid AND inv.mailbox_id=? LEFT JOIN labels ricevuti ON ricevuti.message_id=m.rowid AND ricevuti.mailbox_id=?' if gmail else ''
                    condizione='1' if dettagli else 'm.read=0'
                    filtro='AND lower(coalesce(d.address,a.address)) IN (?)' if dettagli else ''
                    cartelle=(1,)
                    # Valuta il solo f-string locale del progetto in fase di compilazione.
                    registra(eval(compile(ast.Expression(n.value),file,'eval'),{'__builtins__':{}},locals()))
assert 17<=len(queries)<=22,len(queries)
out='static NSDictionary *letture(void) {return @{\n'+''.join('@'+json.dumps(k)+': @'+json.dumps(v)+',\n' for k,v in queries.items())+'};}\n'
Path(__file__).with_name('Letture.h').write_text(out)
print(len(queries),"letture consentite")
