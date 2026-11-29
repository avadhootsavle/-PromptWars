import os, json, sqlite3, secrets, hashlib, hmac, time, math, re, smtplib, ssl
from datetime import date, datetime
from zoneinfo import ZoneInfo
from http.server import ThreadingHTTPServer, SimpleHTTPRequestHandler
from pathlib import Path
from email.message import EmailMessage
ROOT=Path(__file__).parent
# Optional private local configuration. Existing process environment takes precedence.
def load_local_env():
 path=ROOT/'.env'
 if not path.exists():return
 try:path.chmod(0o600)
 except OSError:pass
 for line in path.read_text().splitlines():
  line=line.strip()
  if not line or line.startswith('#') or '=' not in line:continue
  key,value=line.split('=',1);key=key.strip();value=value.strip().strip('\"').strip("'")
  if key in ('SHOPSENSE_GMAIL_USER','SHOPSENSE_GMAIL_APP_PASSWORD') and value and key not in os.environ:os.environ[key]=value
load_local_env()
DB=Path(os.environ.get('SHOPSENSE_DB',str(ROOT/'data'/'shopsense.db')))
DB.parent.mkdir(parents=True,exist_ok=True)
def db():
 c=sqlite3.connect(DB); c.row_factory=sqlite3.Row; return c
with db() as c:
 c.executescript('''CREATE TABLE IF NOT EXISTS users(id INTEGER PRIMARY KEY,email TEXT UNIQUE,password TEXT,salt TEXT,shop TEXT,area TEXT); CREATE TABLE IF NOT EXISTS sessions(token TEXT PRIMARY KEY,user_id INTEGER,expires REAL); CREATE TABLE IF NOT EXISTS records(user_id INTEGER PRIMARY KEY,items TEXT DEFAULT '[]',ledger TEXT DEFAULT '[]');''')
with db() as c:
 if 'onboarded' not in [r[1] for r in c.execute('PRAGMA table_info(users)')]: c.execute('ALTER TABLE users ADD COLUMN onboarded INTEGER DEFAULT 0')
with db() as c:
 for column in ('khata','suppliers','contacts','campaigns','sales'):
  if column not in [r[1] for r in c.execute('PRAGMA table_info(records)')]:c.execute(f"ALTER TABLE records ADD COLUMN {column} TEXT DEFAULT '[]'")
def status_date_expired(expiry):
 try:return date.fromisoformat(expiry)<datetime.now(ZoneInfo('Asia/Kolkata')).date()
 except (ValueError,TypeError):return True
