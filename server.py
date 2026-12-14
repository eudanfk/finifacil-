#!/usr/bin/env python3
"""FiniFácil — sistema privado de finanças pessoais — somente biblioteca padrão do Python.
Banco SQLite local, login por e-mail com hash PBKDF2, sessão por cookie httpOnly
e recuperação de senha por token com expiração (enviado por SMTP, se configurado).
"""
import base64, csv, hashlib, hmac, html, io, json, os, re, secrets, smtplib, sqlite3, ssl, time, unicodedata, zipfile
import xml.etree.ElementTree as ET
from datetime import date, timedelta, datetime, timezone
from email.message import EmailMessage
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from http.cookies import SimpleCookie
from urllib.parse import urlparse, parse_qs

BASE = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.environ.get("DATA_DIR", os.path.join(BASE, "data"))
DB_PATH = os.path.join(DATA_DIR, "financas.db")
PORT = int(os.environ.get("PORT", "8080"))
# Conta inicial: ADMIN_EMAIL + ADMIN_PASSWORD (usados só na primeira subida).
# Compatibilidade: ADMIN_USER antigo ainda é aceito se contiver um e-mail;
# se ADMIN_EMAIL estiver definido, uma conta antiga com o ADMIN_USER é migrada para ele.
ADMIN_EMAIL = os.environ.get("ADMIN_EMAIL", "").strip().lower()
ADMIN_USER = os.environ.get("ADMIN_USER", "").strip().lower()
if not ADMIN_EMAIL and "@" in ADMIN_USER:
    ADMIN_EMAIL = ADMIN_USER
ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD", "")
# Recuperação de senha por e-mail (opcional; sem SMTP, o link vai para o log do servidor)
APP_URL = os.environ.get("APP_URL", "").strip().rstrip("/")
SMTP_HOST = os.environ.get("SMTP_HOST", "").strip()
SMTP_PORT = int(os.environ.get("SMTP_PORT", "587") or 587)
SMTP_USER = os.environ.get("SMTP_USER", "").strip()
SMTP_PASSWORD = os.environ.get("SMTP_PASSWORD", "")
SMTP_FROM = os.environ.get("SMTP_FROM", "").strip() or SMTP_USER
SESSION_DAYS = 30
RESET_TOKEN_TTL = 3600  # link de redefinição válido por 1 hora
login_attempts = {}   # ip -> [timestamps] (falhas de login)
forgot_attempts = {}  # ip -> [timestamps] (pedidos de link de redefinição)
reset_attempts = {}   # ip -> [timestamps] (tentativas de redefinir com token)
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")

def normalize_email(value):
    return str(value or "").strip().lower()

def valid_email(value):
    return bool(EMAIL_RE.match(normalize_email(value)))

os.makedirs(DATA_DIR, exist_ok=True)

def db():
    con = sqlite3.connect(DB_PATH)
    con.row_factory = sqlite3.Row
    return con

def _table_cols(con, table):
    return [r[1] for r in con.execute(f"PRAGMA table_info({table})")]

def init_db():
    con = db()
    # Migração: versões antigas usavam users(username)/sessions(username).
    # O login agora é por e-mail: renomeia a coluna preservando contas e sessões.
    if _table_cols(con, "users") and "email" not in _table_cols(con, "users"):
        con.execute("ALTER TABLE users RENAME COLUMN username TO email")
        con.execute("UPDATE users SET email=lower(trim(email))")
    if _table_cols(con, "sessions") and "email" not in _table_cols(con, "sessions"):
        con.execute("ALTER TABLE sessions RENAME COLUMN username TO email")
        con.execute("UPDATE sessions SET email=lower(trim(email))")
    con.executescript("""
    CREATE TABLE IF NOT EXISTS users(email TEXT PRIMARY KEY, pw TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS sessions(token_hash TEXT PRIMARY KEY, email TEXT, expires INTEGER);
    CREATE TABLE IF NOT EXISTS password_resets(
      token_hash TEXT PRIMARY KEY, email TEXT NOT NULL,
      expires INTEGER NOT NULL, used_at INTEGER);
    CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY, value TEXT);
    CREATE TABLE IF NOT EXISTS transactions(
      id INTEGER PRIMARY KEY AUTOINCREMENT, type TEXT CHECK(type IN ('income','expense')),
      amount_cents INTEGER NOT NULL, category TEXT NOT NULL, description TEXT DEFAULT '',
      date TEXT NOT NULL, recurrence TEXT DEFAULT 'none', recurrence_end TEXT);
    CREATE TABLE IF NOT EXISTS category_budgets(category TEXT PRIMARY KEY, limit_cents INTEGER NOT NULL);
    CREATE TABLE IF NOT EXISTS imports(
      id TEXT PRIMARY KEY, created_at INTEGER, summary TEXT, balance_adjust_cents INTEGER DEFAULT 0);
    CREATE TABLE IF NOT EXISTS goals(
      id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL,
      target_cents INTEGER NOT NULL, saved_cents INTEGER DEFAULT 0, deadline TEXT);
    """)
    cols = [r[1] for r in con.execute("PRAGMA table_info(transactions)")]
    if "import_id" not in cols:
        con.execute("ALTER TABLE transactions ADD COLUMN import_id TEXT")
    defaults = {"initial_balance_cents":"0","monthly_budget_cents":"0",
                "variable_estimate_cents":"","include_variable":"1"}
    for k,v in defaults.items():
        con.execute("INSERT OR IGNORE INTO settings VALUES(?,?)",(k,v))
    if ADMIN_EMAIL and valid_email(ADMIN_EMAIL):
        row = con.execute("SELECT email FROM users WHERE email=?",(ADMIN_EMAIL,)).fetchone()
        if not row and ADMIN_USER and ADMIN_USER != ADMIN_EMAIL:
            # Conta antiga criada com ADMIN_USER (sem e-mail): migra para o ADMIN_EMAIL.
            old = con.execute("SELECT email FROM users WHERE email=?",(ADMIN_USER,)).fetchone()
            if old:
                con.execute("UPDATE users SET email=? WHERE email=?",(ADMIN_EMAIL, ADMIN_USER))
                con.execute("UPDATE sessions SET email=? WHERE email=?",(ADMIN_EMAIL, ADMIN_USER))
                row = True
        if not row and ADMIN_PASSWORD:
            con.execute("INSERT INTO users VALUES(?,?)",(ADMIN_EMAIL, hash_pw(ADMIN_PASSWORD)))
    con.commit(); con.close()

def hash_pw(pw):
    salt = secrets.token_bytes(16)
    dk = hashlib.pbkdf2_hmac("sha256", pw.encode(), salt, 240_000)
    return salt.hex()+":"+dk.hex()

def check_pw(pw, stored):
    try:
        salt, dk = stored.split(":")
        cand = hashlib.pbkdf2_hmac("sha256", pw.encode(), bytes.fromhex(salt), 240_000)
        return hmac.compare_digest(cand.hex(), dk)
    except Exception:
        return False

# Hash descartável para gastar o mesmo tempo quando o e-mail não existe
# (não revelar, pelo tempo de resposta, se a conta existe).
_DUMMY_PW = hash_pw(secrets.token_urlsafe(24))

def rate_limited(store, ip, limit, window=600):
    """True se o IP já atingiu o limite na janela; registra a tentativa."""
    now = time.time()
    attempts = [t for t in store.get(ip, []) if now - t < window]
    if len(attempts) >= limit:
        store[ip] = attempts
        return True
    attempts.append(now)
    store[ip] = attempts
    return False

def send_reset_email(to_email, reset_link):
    """Envia o link de redefinição via SMTP. Sem SMTP configurado, registra o
    link no log do servidor (só quem tem acesso à VPS consegue recuperar)."""
    if not SMTP_HOST:
        print(f"[FiniFácil] Recuperação de senha para {to_email}: {reset_link} "
              f"(válido por 1 hora; configure SMTP_* para enviar por e-mail)", flush=True)
        return
    msg = EmailMessage()
    msg["Subject"] = "FiniFácil — redefinição de senha"
    msg["From"] = SMTP_FROM
    msg["To"] = to_email
    msg.set_content(
        "Olá,\n\n"
        "Recebemos um pedido para redefinir a senha da sua conta no FiniFácil.\n"
        f"Abra o link abaixo para criar uma nova senha (válido por 1 hora, uso único):\n\n"
        f"{reset_link}\n\n"
        "Se você não pediu isso, ignore este e-mail: sua senha continua a mesma.\n")
    try:
        if SMTP_PORT == 465:
            server = smtplib.SMTP_SSL(SMTP_HOST, SMTP_PORT, timeout=15,
                                      context=ssl.create_default_context())
        else:
            server = smtplib.SMTP(SMTP_HOST, SMTP_PORT, timeout=15)
            server.ehlo()
            if server.has_extn("starttls"):
                server.starttls(context=ssl.create_default_context())
                server.ehlo()
        with server:
            if SMTP_USER:
                server.login(SMTP_USER, SMTP_PASSWORD)
            server.send_message(msg)
    except Exception as e:
        # Não expõe o erro (nem o link) na interface; fica no log para o dono da VPS.
        print(f"[FiniFácil] Falha ao enviar e-mail de redefinição para {to_email}: {e}", flush=True)

# ---------- datas / recorrência ----------
def parse_d(s):
    return date.fromisoformat(s)

def add_months(d, n):
    y = d.year + (d.month-1+n)//12; m = (d.month-1+n)%12+1
    import calendar
    day = min(d.day, calendar.monthrange(y,m)[1])
    return date(y,m,day)

def occurrences(tx, start, end):
    """Gera datas de ocorrência da transação entre start e end (inclusive)."""
    first = parse_d(tx["date"]); rec = tx["recurrence"] or "none"
    rec_end = parse_d(tx["recurrence_end"]) if tx["recurrence_end"] else end
    limit = min(end, rec_end)
    if rec == "none":
        return [first] if start <= first <= limit else []
    out = []; cur = first; guard = 0
    while cur <= limit and guard < 2000:
        if cur >= start: out.append(cur)
        guard += 1
        if rec == "weekly": cur = cur + timedelta(days=7)
        elif rec == "monthly": cur = add_months(first, guard)
        elif rec == "yearly":
            try: cur = date(first.year+guard, first.month, first.day)
            except ValueError: cur = date(first.year+guard, first.month, 28)
        else: break
    return out

def all_tx(con):
    return [dict(r) for r in con.execute("SELECT * FROM transactions ORDER BY date, id")]

def settings(con):
    return {r["key"]: r["value"] for r in con.execute("SELECT * FROM settings")}

def realized_balance(con, today):
    s = settings(con); bal = int(s.get("initial_balance_cents") or 0)
    for tx in all_tx(con):
        for _ in occurrences(tx, date(2000,1,1), today):
            bal += tx["amount_cents"] if tx["type"]=="income" else -tx["amount_cents"]
    return bal

def variable_average(con, today):
    """Média mensal de despesas não recorrentes nos últimos 3 meses completos."""
    end = date(today.year, today.month, 1) - timedelta(days=1)
    start = add_months(date(end.year, end.month, 1), -2)
    total = 0
    for tx in all_tx(con):
        if tx["type"]=="expense" and (tx["recurrence"] or "none")=="none":
            for d in occurrences(tx, start, end): total += tx["amount_cents"]
    return round(total/3)

def forecast(con, today, extra_now=0, extra_recurring=0, months=12):
    s = settings(con)
    budget = int(s.get("monthly_budget_cents") or 0)
    include_var = s.get("include_variable","1") == "1"
    override = s.get("variable_estimate_cents") or ""
    var_avg = int(override) if override != "" else variable_average(con, today)
    bal = realized_balance(con, today)
    txs = all_tx(con)
    rows = []
    import calendar
    for i in range(months):
        mstart = add_months(date(today.year, today.month, 1), i)
        mend = date(mstart.year, mstart.month, calendar.monthrange(mstart.year,mstart.month)[1])
        range_start = today + timedelta(days=1) if i == 0 else mstart
        inc = exp_fixed = 0
        for tx in txs:
            n = len(occurrences(tx, range_start, mend))
            if tx["type"]=="income": inc += n*tx["amount_cents"]
            elif (tx["recurrence"] or "none") != "none" or parse_d(tx["date"]) > today:
                exp_fixed += n*tx["amount_cents"]
        if include_var:
            if i == 0:
                remaining = (mend - today).days; total_days = mend.day
                var = round(var_avg * remaining/total_days) if total_days else 0
            else:
                var = var_avg
        else:
            var = 0
        extra = (extra_now if i == 0 else 0) + (extra_recurring if i >= 0 else 0)
        exp_total = exp_fixed + var + extra
        net = inc - exp_total
        bal += net
        rows.append({"month": mstart.isoformat()[:7], "income_cents": inc,
                     "fixed_expense_cents": exp_fixed, "variable_estimate_cents": var,
                     "extra_cents": extra, "expense_cents": exp_total, "net_cents": net,
                     "balance_cents": bal, "budget_cents": budget,
                     "over_budget": bool(budget and exp_total > budget),
                     "negative": bal < 0})
    return {"rows": rows, "variable_average_cents": var_avg,
            "variable_source": "ajustada por você" if override != "" else "média dos últimos 3 meses completos",
            "current_balance_cents": realized_balance(con, today)}