class Handler(SimpleHTTPRequestHandler):
 def __init__(self,*a,**k): super().__init__(*a,directory=str(ROOT/'dist'),**k)
 def reply(self,status,data,cookie=None):
  self.send_response(status); self.send_header('Content-Type','application/json'); self.send_header('Cache-Control','no-store'); self.send_header('X-Content-Type-Options','nosniff')
  if cookie: self.send_header('Set-Cookie',cookie)
  self.end_headers(); self.wfile.write(json.dumps(data).encode())
 def user(self,c):
  cookies=dict(p.strip().split('=',1) for p in self.headers.get('Cookie','').split(';') if '=' in p)
  return c.execute('SELECT users.* FROM sessions JOIN users ON users.id=sessions.user_id WHERE token=? AND expires>?',(cookies.get('session',''),time.time())).fetchone()
 def do_GET(self):
  if not self.path.startswith('/api/'): return super().do_GET()
  if self.path!='/api/workspace':return self.reply(404,{'error':'Not found'})
  with db() as c:
   u=self.user(c)
   if not u:return self.reply(401,{'error':'Please sign in.'})
   r=c.execute('SELECT * FROM records WHERE user_id=?',(u['id'],)).fetchone()
   return self.reply(200,{'shop':u['shop'],'area':u['area'],'onboarded':bool(u['onboarded']),'items':json.loads(r['items']),'ledger':json.loads(r['ledger']),'khata':json.loads(r['khata']),'suppliers':json.loads(r['suppliers']),'contacts':json.loads(r['contacts']),'campaigns':json.loads(r['campaigns']),'sales':json.loads(r['sales']),'email_configured':bool(os.environ.get('SHOPSENSE_GMAIL_USER','').strip() and os.environ.get('SHOPSENSE_GMAIL_APP_PASSWORD','').strip())})
 def do_POST(self):
  if self.headers.get('Origin') and self.headers['Origin'] not in ('http://'+self.headers.get('Host',''),'https://'+self.headers.get('Host','')):return self.reply(403,{'error':'Invalid origin'})
  try:
   size=int(self.headers.get('Content-Length',0))
   if not 0<size<=1000000:raise ValueError('Request too large')
   d=json.loads(self.rfile.read(size))
   if not isinstance(d,dict):raise ValueError('Expected a JSON object')
   with db() as c:
    c.execute('BEGIN IMMEDIATE')
    if self.path in ('/api/signup','/api/login'):
     email=str(d.get('email','')).strip().lower(); pw=str(d.get('password',''))
     if not re.fullmatch(r'[^\s@]+@[^\s@]+\.[^\s@]+',email) or len(email)>254 or not 10<=len(pw)<=200:raise ValueError('Use a valid email and a password of 10–200 characters.')
     if self.path.endswith('signup'):
      shop=str(d.get('shop','')).strip(); area=str(d.get('area','')).strip()
      if not shop or len(shop)>80 or len(area)>80:raise ValueError('Enter your shop name and neighborhood (up to 80 characters).')
      salt=secrets.token_hex(16); hashed=hashlib.scrypt(pw.encode(),salt=salt.encode(),n=16384,r=8,p=1).hex()
      try:
       uid=c.execute('INSERT INTO users(email,password,salt,shop,area) VALUES(?,?,?,?,?)',(email,hashed,salt,shop,area)).lastrowid
      except sqlite3.IntegrityError:raise ValueError('An account already exists for this email. Please sign in.')
      c.execute('INSERT INTO records(user_id) VALUES(?)',(uid,))
     else:
      u=c.execute('SELECT * FROM users WHERE email=?',(email,)).fetchone()
      if not u or not hmac.compare_digest(u['password'],hashlib.scrypt(pw.encode(),salt=u['salt'].encode(),n=16384,r=8,p=1).hex()):return self.reply(401,{'error':'Email or password is incorrect.'})
      uid=u['id']
     token=secrets.token_urlsafe(32); c.execute('INSERT INTO sessions VALUES(?,?,?)',(token,uid,time.time()+86400))
     return self.reply(200,{'ok':True},f'session={token}; HttpOnly; SameSite=Strict; Path=/; Max-Age=86400')
    u=self.user(c)
    if not u:return self.reply(401,{'error':'Please sign in.'})
    if self.path=='/api/logout':
     c.execute('DELETE FROM sessions WHERE user_id=?',(u['id'],));return self.reply(200,{'ok':True},'session=; HttpOnly; SameSite=Strict; Path=/; Max-Age=0')
    if self.path=='/api/onboarding':
     c.execute('UPDATE users SET onboarded=1 WHERE id=?',(u['id'],))
    elif self.path=='/api/items':
     items=d.get('items')
     if not isinstance(items,list) or len(items)>5000:raise ValueError('Invalid inventory')
     seen=set()
     for p in items:
      if not isinstance(p,dict) or not isinstance(p.get('name'),str) or not 1<=len(p['name'])<=80:raise ValueError('Invalid product name')
      if type(p.get('id')) is not int or not 0<p['id']<=9007199254740991 or p['id'] in seen:raise ValueError('Invalid or duplicate product ID')
      seen.add(p['id'])
      try: date.fromisoformat(p.get('expiry',''))
      except (ValueError,TypeError):raise ValueError('Enter a valid expiry date')
      if not p['name'].strip():raise ValueError('Enter a product name')
      for key in ('qty','price','cost','daily'):
       if type(p.get(key)) not in (int,float) or not math.isfinite(p[key]) or not 0<=p[key]<=1e9:raise ValueError('Invalid product amount')
      if p['qty']!=int(p['qty']) or p['price']<=0:raise ValueError('Stock must be whole units and selling price must be positive')
     c.execute('UPDATE records SET items=? WHERE user_id=?',(json.dumps(items),u['id']))
    elif self.path=='/api/contact-preference':
     contact_id=d.get('id'); opted=d.get('opted_in')
     if not isinstance(contact_id,str) or type(opted) is not bool:raise ValueError('Invalid customer email preference.')
     rows=json.loads(c.execute('SELECT contacts FROM records WHERE user_id=?',(u['id'],)).fetchone()[0]); contact=next((x for x in rows if x['id']==contact_id),None)
     if not contact:raise ValueError('Customer not found.')
     contact['opted_in']=opted;contact['preference_updated']=datetime.now(ZoneInfo('Asia/Kolkata')).date().isoformat()
     c.execute('UPDATE records SET contacts=? WHERE user_id=?',(json.dumps(rows),u['id']))
    elif self.path=='/api/sale':
     item_id=d.get('item_id'); qty=d.get('qty'); customer=str(d.get('customer','')).strip(); method=d.get('method')
     if type(item_id) is not int or type(qty) is not int or not 1<=qty<=100000 or not customer or len(customer)>80 or method not in ('cash','upi','card','bank','khata'):raise ValueError('Enter a customer, product, whole quantity, and payment method.')
     items=json.loads(c.execute('SELECT items FROM records WHERE user_id=?',(u['id'],)).fetchone()[0]); product=next((x for x in items if x['id']==item_id),None)
     if not product or product['qty']<qty or status_date_expired(product['expiry']):raise ValueError('Product unavailable, expired, or insufficient stock.')
     total=round(product['price']*qty,2);product['qty']-=qty;stamp=datetime.now(ZoneInfo('Asia/Kolkata')).date().isoformat();sid=secrets.token_hex(8)
     sales=json.loads(c.execute('SELECT sales FROM records WHERE user_id=?',(u['id'],)).fetchone()[0]);sales.insert(0,{'id':sid,'date':stamp,'customer':customer,'item_id':item_id,'product':product['name'],'qty':qty,'unit_price':product['price'],'total':total,'method':method})
     c.execute('UPDATE records SET items=?,sales=? WHERE user_id=?',(json.dumps(items),json.dumps(sales),u['id']))
     if method=='khata':
      khata=json.loads(c.execute('SELECT khata FROM records WHERE user_id=?',(u['id'],)).fetchone()[0]);khata.append({'id':sid,'customer':customer,'amount':total,'kind':'credit','note':f'{qty} × {product["name"]}','due':'','method':'','date':stamp});c.execute('UPDATE records SET khata=? WHERE user_id=?',(json.dumps(khata),u['id']))
     else:
      ledger=json.loads(c.execute('SELECT ledger FROM records WHERE user_id=?',(u['id'],)).fetchone()[0]);ledger.insert(0,{'id':sid,'amount':total,'kind':'payment','method':method,'note':f'Sale: {qty} × {product["name"]} to {customer}','date':stamp});c.execute('UPDATE records SET ledger=? WHERE user_id=?',(json.dumps(ledger),u['id']))
     return self.reply(200,{'ok':True,'sale':sales[0]})
    elif self.path=='/api/contacts':
     contact=str(d.get('name','')).strip(); email=str(d.get('email','')).strip().lower()
     if not contact or len(contact)>80 or not re.fullmatch(r'[^\s@]+@[^\s@]+\.[^\s@]+',email) or len(email)>254:raise ValueError('Enter a name and valid email address.')
     rows=json.loads(c.execute('SELECT contacts FROM records WHERE user_id=?',(u['id'],)).fetchone()[0])
     if any(x['email']==email for x in rows):raise ValueError('This email is already in your customer list.')
     rows.append({'id':secrets.token_hex(8),'name':contact,'email':email,'opted_in':True,'added':datetime.now(ZoneInfo('Asia/Kolkata')).date().isoformat()})
     c.execute('UPDATE records SET contacts=? WHERE user_id=?',(json.dumps(rows),u['id']))
    elif self.path=='/api/campaign':
     item_id=d.get('item_id'); subject=str(d.get('subject','')).strip(); body=str(d.get('body','')).strip(); ids=d.get('contact_ids')
     if type(item_id) is not int or not subject or len(subject)>180 or not body or len(body)>5000 or not isinstance(ids,list) or not 1<=len(ids)<=50:raise ValueError('Choose a product, add a subject and message, and select 1 to 50 opted-in customers.')
     rows=json.loads(c.execute('SELECT contacts FROM records WHERE user_id=?',(u['id'],)).fetchone()[0]); chosen=[x for x in rows if x['id'] in ids and x['opted_in']]
     if len(chosen)!=len(set(ids)):raise ValueError('Recipients must be opted-in customers in your list.')
     item=next((x for x in json.loads(c.execute('SELECT items FROM records WHERE user_id=?',(u['id'],)).fetchone()[0]) if x['id']==item_id),None)
     if not item:raise ValueError('Product not found in your inventory.')
     sender=os.environ.get('SHOPSENSE_GMAIL_USER','').strip(); password=os.environ.get('SHOPSENSE_GMAIL_APP_PASSWORD','').replace(' ','')
     if not sender or not password:return self.reply(503,{'error':'Email sending is not configured on this server. Campaigns are not sent.'})
     msg=EmailMessage();msg['Subject']=subject;msg['From']=sender;msg['To']=sender;msg.set_content(body);msg.add_alternative('<div style="font-family:Arial;white-space:pre-wrap">'+__import__('html').escape(body)+'</div><p><small>Shared by '+__import__('html').escape(u['shop'])+'. Reply to opt out of future offers.</small></p>',subtype='html')
     sent=[];failed=[]
     for recipient in chosen:
      try:
       mail=EmailMessage();mail['Subject']=subject;mail['From']=sender;mail['To']=recipient['email'];mail.set_content(body+'\n\nYou received this because you opted in to offers from '+u['shop']+'. Reply to this email to opt out.')
       mail.add_alternative('<div style="font-family:Arial;white-space:pre-wrap">'+__import__('html').escape(body)+'</div><p><small>You received this because you opted in to offers from '+__import__('html').escape(u['shop'])+'. Reply to this email to opt out.</small></p>',subtype='html')
       with smtplib.SMTP_SSL('smtp.gmail.com',465,context=ssl.create_default_context(),timeout=15) as server:server.login(sender,password);server.send_message(mail)
       sent.append(recipient['id'])
      except Exception:failed.append(recipient['id'])
     summary={'id':secrets.token_hex(8),'subject':subject,'item':item['name'],'sent':len(sent),'failed':len(failed),'date':datetime.now(ZoneInfo('Asia/Kolkata')).isoformat(),'status':'sent' if not failed else ('partial' if sent else 'failed')}
     campaigns=json.loads(c.execute('SELECT campaigns FROM records WHERE user_id=?',(u['id'],)).fetchone()[0]);campaigns.insert(0,summary);c.execute('UPDATE records SET campaigns=? WHERE user_id=?',(json.dumps(campaigns),u['id']))
     return self.reply(200,{'ok':True,'campaign':summary})
    elif self.path=='/api/suppliers':
     name=str(d.get('name','')).strip(); phone=str(d.get('phone','')).strip(); category=str(d.get('category','')).strip()
     if not name or len(name)>80 or len(category)>80 or (phone and not re.fullmatch(r'[6-9][0-9]{9}',phone)):raise ValueError('Enter a supplier name and a valid 10-digit Indian mobile number, or leave the number blank.')
     rows=json.loads(c.execute('SELECT suppliers FROM records WHERE user_id=?',(u['id'],)).fetchone()[0])
     rows.append({'id':secrets.token_hex(8),'name':name,'phone':phone,'category':category})
     c.execute('UPDATE records SET suppliers=? WHERE user_id=?',(json.dumps(rows),u['id']))
    elif self.path=='/api/khata':
     customer=str(d.get('customer','')).strip(); amount=float(d.get('amount',0)); kind=d.get('kind'); note=str(d.get('note','')).strip(); due=str(d.get('due','')).strip(); method=d.get('method','cash')
     if not customer or len(customer)>80 or not math.isfinite(amount) or not .01<=amount<=1e9 or kind not in ('credit','repayment') or not note or len(note)>200 or method not in ('cash','upi','card','bank'):raise ValueError('Enter a customer, valid amount, entry type and description.')
     if due:
      if not re.fullmatch(r'\d{4}-\d{2}-\d{2}',due):raise ValueError('Enter a valid due date')
      date.fromisoformat(due)
     rows=json.loads(c.execute('SELECT khata FROM records WHERE user_id=?',(u['id'],)).fetchone()[0]); key=customer.casefold()
     existing=next((r['customer'] for r in rows if r['customer'].casefold()==key),None)
     if existing:customer=existing
     balance=sum(round(r['amount']*100)*(1 if r['kind']=='credit' else -1) for r in rows if r['customer'].casefold()==key)
     if kind=='repayment' and round(amount*100)>balance:raise ValueError('Repayment cannot exceed the outstanding balance.')
     stamp=datetime.now(ZoneInfo('Asia/Kolkata')).date().isoformat(); entry_id=secrets.token_hex(8)
     rows.append({'id':entry_id,'customer':customer,'amount':round(amount,2),'kind':kind,'note':note,'due':due if kind=='credit' else '', 'method':method if kind=='repayment' else '', 'date':stamp})
     c.execute('UPDATE records SET khata=? WHERE user_id=?',(json.dumps(rows),u['id']))
     if kind=='repayment':
      ledger=json.loads(c.execute('SELECT ledger FROM records WHERE user_id=?',(u['id'],)).fetchone()[0]);ledger.insert(0,{'id':entry_id,'amount':round(amount,2),'kind':'payment','method':method,'note':'Khata repayment: '+customer,'date':stamp})
      c.execute('UPDATE records SET ledger=? WHERE user_id=?',(json.dumps(ledger),u['id']))
    elif self.path=='/api/ledger':
     amount=float(d.get('amount',0)); kind=d.get('kind'); note=str(d.get('note','')).strip();method=d.get('method','cash')
     if method not in ('cash','upi','card','bank'):raise ValueError('Select a valid payment method')
     if not math.isfinite(amount) or not 0.01<=amount<=1e9 or kind not in ('payment','withdrawal','expense') or not note or len(note)>200:raise ValueError('Enter a valid amount and description.')
     rows=json.loads(c.execute('SELECT ledger FROM records WHERE user_id=?',(u['id'],)).fetchone()[0]); rows.insert(0,{'id':secrets.token_hex(8),'amount':round(amount,2),'kind':kind,'method':method,'note':note,'date':datetime.now(ZoneInfo('Asia/Kolkata')).date().isoformat()}); c.execute('UPDATE records SET ledger=? WHERE user_id=?',(json.dumps(rows),u['id']))
    else:return self.reply(404,{'error':'Not found'})
    return self.reply(200,{'ok':True})
  except (ValueError,TypeError,KeyError,UnicodeDecodeError) as e:return self.reply(400,{'error':str(e)})
if __name__=='__main__':
 port=int(os.environ.get('PORT','8081'))
 print(f'ShopSense running at http://localhost:{port}',flush=True)
 ThreadingHTTPServer(('127.0.0.1',port),Handler).serve_forever()