def month_totals(con, year):
    txs = all_tx(con); out = []
    import calendar
    for m in range(1,13):
        start = date(year,m,1); end = date(year,m,calendar.monthrange(year,m)[1])
        inc = exp = 0
        for tx in txs:
            n = len(occurrences(tx, start, end))
            if tx["type"]=="income": inc += n*tx["amount_cents"]
            else: exp += n*tx["amount_cents"]
        out.append({"month": f"{year:04d}-{m:02d}", "income_cents": inc,
                    "expense_cents": exp, "net_cents": inc-exp})
    return out

def category_totals(con, start, end):
    cats = {}
    for tx in all_tx(con):
        n = len(occurrences(tx, start, end))
        if not n: continue
        c = cats.setdefault(tx["category"], {"category":tx["category"],"income_cents":0,"expense_cents":0})
        c["income_cents" if tx["type"]=="income" else "expense_cents"] += n*tx["amount_cents"]
    return sorted(cats.values(), key=lambda x:-x["expense_cents"])

def brl(cents):
    v = cents/100
    return ("-R$ " if v < 0 else "R$ ") + f"{abs(v):,.2f}".replace(",","X").replace(".",",").replace("X",".")


# ---------- previsão diária (grade dia a dia) ----------
def daily_forecast(con, today, extra_now=0, extra_recurring=0, months=12):
    import calendar
    s = settings(con)
    include_var = s.get("include_variable","1") == "1"
    override = s.get("variable_estimate_cents") or ""
    var_avg = int(override) if override != "" else variable_average(con, today)
    initial = int(s.get("initial_balance_cents") or 0)
    txs = all_tx(con)
    # movimentos por dia (ocorrências)
    horizon_end = add_months(date(today.year, today.month, 1), months) - timedelta(days=1)
    start = date(today.year, today.month, 1)
    moves = {}
    for tx in txs:
        for d in occurrences(tx, date(2000,1,1), horizon_end):
            signed = tx["amount_cents"] if tx["type"]=="income" else -tx["amount_cents"]
            # despesa futura não recorrente conta; despesa passada conta no realizado.
            # (igual à previsão mensal: variável estimada cobre o gasto comum futuro)
            moves.setdefault(d, []).append((tx, signed))
    # saldo realizado acumulado até cada dia <= hoje; depois, só agendados/recorrentes
    bal = initial
    for d in sorted(k for k in moves if k < start):
        bal += sum(v for _, v in moves[d])
    out_months = []
    cur = start
    while cur <= horizon_end:
        mend = date(cur.year, cur.month, calendar.monthrange(cur.year, cur.month)[1])
        days = []
        d = cur
        while d <= mend:
            items = []
            change = 0
            if d <= today:
                for tx, signed in moves.get(d, []):
                    bal += signed; change += signed
                    items.append({"description": tx["description"] or tx["category"],
                                  "category": tx["category"], "type": tx["type"],
                                  "amount_cents": tx["amount_cents"], "situation": "realizado"})
                if d == today and (extra_now or extra_recurring):
                    extra = extra_now + extra_recurring
                    bal -= extra; change -= extra
                    items.append({"description": "Gasto extra simulado", "category": "Simulação",
                                  "type": "expense", "amount_cents": extra, "situation": "simulado"})
            else:
                for tx, signed in moves.get(d, []):
                    if tx["type"] == "income" or (tx["recurrence"] or "none") != "none" or parse_d(tx["date"]) > today:
                        bal += signed; change += signed
                        items.append({"description": tx["description"] or tx["category"],
                                      "category": tx["category"], "type": tx["type"],
                                      "amount_cents": tx["amount_cents"], "situation": "previsto"})
                if include_var and var_avg:
                    if d.year == today.year and d.month == today.month:
                        remaining = (mend - today).days
                        var_total = round(var_avg * remaining / mend.day)
                        var_day = round(var_total / remaining) if remaining else 0
                        if d == mend:  # fecha a conta do mês
                            var_day = var_total - round(var_total/remaining) * (remaining - 1) if remaining else 0
                    else:
                        var_day = round(var_avg / mend.day)
                        if d == mend:
                            var_day = var_avg - round(var_avg/mend.day) * (mend.day - 1)
                    if var_day:
                        bal -= var_day; change -= var_day
                        items.append({"description": "Gasto variável estimado", "category": "Estimativa",
                                      "type": "expense", "amount_cents": var_day, "situation": "estimado"})
                if extra_recurring and d.day == 1:
                    bal -= extra_recurring; change -= extra_recurring
                    items.append({"description": "Gasto extra mensal simulado", "category": "Simulação",
                                  "type": "expense", "amount_cents": extra_recurring, "situation": "simulado"})
            days.append({"date": d.isoformat(), "day": d.day, "weekday": d.weekday(),
                         "balance_cents": bal, "change_cents": change, "items": items,
                         "today": d == today, "weekend": d.weekday() >= 5})
            d += timedelta(days=1)
        out_months.append({"month": cur.isoformat()[:7], "year": cur.year,
                           "month_num": cur.month, "days": days})
        cur = add_months(cur, 1)
    return {"months": out_months, "variable_average_cents": var_avg,
            "current_balance_cents": realized_balance(con, today)}

# ---------- importação de planilhas e extratos ----------
def norm_text(t):
    t = unicodedata.normalize("NFKD", str(t or ""))
    return "".join(c for c in t if not unicodedata.combining(c)).lower().strip()

CATEGORY_KEYWORDS = [
    ("Salário", ["salario", "folha de pagamento", "provento", "remuneracao"]),
    ("Alimentação", ["mercado", "supermercado", "ifood", "restaurante", "padaria", "acougue", "hortifruti", "lanche", "pizza", "sushi"]),
    ("Transporte", ["combustivel", "posto", "uber", "99app", "onibus", "metro", "estacionamento", "pedagio", "ipva"]),
    ("Moradia", ["aluguel", "condominio", "energia", "eletrica", "agua", "saneamento", "internet", "iptu"]),
    ("Saúde", ["farmacia", "drogaria", "medico", "dentista", "clinica", "hospital", "plano de saude", "exame"]),
    ("Assinaturas", ["netflix", "spotify", "assinatura", "amazon prime", "youtube", "apple.com", "google *"]),
    ("Lazer", ["cinema", "show", "viagem", "hotel", "passagem", "bar "]),
    ("Compras", ["amazon", "mercado livre", "shopee", "magalu", "loja", "shopping"]),
    ("Educação", ["escola", "faculdade", "curso", "livro", "mensalidade escolar"]),
    ("Transferências", ["pix", "ted", "doc", "transferencia"]),
    ("Taxas e juros", ["tarifa", "juros", "iof", "anuidade", "taxa"]),
]
def suggest_category(desc, tx_type):
    n = norm_text(desc)
    for cat, words in CATEGORY_KEYWORDS:
        if any(w in n for w in words):
            if cat == "Salário" and tx_type != "income": continue
            return cat
    return "Receitas" if tx_type == "income" else "Outros"

def parse_amount_cents(raw):
    """'1.234,56', '-45,90', 'R$ 100,00', '50,00 D', '(30,00)', '1234.56' -> centavos (com sinal)."""
    if raw is None: return None
    t = str(raw).strip().replace("R$", "").replace("\u00a0", " ").strip()
    if not t: return None
    neg = False
    if t.startswith("(") and t.endswith(")"): neg = True; t = t[1:-1]
    m = re.search(r"([DC])\s*$", t, re.I)
    if m:
        if m.group(1).upper() == "D": neg = True
        t = t[:m.start()].strip()
    if t.startswith("-"): neg = True; t = t[1:]
    if t.startswith("+"): t = t[1:]
    t = t.replace(" ", "")
    try:
        if "," in t:
            t = t.replace(".", "").replace(",", ".")
        val = float(t)
    except ValueError:
        return None
    cents = round(val * 100)
    return -cents if neg else cents

def parse_date_any(raw):
    if raw is None: return None
    t = str(raw).strip()
    if not t: return None
    # serial do Excel
    if re.fullmatch(r"\d+(\.\d+)?", t):
        n = float(t)
        if 20000 < n < 80000:
            return (date(1899, 12, 30) + timedelta(days=int(n))).isoformat()
        return None
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%d.%m.%Y", "%m/%d/%Y", "%d/%m/%y", "%Y/%m/%d"):
        try: return datetime.strptime(t[:10], fmt).date().isoformat()
        except ValueError: pass
    m = re.search(r"(\d{4})-(\d{2})-(\d{2})", t)
    if m: return m.group(0)
    m = re.search(r"(\d{2})/(\d{2})/(\d{4})", t)
    if m: return f"{m.group(3)}-{m.group(2)}-{m.group(1)}"
    return None

def decode_bytes(raw):
    for enc in ("utf-8-sig", "utf-8", "latin-1"):
        try: return raw.decode(enc)
        except UnicodeDecodeError: pass
    return raw.decode("latin-1", "replace")

def read_table_csv(text):
    sample = text[:4096]
    delim = max([";", ",", "\t", "|"], key=lambda d: sample.count(d))
    rows = [r for r in csv.reader(io.StringIO(text), delimiter=delim)
            if any(str(c).strip() for c in r)]
    return rows

def read_table_xlsx(raw):
    """Lê a primeira planilha de um .xlsx só com a stdlib (zip + XML)."""
    z = zipfile.ZipFile(io.BytesIO(raw))
    ns = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main",
          "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships"}
    shared = []
    if "xl/sharedStrings.xml" in z.namelist():
        root = ET.fromstring(z.read("xl/sharedStrings.xml"))
        for si in root.findall("m:si", ns):
            shared.append("".join(t.text or "" for t in si.iter("{%s}t" % ns["m"])))
    sheet_name = "xl/worksheets/sheet1.xml"
    if sheet_name not in z.namelist():
        cands = [n for n in z.namelist() if n.startswith("xl/worksheets/") and n.endswith(".xml")]
        if not cands: raise ValueError("planilha sem abas legíveis")
        sheet_name = sorted(cands)[0]
    root = ET.fromstring(z.read(sheet_name))
    def col_idx(ref):
        letters = re.match(r"[A-Z]+", ref).group(0)
        n = 0
        for ch in letters: n = n*26 + (ord(ch)-64)
        return n-1
    rows = []
    for row in root.iter("{%s}row" % ns["m"]):
        cells = {}
        for c in row.findall("m:c", ns):
            idx = col_idx(c.get("r", "A1"))
            t = c.get("t")
            v = c.find("m:v", ns)
            if t == "s" and v is not None:
                val = shared[int(v.text)] if int(v.text) < len(shared) else ""
            elif t == "inlineStr":
                val = "".join(x.text or "" for x in c.iter("{%s}t" % ns["m"]))
            elif v is not None:
                val = v.text or ""
            else:
                val = ""
            cells[idx] = val
        if cells:
            rows.append([cells.get(i, "") for i in range(max(cells)+1)])
    return [r for r in rows if any(str(c).strip() for c in r)]

def parse_ofx(text):
    rows = []
    for block in re.findall(r"<STMTTRN>(.*?)</STMTTRN>", text, re.S | re.I):
        def field(tag):
            m = re.search(rf"<{tag}>([^<\r\n]+)", block, re.I)
            return m.group(1).strip() if m else ""
        dt = re.sub(r"\D", "", field("DTPOSTED"))[:8]
        iso = f"{dt[:4]}-{dt[4:6]}-{dt[6:8]}" if len(dt) == 8 else None
        amt = parse_amount_cents(field("TRNAMT").replace(".", ",") if "," not in field("TRNAMT") else field("TRNAMT"))
        desc = field("MEMO") or field("NAME") or field("TRNTYPE")
        if iso and amt:
            rows.append({"date": iso, "description": desc, "signed_cents": amt})
    return rows

def parse_qif(text):
    rows = []; cur = {}
    for line in text.splitlines():
        line = line.strip()
        if line == "^":
            if cur.get("date") and cur.get("signed_cents"):
                rows.append(cur)
            cur = {}
        elif line.startswith("D"):
            cur["date"] = parse_date_any(line[1:])
        elif line.startswith("T") or line.startswith("U"):
            cur["signed_cents"] = parse_amount_cents(line[1:])
        elif line.startswith("M") or line.startswith("P"):
            cur["description"] = line[1:].strip()
    if cur.get("date") and cur.get("signed_cents"): rows.append(cur)
    return rows

HEADER_HINTS = {
    "date": ["data", "date", "dia", "vencimento", "dt"],
    "description": ["descricao", "historico", "memo", "lancamento", "nome", "description", "detalhe", "estabelecimento"],
    "amount": ["valor", "amount", "montante", "quantia"],
    "debit": ["debito", "saida", "debit", "despesa"],
    "credit": ["credito", "entrada", "credit", "receita"],
    "category": ["categoria", "category"],
    "type": ["tipo", "type", "natureza"],
    "recurrence": ["recorrencia", "recurrence", "repete", "periodicidade"],
}
def guess_mapping(headers):
    mapping = {}
    normed = [norm_text(h) for h in headers]
    for field, hints in HEADER_HINTS.items():
        for i, h in enumerate(normed):
            if any(hint == h or hint in h for hint in hints) and i not in mapping.values():
                mapping[field] = i; break
    return mapping

def table_to_rows(table, mapping):
    """Converte tabela (com cabeçalho na linha 0) em lançamentos usando o mapeamento."""
    out = []; errors = 0
    for raw in table[1:]:
        def cell(field):
            i = mapping.get(field)
            return str(raw[i]).strip() if i is not None and i < len(raw) else ""
        iso = parse_date_any(cell("date"))
        desc = cell("description")
        signed = None
        if mapping.get("debit") is not None or mapping.get("credit") is not None:
            deb = parse_amount_cents(cell("debit")); cre = parse_amount_cents(cell("credit"))
            if cre: signed = abs(cre)
            elif deb: signed = -abs(deb)
        if signed is None:
            signed = parse_amount_cents(cell("amount"))
        if not iso or not signed:
            if any(str(c).strip() for c in raw): errors += 1
            continue
        type_hint = norm_text(cell("type"))
        if type_hint.startswith(("rec", "ent", "cred", "income")): tx_type = "income"
        elif type_hint.startswith(("des", "sai", "deb", "expense")): tx_type = "expense"
        else: tx_type = "income" if signed > 0 else "expense"
        rec_hint = norm_text(cell("recurrence"))
        recurrence = ("weekly" if "sem" in rec_hint else "monthly" if "mens" in rec_hint
                      else "yearly" if "anual" in rec_hint or "ano" in rec_hint else "none")
        out.append({"date": iso, "description": desc or "Lançamento importado",
                    "signed_cents": abs(signed) if tx_type == "income" else -abs(signed),
                    "category": cell("category"), "recurrence": recurrence})
    return out, errors

def finalize_import_rows(con, parsed):
    existing = set()
    for tx in all_tx(con):
        signed = tx["amount_cents"] if tx["type"] == "income" else -tx["amount_cents"]
        existing.add((tx["date"], signed, norm_text(tx["description"] or tx["category"])))
    seen = set(); rows = []
    for r in parsed:
        tx_type = "income" if r["signed_cents"] > 0 else "expense"
        key = (r["date"], r["signed_cents"], norm_text(r["description"]))
        duplicate = key in existing or key in seen
        seen.add(key)
        rows.append({"date": r["date"], "description": r["description"],
                     "type": tx_type, "amount_cents": abs(r["signed_cents"]),
                     "category": r.get("category") or suggest_category(r["description"], tx_type),
                     "recurrence": r.get("recurrence") or "none",
                     "duplicate": duplicate, "selected": not duplicate})
    return rows

def parse_import_file(con, name, raw, mapping_override=None):
    lower = name.lower()
    if lower.endswith(".pdf"):
        return {"name": name, "error": "PDF não é lido. Baixe o extrato do banco em OFX ou CSV e suba esse arquivo."}
    if lower.endswith((".ofx", ".qfx")):
        parsed = parse_ofx(decode_bytes(raw)); fmt = "OFX"
        return {"name": name, "format": fmt, "headers": None, "mapping": None,
                "rows": finalize_import_rows(con, parsed), "errors": 0}
    if lower.endswith(".qif"):
        parsed = parse_qif(decode_bytes(raw)); fmt = "QIF"
        return {"name": name, "format": fmt, "headers": None, "mapping": None,
                "rows": finalize_import_rows(con, parsed), "errors": 0}
    if lower.endswith(".xlsx"):
        table = read_table_xlsx(raw); fmt = "Excel (.xlsx)"
    else:
        table = read_table_csv(decode_bytes(raw)); fmt = "CSV/TSV"
    if not table:
        return {"name": name, "error": "arquivo vazio ou ilegível"}
    headers = [str(h) for h in table[0]]
    # sem cabeçalho reconhecível? trata a 1ª linha como dado com colunas genéricas
    mapping = guess_mapping(headers)
    if "date" not in mapping and parse_date_any(headers[0]):
        headers = [f"Coluna {i+1}" for i in range(len(table[0]))]
        table = [headers] + table
        mapping = {"date": 0, "description": 1, "amount": 2}
    if mapping_override:
        mapping = {k: v for k, v in mapping_override.items() if v is not None and v != ""}
    parsed, errors = table_to_rows(table, mapping)
    return {"name": name, "format": fmt, "headers": headers, "mapping": mapping,
            "rows": finalize_import_rows(con, parsed), "errors": errors}

# ---------- HTTP ----------
class H(BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def send_json(self, obj, code=200, headers=None):
        body = json.dumps(obj, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type","application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        for k,v in (headers or {}).items(): self.send_header(k,v)
        self.end_headers(); self.wfile.write(body)
    def send_bytes(self, body, ctype, filename=None):
        self.send_response(200); self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        if filename: self.send_header("Content-Disposition", f'attachment; filename="{filename}"')
        self.end_headers(); self.wfile.write(body)
    def body_json(self):
        n = int(self.headers.get("Content-Length") or 0)
        return json.loads(self.rfile.read(n) or b"{}")
    def current_user(self):
        cookie = SimpleCookie(self.headers.get("Cookie",""))
        if "session" not in cookie: return None
        th = hashlib.sha256(cookie["session"].value.encode()).hexdigest()
        con = db()
        row = con.execute("SELECT email FROM sessions WHERE token_hash=? AND expires>?",
                          (th, int(time.time()))).fetchone()
        con.close()
        return row["email"] if row else None
    def require(self):
        u = self.current_user()
        if not u: self.send_json({"error":"não autenticado"}, 401)
        return u

    def do_GET(self):
        u = urlparse(self.path); path = u.path; q = parse_qs(u.query)
        if path in ("/","/index.html","/app.js","/style.css",
                    "/esqueci-minha-senha","/redefinir-senha"):
            name = "index.html" if path not in ("/app.js","/style.css") else path[1:]
            fp = os.path.join(BASE,"public",name)
            ctype = {"index.html":"text/html; charset=utf-8","app.js":"text/javascript; charset=utf-8",
                     "style.css":"text/css; charset=utf-8"}[name]
            with open(fp,"rb") as f: self.send_bytes(f.read(), ctype)
            return
        if path == "/api/me":
            user = self.current_user()
            self.send_json({"user": user, "email": user}); return
        if not self.require(): return
        con = db(); today = date.today()
        try:
            if path == "/api/state":
                s = settings(con)
                month_start = date(today.year,today.month,1)
                cats = category_totals(con, month_start, today)
                budgets = {r["category"]:r["limit_cents"] for r in con.execute("SELECT * FROM category_budgets")}
                self.send_json({
                  "today": today.isoformat(), "settings": s,
                  "balance_cents": realized_balance(con, today),
                  "transactions": all_tx(con),
                  "category_budgets": budgets,
                  "month_categories": cats,
                  "goals": [dict(r) for r in con.execute("SELECT * FROM goals ORDER BY id")],
                  "forecast": forecast(con, today)})
            elif path == "/api/forecast":
                extra_now = int(q.get("extra_now",["0"])[0] or 0)
                extra_rec = int(q.get("extra_recurring",["0"])[0] or 0)
                base = forecast(con, today); scen = forecast(con, today, extra_now, extra_rec)
                first_neg = next((r["month"] for r in scen["rows"] if r["negative"]), None)
                over = [r["month"] for r in scen["rows"] if r["over_budget"]]
                impact12 = scen["rows"][-1]["balance_cents"] - base["rows"][-1]["balance_cents"]
                worst = min(r["balance_cents"] for r in scen["rows"])
                # economia mensal p/ voltar ao cenário base em 12 meses e p/ não ficar negativo
                recover = -impact12//12 + (1 if -impact12 % 12 else 0) if impact12 < 0 else 0
                avoid_neg = 0
                if worst < 0:
                    idx = next(i for i,r in enumerate(scen["rows"]) if r["balance_cents"]==worst)
                    avoid_neg = (-worst)//(idx+1) + 1
                self.send_json({"base":base,"scenario":scen,"first_negative_month":first_neg,
                                "over_budget_months":over,"impact_12m_cents":impact12,
                                "worst_balance_cents":worst,
                                "save_monthly_to_recover_cents":recover,
                                "save_monthly_to_avoid_negative_cents":avoid_neg})
            elif path == "/api/forecast/daily":
                months = max(1, min(24, int(q.get("months",["12"])[0] or 12)))
                self.send_json(daily_forecast(con, today,
                    int(q.get("extra_now",["0"])[0] or 0),
                    int(q.get("extra_recurring",["0"])[0] or 0), months))
            elif path == "/api/import/template.csv":
                tpl = ("data;descricao;valor;categoria;tipo;recorrencia\n"
                       "05/01/2026;Salário;5.000,00;Salário;receita;mensal\n"
                       "10/01/2026;Aluguel;-1.500,00;Moradia;despesa;mensal\n"
                       "12/01/2026;Mercado;-450,90;Alimentação;despesa;\n")
                self.send_bytes(("\ufeff"+tpl).encode("utf-8"), "text/csv; charset=utf-8",
                                "modelo-lancamentos.csv")
            elif path == "/api/compare":
                year = int(q.get("year",[str(today.year)])[0])
                cur = month_totals(con, year); prev = month_totals(con, year-1)
                cats_cur = {c["category"]:c for c in category_totals(con, date(year,1,1), date(year,12,31))}
                cats_prev = {c["category"]:c for c in category_totals(con, date(year-1,1,1), date(year-1,12,31))}
                cats = []
                for name in sorted(set(cats_cur)|set(cats_prev)):
                    a = cats_cur.get(name,{"expense_cents":0,"income_cents":0})
                    b = cats_prev.get(name,{"expense_cents":0,"income_cents":0})
                    cats.append({"category":name,"expense_cents":a["expense_cents"],
                                 "prev_expense_cents":b["expense_cents"],
                                 "diff_cents":a["expense_cents"]-b["expense_cents"],
                                 "diff_pct": (round((a["expense_cents"]-b["expense_cents"])*1000/b["expense_cents"])/10
                                              if b["expense_cents"] else None)})
                same_month_prev = prev[today.month-1] if year == today.year else None
                self.send_json({"year":year,"months":cur,"prev_months":prev,
                                "categories":sorted(cats,key=lambda x:-x["expense_cents"]),
                                "same_month_last_year":same_month_prev,
                                "current_month":cur[today.month-1] if year==today.year else None})
            elif path.startswith("/api/report/"):
                self.report(con, path, q, today)
            else:
                self.send_json({"error":"não encontrado"},404)
        finally:
            con.close()

    def report(self, con, path, q, today):
        def csv_bytes(rows):
            buf = io.StringIO(); w = csv.writer(buf, delimiter=";")
            for r in rows: w.writerow(r)
            return ("﻿"+buf.getvalue()).encode("utf-8")
        if path == "/api/report/transactions.csv":
            start = parse_d(q.get("from",["2000-01-01"])[0])
            end = parse_d(q["to"][0]) if "to" in q else add_months(today, 12)
            rows = [["data","tipo","categoria","descricao","valor_reais","recorrencia","situacao"]]
            for tx in all_tx(con):
                for d in occurrences(tx, start, end):
                    rows.append([d.isoformat(), "receita" if tx["type"]=="income" else "despesa",
                                 tx["category"], tx["description"],
                                 f"{tx['amount_cents']/100:.2f}".replace(".",","),
                                 tx["recurrence"], "realizado" if d<=today else "previsto"])
            rows.sort(key=lambda r:r[0])
            self.send_bytes(csv_bytes(rows),"text/csv; charset=utf-8","lancamentos.csv")
        elif path in ("/api/report/monthly.csv","/api/report/annual.csv"):
            year = int(q.get("year",[str(today.year)])[0])
            rows = [["mes","receitas_reais","despesas_reais","resultado_reais"]]
            for m in month_totals(con, year):
                rows.append([m["month"],f"{m['income_cents']/100:.2f}".replace(".",","),
                             f"{m['expense_cents']/100:.2f}".replace(".",","),
                             f"{m['net_cents']/100:.2f}".replace(".",",")])
            name = "relatorio-mensal.csv" if "monthly" in path else f"relatorio-anual-{year}.csv"
            self.send_bytes(csv_bytes(rows),"text/csv; charset=utf-8",name)
        elif path == "/api/report/categories.csv":
            year = int(q.get("year",[str(today.year)])[0])
            rows = [["categoria","receitas_reais","despesas_reais"]]
            for c in category_totals(con, date(year,1,1), date(year,12,31)):
                rows.append([c["category"],f"{c['income_cents']/100:.2f}".replace(".",","),
                             f"{c['expense_cents']/100:.2f}".replace(".",",")])
            self.send_bytes(csv_bytes(rows),"text/csv; charset=utf-8",f"categorias-{year}.csv")
        elif path == "/api/report/print":
            year = int(q.get("year",[str(today.year)])[0])
            fc = forecast(con, today)
            def table(title, head, rows):
                trs = "".join("<tr>"+"".join(f"<td>{html.escape(str(c))}</td>" for c in r)+"</tr>" for r in rows)
                ths = "".join(f"<th>{html.escape(h)}</th>" for h in head)
                return f"<h2>{html.escape(title)}</h2><table><tr>{ths}</tr>{trs}</table>"
            body = f"""<!doctype html><html lang="pt-BR"><head><meta charset="utf-8">
            <title>Relatório financeiro {year}</title><style>
            body{{font-family:system-ui,sans-serif;margin:32px;color:#123}} table{{border-collapse:collapse;width:100%;margin-bottom:24px}}
            td,th{{border:1px solid #cbd5d1;padding:6px 10px;text-align:right}} td:first-child,th:first-child{{text-align:left}}
            @media print{{button{{display:none}}}}</style></head><body>
            <h1>Relatório financeiro — {year}</h1>
            <p>Gerado em {today.strftime('%d/%m/%Y')}. Saldo atual: <b>{brl(realized_balance(con,today))}</b>.
            Use Ctrl/Cmd+P e “Salvar como PDF”.</p><button onclick="print()">Imprimir / salvar PDF</button>"""
            body += table("Meses do ano",["Mês","Receitas","Despesas","Resultado"],
                [[m["month"],brl(m["income_cents"]),brl(m["expense_cents"]),brl(m["net_cents"])]
                 for m in month_totals(con,year)])
            body += table("Categorias do ano",["Categoria","Receitas","Despesas"],
                [[c["category"],brl(c["income_cents"]),brl(c["expense_cents"])]
                 for c in category_totals(con,date(year,1,1),date(year,12,31))])
            body += table("Previsão dos próximos 12 meses (estimado)",["Mês","Receitas previstas","Despesas previstas","Saldo projetado"],
                [[r["month"],brl(r["income_cents"]),brl(r["expense_cents"]),brl(r["balance_cents"])]
                 for r in fc["rows"]])
            body += "</body></html>"
            self.send_bytes(body.encode(),"text/html; charset=utf-8")
        else:
            self.send_json({"error":"relatório não encontrado"},404)

    def do_POST(self):
        path = urlparse(self.path).path
        if path == "/api/login":
            ip = self.client_address[0]; now = time.time()
            attempts = [t for t in login_attempts.get(ip,[]) if now-t < 600]
            if len(attempts) >= 8:
                self.send_json({"error":"muitas tentativas; aguarde 10 minutos"},429); return
            data = self.body_json(); con = db()
            email = normalize_email(data.get("email") or data.get("username",""))
            row = con.execute("SELECT pw FROM users WHERE email=?",(email,)).fetchone()
            ok = check_pw(data.get("password",""), row["pw"] if row else _DUMMY_PW)
            if not row or not ok:
                attempts.append(now); login_attempts[ip] = attempts; con.close()
                self.send_json({"error":"e-mail ou senha incorretos"},401); return
            login_attempts.pop(ip, None)
            token = secrets.token_urlsafe(32)
            th = hashlib.sha256(token.encode()).hexdigest()
            con.execute("INSERT INTO sessions VALUES(?,?,?)",
                        (th, email, int(now)+SESSION_DAYS*86400))
            con.commit(); con.close()
            secure = "; Secure" if os.environ.get("COOKIE_SECURE")=="1" else ""
            self.send_json({"ok":True, "email":email}, headers={
                "Set-Cookie": f"session={token}; HttpOnly; Path=/; SameSite=Lax; Max-Age={SESSION_DAYS*86400}{secure}"})
            return
        if path == "/api/forgot-password":
            ip = self.client_address[0]
            if rate_limited(forgot_attempts, ip, 5):
                self.send_json({"error":"muitas tentativas; aguarde 10 minutos"},429); return
            data = self.body_json()
            email = normalize_email(data.get("email",""))
            con = db()
            row = con.execute("SELECT email FROM users WHERE email=?",(email,)).fetchone() \
                if valid_email(email) else None
            if row:
                # Invalida links anteriores ainda não usados e gera um novo (hash no banco).
                con.execute("UPDATE password_resets SET used_at=? WHERE email=? AND used_at IS NULL",
                            (int(time.time()), email))
                token = secrets.token_urlsafe(32)
                th = hashlib.sha256(token.encode()).hexdigest()
                con.execute("INSERT INTO password_resets VALUES(?,?,?,NULL)",
                            (th, email, int(time.time()) + RESET_TOKEN_TTL))
                con.commit()
                base = APP_URL or f"http://{self.headers.get('Host','localhost')}"
                send_reset_email(email, f"{base}/redefinir-senha?token={token}")
            con.close()
            # Resposta sempre igual, exista a conta ou não.
            self.send_json({"ok":True,
                "message":"Se este e-mail tiver uma conta, enviamos um link para redefinir a senha. "
                          "Ele vale por 1 hora — confira também a caixa de spam."})
            return
        if path in ("/api/reset-password/validate", "/api/reset-password"):
            ip = self.client_address[0]
            data = self.body_json()
            token = str(data.get("token",""))
            th = hashlib.sha256(token.encode()).hexdigest()
            con = db()
            row = con.execute("SELECT email, expires, used_at FROM password_resets WHERE token_hash=?",
                              (th,)).fetchone() if token else None
            valid = bool(row) and not row["used_at"] and row["expires"] > int(time.time())
            if path == "/api/reset-password/validate":
                con.close()
                self.send_json({"valid": valid}); return
            if rate_limited(reset_attempts, ip, 10):
                con.close()
                self.send_json({"error":"muitas tentativas; aguarde 10 minutos"},429); return
            password = str(data.get("password",""))
            confirm = str(data.get("confirm_password", password))
            if not valid:
                con.close()
                self.send_json({"error":"link inválido ou expirado. Peça um novo em “Esqueci minha senha”."},400); return
            if len(password) < 8:
                con.close()
                self.send_json({"error":"a nova senha precisa ter pelo menos 8 caracteres"},400); return
            if password != confirm:
                con.close()
                self.send_json({"error":"as senhas não conferem"},400); return
            email = row["email"]
            con.execute("UPDATE users SET pw=? WHERE email=?", (hash_pw(password), email))
            con.execute("UPDATE password_resets SET used_at=? WHERE email=? AND used_at IS NULL",
                        (int(time.time()), email))
            con.execute("DELETE FROM sessions WHERE email=?", (email,))  # invalida sessões antigas
            con.commit(); con.close()
            self.send_json({"ok":True,
                "message":"Senha redefinida. Entre com a nova senha."},
                headers={"Set-Cookie":"session=; HttpOnly; Path=/; Max-Age=0"})
            return
        if not self.require(): return
        data = self.body_json() if int(self.headers.get("Content-Length") or 0) else {}
        con = db()
        try:
            if path == "/api/logout":
                cookie = SimpleCookie(self.headers.get("Cookie",""))
                if "session" in cookie:
                    th = hashlib.sha256(cookie["session"].value.encode()).hexdigest()
                    con.execute("DELETE FROM sessions WHERE token_hash=?",(th,)); con.commit()
                self.send_json({"ok":True}, headers={"Set-Cookie":"session=; HttpOnly; Path=/; Max-Age=0"})
            elif path == "/api/transactions":
                cur = con.execute(
                  "INSERT INTO transactions(type,amount_cents,category,description,date,recurrence,recurrence_end)"
                  " VALUES(?,?,?,?,?,?,?)",
                  (data["type"], int(data["amount_cents"]), data["category"].strip(),
                   data.get("description","").strip(), data["date"],
                   data.get("recurrence","none"), data.get("recurrence_end") or None))
                con.commit(); self.send_json({"id":cur.lastrowid})
            elif path.startswith("/api/transactions/"):
                tid = int(path.rsplit("/",1)[1])
                if data.get("_delete"):
                    con.execute("DELETE FROM transactions WHERE id=?",(tid,))
                else:
                    con.execute("UPDATE transactions SET type=?,amount_cents=?,category=?,description=?,"
                                "date=?,recurrence=?,recurrence_end=? WHERE id=?",
                        (data["type"],int(data["amount_cents"]),data["category"].strip(),
                         data.get("description","").strip(),data["date"],
                         data.get("recurrence","none"),data.get("recurrence_end") or None,tid))
                con.commit(); self.send_json({"ok":True})
            elif path == "/api/settings":
                for k in ("initial_balance_cents","monthly_budget_cents",
                          "variable_estimate_cents","include_variable"):
                    if k in data:
                        con.execute("INSERT OR REPLACE INTO settings VALUES(?,?)",(k,str(data[k])))
                con.commit(); self.send_json({"ok":True})
            elif path == "/api/category-budget":
                if int(data["limit_cents"]) > 0:
                    con.execute("INSERT OR REPLACE INTO category_budgets VALUES(?,?)",
                                (data["category"].strip(), int(data["limit_cents"])))
                else:
                    con.execute("DELETE FROM category_budgets WHERE category=?",(data["category"].strip(),))
                con.commit(); self.send_json({"ok":True})
            elif path == "/api/goals":
                cur = con.execute("INSERT INTO goals(name,target_cents,saved_cents,deadline) VALUES(?,?,?,?)",
                    (data["name"].strip(), int(data["target_cents"]),
                     int(data.get("saved_cents") or 0), data.get("deadline") or None))
                con.commit(); self.send_json({"id":cur.lastrowid})
            elif path.startswith("/api/goals/"):
                gid = int(path.rsplit("/",1)[1])
                if data.get("_delete"):
                    con.execute("DELETE FROM goals WHERE id=?",(gid,))
                elif "add_cents" in data:
                    con.execute("UPDATE goals SET saved_cents=saved_cents+? WHERE id=?",
                                (int(data["add_cents"]),gid))
                con.commit(); self.send_json({"ok":True})
            elif path == "/api/examples":
                today = date.today()
                ex = [("income",500000,"Salário","EXEMPLO — salário",add_months(date(today.year,today.month,5),-1),"monthly"),
                      ("expense",150000,"Moradia","EXEMPLO — aluguel",add_months(date(today.year,today.month,10),-1),"monthly"),
                      ("expense",45000,"Alimentação","EXEMPLO — mercado",today-timedelta(days=3),"none"),
                      ("expense",12000,"Transporte","EXEMPLO — combustível",today-timedelta(days=6),"none")]
                for t,a,c,d,dt,r in ex:
                    con.execute("INSERT INTO transactions(type,amount_cents,category,description,date,recurrence)"
                                " VALUES(?,?,?,?,?,?)",(t,a,c,d,dt.isoformat(),r))
                con.commit(); self.send_json({"ok":True})
            elif path == "/api/import/parse":
                files_out = []
                for f in data.get("files", []):
                    try:
                        raw = base64.b64decode(f.get("content_base64",""))
                        files_out.append(parse_import_file(con, f.get("name","arquivo"), raw, f.get("mapping")))
                    except Exception as e:
                        files_out.append({"name": f.get("name","arquivo"), "error": f"não consegui ler: {e}"})
                if data.get("text"):
                    try:
                        files_out.append(parse_import_file(con, data.get("text_name","texto-colado.csv"),
                                                           data["text"].encode("utf-8"), data.get("mapping")))
                    except Exception as e:
                        files_out.append({"name": "texto colado", "error": f"não consegui ler: {e}"})
                self.send_json({"files": files_out})
            elif path == "/api/import/confirm":
                rows = [r for r in data.get("rows", []) if r.get("selected", True)]
                import_id = secrets.token_hex(8)
                today = date.today(); net_past = 0; inc_n = exp_n = inc_sum = exp_sum = 0
                for r in rows:
                    con.execute("INSERT INTO transactions(type,amount_cents,category,description,date,recurrence,recurrence_end,import_id)"
                                " VALUES(?,?,?,?,?,?,?,?)",
                        (r["type"], int(r["amount_cents"]), (r.get("category") or "Outros").strip(),
                         (r.get("description") or "").strip(), r["date"],
                         r.get("recurrence","none"), None, import_id))
                    signed = int(r["amount_cents"]) if r["type"]=="income" else -int(r["amount_cents"])
                    if parse_d(r["date"]) <= today: net_past += signed
                    if r["type"]=="income": inc_n += 1; inc_sum += int(r["amount_cents"])
                    else: exp_n += 1; exp_sum += int(r["amount_cents"])
                adjust = 0
                if data.get("keep_balance") and net_past:
                    s0 = settings(con)
                    cur_init = int(s0.get("initial_balance_cents") or 0)
                    adjust = -net_past
                    con.execute("INSERT OR REPLACE INTO settings VALUES('initial_balance_cents',?)",
                                (str(cur_init + adjust),))
                summary = {"income_count": inc_n, "expense_count": exp_n,
                           "income_cents": inc_sum, "expense_cents": exp_sum}
                con.execute("INSERT INTO imports VALUES(?,?,?,?)",
                            (import_id, int(time.time()), json.dumps(summary), adjust))
                con.commit()
                self.send_json({"ok": True, "import_id": import_id, "summary": summary})
            elif path == "/api/import/undo":
                row = con.execute("SELECT balance_adjust_cents FROM imports WHERE id=?",
                                  (data.get("import_id",""),)).fetchone()
                if not row:
                    self.send_json({"error":"importação não encontrada"},404)
                else:
                    cur = con.execute("DELETE FROM transactions WHERE import_id=?", (data["import_id"],))
                    if row["balance_adjust_cents"]:
                        s0 = settings(con)
                        cur_init = int(s0.get("initial_balance_cents") or 0)
                        con.execute("INSERT OR REPLACE INTO settings VALUES('initial_balance_cents',?)",
                                    (str(cur_init - row["balance_adjust_cents"]),))
                    con.execute("DELETE FROM imports WHERE id=?", (data["import_id"],))
                    con.commit()
                    self.send_json({"ok": True, "removed": cur.rowcount})
            elif path == "/api/examples/remove":
                con.execute("DELETE FROM transactions WHERE description LIKE 'EXEMPLO —%'")
                con.commit(); self.send_json({"ok":True})
            else:
                self.send_json({"error":"não encontrado"},404)
        except (KeyError, ValueError, TypeError) as e:
            self.send_json({"error":f"dados inválidos: {e}"},400)
        finally:
            con.close()

if __name__ == "__main__":
    init_db()
    con = db(); n = con.execute("SELECT COUNT(*) c FROM users").fetchone()["c"]; con.close()
    if n == 0:
        if not (ADMIN_EMAIL and valid_email(ADMIN_EMAIL) and ADMIN_PASSWORD):
            print("ERRO: defina ADMIN_EMAIL (um e-mail válido) e ADMIN_PASSWORD "
                  "para criar a conta inicial."); raise SystemExit(1)
    print(f"FiniFácil em http://0.0.0.0:{PORT} (banco: {DB_PATH})")
    ThreadingHTTPServer(("0.0.0.0", PORT), H).serve_forever()
