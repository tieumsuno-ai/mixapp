#!/usr/bin/env python3
# Relais de l'écran maison — tourne en continu sur le NAS (Container Station).
# Toutes les 15 minutes :
#   1. met à jour la page (index.html) dans le dossier Web si une nouvelle version est publiée ;
#   2. une fois par jour, relève les actualités des sites des mairies (ACTUS) dans actus.json ;
#   2 bis. si FOOT_FFF est fourni, résultats et classement de clubs amateurs (API FFF) dans foot_fff.json ;
#   2 ter. si l'adresse iCal secrète d'un agenda Google est fournie (AGENDA_ICS), écrit agenda.json ;
#   3. si les codes Netatmo sont fournis, relève la température de chaque pièce
#      et l'écrit dans interieur.json, que la page affiche.
# En parallèle, une petite API (port 8099) permet à la page de piloter les enceintes Sonos
# du réseau local (lecture, pause, titre suivant/précédent, volume du groupe),
# et, si une box Tydom est configurée, les lumières et volets Delta Dore (connexion locale à la box).
# Les codes Netatmo arrivent par variables d'environnement au premier démarrage ;
# le jeton de renouvellement (il change à chaque fois) est ensuite gardé dans /config/jeton.json.
# config.js (réglages personnels) n'est jamais touché.
import warnings
warnings.filterwarnings("ignore", category=DeprecationWarning)
import asyncio, base64, datetime, email.utils, hashlib, html, unicodedata, ipaddress, json, os, re, socket, ssl, struct, threading, time, urllib.error, urllib.parse, urllib.request
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

API = "https://api.netatmo.com"
DEPOT = os.environ.get("DEPOT", "https://raw.githubusercontent.com/tieumsuno-ai/mixapp/main/ecran-maison/")
WEB = "/web"
CONF = "/config/jeton.json"
INTERVALLE = int(os.environ.get("INTERVALLE_MINUTES", "15")) * 60
NETATMO = bool(os.environ.get("NETATMO_CLIENT_ID") and os.environ.get("NETATMO_CLIENT_SECRET"))


def log(*a):
    print(datetime.datetime.now().strftime("%d/%m %H:%M"), *a, flush=True)


def ecrire(nom, contenu):
    cible = os.path.join(WEB, nom)
    tmp = cible + ".tmp"
    with open(tmp, "wb") as f:
        f.write(contenu)
    os.chmod(tmp, 0o644)
    os.replace(tmp, cible)


# ---------- 1. Mise à jour de la page ----------
def maj_page():
    try:
        with urllib.request.urlopen(DEPOT + "index.html?t=%d" % time.time(), timeout=30) as r:
            nouv = r.read()
        if len(nouv) < 5000 or b"<!DOCTYPE html>" not in nouv[:300] or b"config.js" not in nouv:
            log("Page téléchargée invalide, ignorée")
            return
        # empreinte de la version, inscrite dans la page : l'écran la compare pour savoir qu'il doit se recharger
        nouv = nouv.replace(b'var VERSION_PAGE = "__VERSION_PAGE__"', b'var VERSION_PAGE = "' + hashlib.md5(nouv).hexdigest()[:12].encode() + b'"', 1)
        try:
            with open(os.path.join(WEB, "index.html"), "rb") as f:
                anc = f.read()
        except OSError:
            anc = b""
        if nouv != anc:
            ecrire("index.html", nouv)
            log("Page mise à jour (%d octets)" % len(nouv))
    except Exception as e:
        log("Mise à jour de la page impossible :", repr(e))


# images du lutin farceur (blagues de décembre) : copiées une fois à côté de la page, puis à chaque redémarrage
LUTIN = ["coucou", "danse", "grimace", "boude", "coupable"]
POLICES = ["outfit-200", "outfit-300", "outfit-800", "ecriture-400"]
lutin_fait = False


def maj_lutin():
    global lutin_fait
    if lutin_fait:
        return
    try:
        os.makedirs(os.path.join(WEB, "lutin"), exist_ok=True)
        for n in LUTIN:
            with urllib.request.urlopen(DEPOT + "lutin/%s.png" % n, timeout=30) as r:
                d = r.read()
            if d[:8] == b"\x89PNG\r\n\x1a\n":
                ecrire("lutin/%s.png" % n, d)
        os.makedirs(os.path.join(WEB, "polices"), exist_ok=True)
        for n in POLICES:
            with urllib.request.urlopen(DEPOT + "polices/%s.woff2" % n, timeout=30) as r:
                d = r.read()
            if d[:4] == b"wOF2":
                ecrire("polices/%s.woff2" % n, d)
        lutin_fait = True
        log("Images du lutin et polices à jour")
    except Exception as e:
        log("Images du lutin impossibles à récupérer :", repr(e))


# ---------- 2 bis. Actualités des mairies (flux RSS des sites officiels) ----------
ACTUS = [x.strip() for x in os.environ.get("ACTUS", "").split(",") if x.strip()]   # « Nom=https://site/feed/ »
ACTUS_HEURE = int(os.environ.get("ACTUS_HEURE", "6"))   # une seule lecture par jour, à partir de 6 h
actus_jour = None


def actus_a_faire():
    """Vrai au démarrage, puis une fois par jour après ACTUS_HEURE."""
    maintenant = datetime.datetime.now()
    if actus_jour is None:
        return True
    return actus_jour != maintenant.date() and maintenant.hour >= ACTUS_HEURE


def texte_propre(t):
    t = re.sub(r"<[^>]+>", " ", html.unescape(t or ""))
    t = unicodedata.normalize("NFKC", t).replace("...", "…")   # 𝗔𝗕𝗖 (gras « Facebook ») → ABC
    t = re.sub(r"\s*\[(…|&hellip;|\.\.\.)\]\s*$", "…", t)
    t = re.sub(r"(Lire la suite|Continue reading|The post .*? appeared first on).*$", "", t)
    return re.sub(r"\s+", " ", t).strip()


def maj_actus():
    global actus_jour
    tout = []
    for source in ACTUS:
        nom, _, url = source.partition("=")
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (ecran-maison)"})
            with urllib.request.urlopen(req, timeout=30) as r:
                xml = r.read().decode("utf-8", "replace")
            for item in re.findall(r"<item>(.*?)</item>", xml, re.S)[:6]:
                def c(nom_champ):
                    m = re.search(r"<%s[^>]*>(?:<!\[CDATA\[)?(.*?)(?:\]\]>)?</%s>" % (nom_champ, nom_champ), item, re.S)
                    return m.group(1) if m else ""
                try:
                    date = email.utils.parsedate_to_datetime(c("pubDate")).astimezone().strftime("%Y-%m-%dT%H:%M")
                except Exception:
                    continue
                contenu = c("content:encoded")
                img = re.search(r'<img[^>]+src="([^"]+)"', html.unescape(contenu))
                resume = texte_propre(c("description")) or texte_propre(contenu)
                titre = texte_propre(c("title"))
                lettres = [x for x in titre if x.isalpha()]
                if lettres and sum(x.isupper() for x in lettres) > 0.7 * len(lettres):   # titre tout en capitales
                    titre = titre.lower()
                    titre = re.sub(r"\b" + re.escape(nom.strip().lower()) + r"\b", nom.strip(), titre)
                    i = next((k for k, x in enumerate(titre) if x.isalpha()), 0)
                    titre = titre[:i] + titre[i:i + 1].upper() + titre[i + 1:]
                resume = re.sub(r"[.…]\s*…$", ".", resume)
                tout.append({"source": nom.strip(), "titre": titre, "date": date,
                             "resume": resume[:220] + ("…" if len(resume) > 220 else ""),
                             "image": img.group(1) if img else "", "lien": texte_propre(c("link"))})
        except Exception as e:
            log("Actus %s indisponibles :" % nom, repr(e))
    if tout:
        actus_jour = datetime.datetime.now().date()
        tout.sort(key=lambda x: x["date"], reverse=True)
        ecrire("actus.json", json.dumps(tout, ensure_ascii=False).encode("utf-8"))


# ---------- 2 ter. Agenda Google (adresse secrète au format iCal) ----------
AGENDA_ICS = os.environ.get("AGENDA_ICS", "")
AGENDA_JOURS = int(os.environ.get("AGENDA_JOURS", "14"))
JOURS_ICS = {"MO": 0, "TU": 1, "WE": 2, "TH": 3, "FR": 4, "SA": 5, "SU": 6}


def date_ics(valeur, params):
    """→ (datetime local naïf, journée entière ?)"""
    v = valeur.strip()
    if "VALUE=DATE" in params or len(v) == 8:
        return datetime.datetime.strptime(v[:8], "%Y%m%d"), True
    d = datetime.datetime.strptime(v[:15], "%Y%m%dT%H%M%S")
    if v.endswith("Z"):
        d = d.replace(tzinfo=datetime.timezone.utc).astimezone().replace(tzinfo=None)
    else:
        m = re.search(r"TZID=([^;:]+)", params)
        if m:
            try:
                from zoneinfo import ZoneInfo
                d = d.replace(tzinfo=ZoneInfo(m.group(1))).astimezone().replace(tzinfo=None)
            except Exception:
                pass
    return d, False


def occurrences(debut, regle, exdates, fin_fenetre):
    """Dates de début d'un événement répétitif (RRULE simple : DAILY/WEEKLY/MONTHLY/YEARLY)."""
    r = dict(x.split("=", 1) for x in regle.split(";") if "=" in x)
    freq, pas = r.get("FREQ"), int(r.get("INTERVAL", "1"))
    compte = int(r["COUNT"]) if "COUNT" in r else None
    jusqua = date_ics(r["UNTIL"], "")[0] if "UNTIL" in r else None
    jours = [JOURS_ICS[j[-2:]] for j in r.get("BYDAY", "").split(",") if j[-2:] in JOURS_ICS] if freq == "WEEKLY" else []
    res, n, i = [], 0, 0
    while i < 3000:
        if freq == "DAILY":
            cands = [debut + datetime.timedelta(days=i * pas)]
        elif freq == "WEEKLY":
            lundi = debut - datetime.timedelta(days=debut.weekday()) + datetime.timedelta(weeks=i * pas)
            cands = [lundi + datetime.timedelta(days=j) for j in sorted(jours)] if jours else [debut + datetime.timedelta(weeks=i * pas)]
        elif freq in ("MONTHLY", "YEARLY"):
            mois = debut.month - 1 + (i * pas if freq == "MONTHLY" else i * pas * 12)
            try:
                cands = [debut.replace(year=debut.year + mois // 12, month=mois % 12 + 1)]
            except ValueError:
                cands = []
        else:
            return [debut]
        i += 1
        for c in cands:
            if c < debut:
                continue
            if (jusqua and c > jusqua) or c > fin_fenetre or (compte is not None and n >= compte):
                return res
            n += 1
            if c not in exdates:
                res.append(c)
    return res


def maj_agenda():
    try:
        with urllib.request.urlopen(AGENDA_ICS, timeout=30) as r:
            ics = r.read().decode("utf-8", "replace")
    except Exception as e:
        log("Agenda indisponible :", type(e).__name__)      # l'adresse est secrète : pas de détail dans le journal
        return
    ics = re.sub(r"\r?\n[ \t]", "", ics)                     # lignes repliées
    auj = datetime.datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)
    fin = auj + datetime.timedelta(days=AGENDA_JOURS)
    evts, annules = [], set()
    for bloc in re.findall(r"BEGIN:VEVENT(.*?)END:VEVENT", ics, re.S):
        champs, exdates = {}, set()
        for ligne in bloc.strip().splitlines():
            if ":" not in ligne:
                continue
            tete, _, val = ligne.partition(":")
            nom, _, params = tete.partition(";")
            if nom == "EXDATE":
                for v in val.split(","):
                    exdates.add(date_ics(v, params)[0])
            else:
                champs.setdefault(nom, (val, params))
        if "DTSTART" not in champs or champs.get("STATUS", ("",))[0] == "CANCELLED":
            if "RECURRENCE-ID" in champs:
                annules.add((champs.get("UID", ("",))[0], date_ics(*champs["RECURRENCE-ID"])[0]))
            continue
        debut, journee = date_ics(*champs["DTSTART"])
        fin_evt = date_ics(*champs["DTEND"])[0] if "DTEND" in champs else debut + datetime.timedelta(days=1 if journee else 0, hours=0 if journee else 1)
        duree = fin_evt - debut
        uid = champs.get("UID", ("",))[0]
        if "RECURRENCE-ID" in champs:                          # occurrence modifiée d'une série
            annules.add((uid, date_ics(*champs["RECURRENCE-ID"])[0]))
        dates = occurrences(debut, champs["RRULE"][0], exdates, fin) if "RRULE" in champs else [debut]
        titre = champs.get("SUMMARY", ("(sans titre)",))[0].replace("\\,", ",").replace("\\;", ";").replace("\\n", " ").strip()
        lieu = champs.get("LOCATION", ("",))[0].replace("\\,", ",").replace("\\n", " ").strip()
        for d in dates:
            f = d + duree
            if f <= auj or d >= fin:
                continue
            evts.append({"uid": uid, "rid": d, "mod": "RECURRENCE-ID" in champs, "titre": titre, "lieu": lieu.split(",")[0],
                         "debut": d.strftime("%Y-%m-%dT%H:%M"), "fin": f.strftime("%Y-%m-%dT%H:%M"), "journee": journee})
    evts = [e for e in evts if e["mod"] or (e["uid"], e["rid"]) not in annules]
    for e in evts:
        for k in ("uid", "rid", "mod"):
            e.pop(k, None)
    evts.sort(key=lambda e: (e["debut"], not e["journee"]))
    ecrire("agenda.json", json.dumps(evts, ensure_ascii=False).encode("utf-8"))


# ---------- 2 quater. Menus de la cantine (PDF déposés dans le dossier Web/cantine) ----------
# Déposez chaque mois le PDF du menu dans Web/cantine ; le relais le lit et écrit cantine.json.
CANTINE = os.path.join(WEB, "cantine")
JOURS_MENU = ["LUNDI", "MARDI", "MERCREDI", "JEUDI", "VENDREDI"]
pdfminer_pret = False


def preparer_pdfminer():
    global pdfminer_pret
    if pdfminer_pret:
        return True
    try:
        import pdfminer  # noqa: F401
    except ImportError:
        import subprocess, sys
        log("Cantine : installation du lecteur de PDF…")
        r = subprocess.run([sys.executable, "-m", "pip", "install", "-q", "--disable-pip-version-check", "pdfminer.six"],
                           capture_output=True, text=True)
        if r.returncode != 0:
            log("Cantine : installation impossible", r.stderr[-300:])
            return False
    pdfminer_pret = True
    return True


def lignes_pdf(page):
    from pdfminer.layout import LTTextLine
    res, H = [], page.height
    def visite(o):
        if isinstance(o, LTTextLine):
            t = o.get_text().strip()
            if t:
                res.append((o.x0, o.x1, H - o.y1, t))
        elif hasattr(o, "__iter__"):
            for e in o:
                visite(e)
    visite(page)
    return res


def lire_menu(chemin, annee_ref=None):
    menus = {}
    from pdfminer.high_level import extract_pages
    for page in extract_pages(chemin):
        L = lignes_pdf(page)
        tout = " ".join(t for _, _, _, t in L)
        m = re.search(r"Semaine du (\d\d)/(\d\d) au (\d\d)/(\d\d)", tout)
        if not m:
            continue
        # colonnes : centres des en-têtes de jours
        centres = {}
        for x0, x1, y, t in L:
            for j in JOURS_MENU:
                if t.upper() == j:
                    centres[j] = (x0 + x1) / 2
        if len(centres) < 5:
            continue
        cx = [centres[j] for j in JOURS_MENU]
        bornes_x = [cx[0] - (cx[1] - cx[0]) / 2] + [(cx[i] + cx[i + 1]) / 2 for i in range(4)] + [cx[4] + (cx[4] - cx[3]) / 2]
        haut_jours = min(y for x0, x1, y, t in L if t.upper() in JOURS_MENU)
        # lignes : étiquettes de la colonne de gauche
        etiq = []
        for x0, x1, y, t in L:
            if x1 < bornes_x[0] + 5:
                tu = t.upper()
                if tu.startswith("HORS"): etiq.append((y, "entree"))
                elif tu.startswith("PLAT"): etiq.append((y, "plat"))
                elif tu.startswith("GARNITURE"): etiq.append((y, "garniture"))
                elif tu.startswith("PRODUIT"): etiq.append((y, "laitier"))
                elif tu.startswith("DESSERT"): etiq.append((y, "dessert"))
                elif tu.startswith("DÉCLINAISON") or tu.startswith("DECLINAISON"): etiq.append((y, "sansporc"))
        etiq.sort()
        if not etiq:
            continue
        # la 1re « déclinaison sans porc » suit l'entrée, la 2e suit le plat
        noms, vu_plat = [], False
        for y, n in etiq:
            if n == "plat": vu_plat = True
            if n == "sansporc": n = "plat_sansporc" if vu_plat else "entree_sansporc"
            noms.append((y, n))
        bornes_y = [haut_jours + 8]
        for i in range(len(noms) - 1):
            bornes_y.append((noms[i][0] + noms[i + 1][0]) / 2 + 4)
        dernier = noms[-1][0]
        bornes_y.append(dernier + 28)              # la légende commence juste sous le dessert
        # date du lundi
        a = annee_ref or datetime.date.today().year
        lundi = datetime.date(a, int(m.group(2)), int(m.group(1)))
        if annee_ref is None and (lundi - datetime.date.today()).days > 200:
            lundi = lundi.replace(year=a - 1)
        if annee_ref is None and (datetime.date.today() - lundi).days > 200:
            lundi = lundi.replace(year=a + 1)
        cases = {}
        for x0, x1, y, t in sorted(L, key=lambda e: (e[2], e[0])):
            xc = (x0 + x1) / 2
            if xc < bornes_x[0] or xc > bornes_x[5] or y < bornes_y[0] or y > bornes_y[-1]:
                continue
            col = next(i for i in range(5) if bornes_x[i] <= xc <= bornes_x[i + 1])
            lig = next((i for i in range(len(noms)) if bornes_y[i] <= y < bornes_y[i + 1]), None)
            if lig is None or re.search(r"agriculture|biologique|végétarien|Fabrication maison|LE CHEF|ET SON|SOUHAITENT|clicetmiam|code à saisir|Produit de saison|contenant du porc", t, re.I):
                continue
            cases.setdefault((col, noms[lig][1]), []).append(t)
        for col in range(5):
            jour = (lundi + datetime.timedelta(days=col)).isoformat()
            d = {}
            for (c, n), morceaux in cases.items():
                if c == col:
                    texte = re.sub(r"\s+", " ", " ".join(morceaux)).strip()
                    if texte:
                        d[n] = texte
            if d:
                menus[jour] = d
    return menus



def maj_cantine():
    try:
        os.makedirs(CANTINE, exist_ok=True)
        os.chmod(CANTINE, 0o777)
    except OSError:
        pass
    try:
        pdfs = [os.path.join(CANTINE, n) for n in os.listdir(CANTINE) if n.lower().endswith(".pdf")]
    except OSError:
        return
    if not pdfs:
        return
    cible = os.path.join(WEB, "cantine.json")
    recent = max(os.path.getmtime(x) for x in pdfs)
    if os.path.exists(cible) and os.path.getmtime(cible) >= recent:
        return
    if not preparer_pdfminer():
        return
    menus = {}
    for x in sorted(pdfs, key=os.path.getmtime):
        try:
            menus.update(lire_menu(x))
        except Exception as e:
            log("Cantine : PDF illisible", os.path.basename(x), repr(e))
    if menus:
        ecrire("cantine.json", json.dumps(menus, ensure_ascii=False).encode("utf-8"))
        log("Cantine : %d jours de menus (%s → %s)" % (len(menus), min(menus), max(menus)))


# ---------- 2 septies. « Ce jour-là » : éphéméride de Wikipédia (page « 28 novembre ») ----------
# Événements, naissances, décès et journées (internationales / nationales) du jour → jour.json, une fois par jour.
JOUR_MOIS = ["janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre", "octobre", "novembre", "décembre"]
jour_fait = None


def wikitexte_propre(t):
    t = re.sub(r"<ref[^>]*/>|<ref[^>]*>.*?</ref>|<!--.*?-->", "", t, flags=re.S)
    t = re.sub(r"\{\{\s*unité\|([^{}|]*)\|([^{}|]*)[^{}]*\}\}", r"\1 \2", t, flags=re.I)   # {{unité|200|km}} → 200 km
    for _ in range(4):                                     # modèles : {{date-|18 octobre 1541}} → 18 octobre 1541, {{Albanie}} → Albanie
        t = re.sub(r"\{\{\s*(?:date|date-|date de naissance|date de décès|nobr|lang\|[a-z-]+|s-?|-s-?|sp|nombre|unité)\|([^{}|]*)(?:\|[^{}]*)?\}\}",
                   lambda m: m.group(1), t, flags=re.I)
        t = re.sub(r"\{\{\s*([^{}|]{2,40})\s*\}\}", lambda m: m.group(1) if m.group(1)[:1].isupper() and " " not in m.group(1).strip() else "", t)
        t = re.sub(r"\{\{[^{}]*\}\}", "", t)
    t = re.sub(r"\[\[(?:[^\]|]*\|)?([^\]]*)\]\]", r"\1", t)
    t = re.sub(r"\[https?://\S+\s*([^\]]*)\]", r"\1", t)
    t = t.replace("'''", "").replace("''", "").replace("&nbsp;", " ")
    t = re.sub(r"<[^>]+>", "", t)
    return re.sub(r"\s+", " ", html.unescape(t)).strip(" .;:,")


def lire_ephemeride(wt):
    sections, courante, sous = {}, None, ""
    for ligne in wt.split("\n"):
        m = re.match(r"^(={2,4})\s*(.*?)\s*\1\s*$", ligne)
        if m:
            titre = wikitexte_propre(m.group(2)).lower()
            if len(m.group(1)) == 2:
                courante, sous = titre, ""
            else:
                sous = titre
            continue
        if not courante or not ligne.startswith("*"):
            continue
        brut = ligne.lstrip("*: ").strip()
        y = re.match(r"^(?:\[\[(?:[^\]|]*\|)?(-?\d{1,4})\]\]|\{\{date-?\|(-?\d{1,4})\}\}|(-?\d{1,4}))\s*(?:av\. J\.-C\.\s*)?[:,–-]\s*(.*)$", brut)
        annee, texte = (int(next(g for g in y.groups()[:3] if g)), y.group(4)) if y else (None, brut)
        lien = ""                                          # article principal de la ligne : sert à mesurer sa notoriété
        for cible in re.findall(r"\[\[([^\]|#]+)", texte):
            cible = cible.strip()
            if cible and not re.match(r"^-?\d", cible) and not re.search(r"siècle|janvier|février|mars \d|avril|mai \d|juin|juillet|août|septembre|octobre|novembre|décembre", cible, re.I):
                lien = cible
                break
        texte = wikitexte_propre(texte)
        if len(texte) < 4:
            continue
        sections.setdefault(courante, []).append({"annee": annee, "texte": texte, "sous": sous, "lien": lien})
    return sections


def popularite(titres):
    """Vues des 60 derniers jours sur Wikipédia pour chaque article (par paquets de 50)."""
    vues = {}
    titres = list(dict.fromkeys(t for t in titres if t))
    for i in range(0, len(titres), 50):
        paquet = titres[i:i + 50]
        try:
            url = "https://fr.wikipedia.org/w/api.php?" + urllib.parse.urlencode(
                {"action": "query", "prop": "pageviews", "pvipdays": "60", "titles": "|".join(paquet),
                 "redirects": "1", "format": "json", "formatversion": "2"})
            req = urllib.request.Request(url, headers={"User-Agent": "ecran-maison/1.0 (écran domestique ; relais personnel)"})
            with urllib.request.urlopen(req, timeout=30) as r:
                q = json.loads(r.read().decode("utf-8")).get("query", {})
            vers = {}
            for k in ("normalized", "redirects"):
                for x in q.get(k, []):
                    vers[x["from"]] = x["to"]
            par_titre = {pg.get("title"): sum(v or 0 for v in (pg.get("pageviews") or {}).values()) for pg in q.get("pages", [])}
            for t in paquet:
                c = t
                for _ in range(3):
                    c = vers.get(c, c)
                vues[t] = par_titre.get(c, 0)
        except Exception as e:
            log("Ce jour-là : notoriété indisponible :", repr(e))
    return vues


def sans_fichiers(t):
    """Retire les [[Fichier:…]] (crochets imbriqués dans la légende)."""
    while True:
        i = t.find("[[Fichier:")
        if i < 0:
            return t
        n, j = 0, i
        while j < len(t):
            if t.startswith("[[", j):
                n += 1; j += 2; continue
            if t.startswith("]]", j):
                n -= 1; j += 2
                if n == 0:
                    break
                continue
            j += 1
        t = t[:i] + t[j:]


def lire_anecdotes():
    """« Le saviez-vous ? » de l'accueil de Wikipédia : anecdotes choisies et vérifiées par les contributeurs."""
    url = "https://fr.wikipedia.org/w/api.php?" + urllib.parse.urlencode(
        {"action": "parse", "page": "Wikipédia:Le saviez-vous ?/Anecdotes sur l'accueil", "prop": "wikitext", "format": "json", "formatversion": "2"})
    req = urllib.request.Request(url, headers={"User-Agent": "ecran-maison/1.0 (écran domestique ; relais personnel)"})
    with urllib.request.urlopen(req, timeout=30) as r:
        wt = json.loads(r.read().decode("utf-8"))["parse"]["wikitext"]
    out = []
    for ligne in wt.split("\n"):
        if not ligne.startswith("*"):
            continue
        t = re.sub(r"<!--.*?-->", "", ligne.lstrip("* "), flags=re.S)
        t = wikitexte_propre(sans_fichiers(t))
        t = re.sub(r"\s*\((?:photo|image|illustration|ci-contre|portrait|carte|sculpture|dessin|tableau|affiche)[^)]*\)", "", t, flags=re.I).strip()
        if 20 <= len(t) <= 220:
            out.append(t if t.endswith((".", "!", "?", "»")) else t + ".")
    return out


SPECTACLE = re.compile(r"télévis|téléfilm|sitcom|feuilleton|dessin animé|animat(?:eur|rice) de télé|émission de|présentat(?:eur|rice)|film|cinéma|acteur|actrice|réalisat|cinéaste|oscar|"
                       r"chanteu|musicien|compositeu|chanson|album|opéra|concert|rock|rappeu|guitar|pianiste|chef d'orchestre|groupe de musique|disque|single|festival|comédie musicale|clip", re.I)
GRAVE = re.compile(r"guerre|bataille|combat|attentat|massacre|génocide|extermin|camp de|concentration|déport|ghetto|pogrom|persécut|assassin|meurtre|crime| tu[ée]|mort|meurt|décès|exécut|"
                   r"bombard|invasion|armée|militaire|soldat|nazi|shoah|holocauste|terror|guillotin|catastrophe|séisme|naufrage|accident|crash|explosion|incendie|épidémie|victime|prisonnier|"
                   r"esclav|émeute|répression|coup d'état|dictat|drogue|overdose|suicide|scandale|procès|condamn|arrêt", re.I)


def maj_jour():
    global jour_fait
    auj = datetime.date.today()
    if jour_fait == auj and os.path.exists(os.path.join(WEB, "jour.json")):
        return
    titre = ("1er" if auj.day == 1 else str(auj.day)) + " " + JOUR_MOIS[auj.month - 1]
    url = "https://fr.wikipedia.org/w/api.php?" + urllib.parse.urlencode(
        {"action": "parse", "page": titre, "prop": "wikitext", "format": "json", "formatversion": "2", "redirects": "1"})
    req = urllib.request.Request(url, headers={"User-Agent": "ecran-maison/1.0 (écran domestique ; relais personnel)"})
    with urllib.request.urlopen(req, timeout=30) as r:
        wt = json.loads(r.read().decode("utf-8"))["parse"]["wikitext"]
    s = lire_ephemeride(wt)
    import random
    hasard_ = random.Random(auj.toordinal())             # même sélection toute la journée

    # on ne garde que l'essentiel : les lignes dont l'article Wikipédia est le plus consulté (écrites en gros sur l'écran)
    def candidats(cles, annee_min, long_max):
        return [e for k in s for e in s[k] if any(c in k for c in cles) and e["annee"] is not None
                and e["annee"] >= annee_min and len(e["texte"]) <= long_max]
    ev_c = candidats(["événement", "arts", "science", "économie", "sport"], 1000, 140)
    na_c = [e for e in candidats(["naissance"], 1700, 200) if "," in e["texte"]]
    # seulement la télé, le cinéma et la musique, et jamais un sujet grave
    ev_c = [e for e in ev_c if SPECTACLE.search(e["texte"]) and not GRAVE.search(e["texte"])]
    na_c = [e for e in na_c if SPECTACLE.search(e["texte"]) and not GRAVE.search(e["texte"])]
    de_c = [e for e in candidats(["décès"], 1700, 200) if "," in e["texte"]]
    vues = popularite([e["lien"] for e in ev_c + na_c + de_c])

    def meilleurs(l, n):
        hasard_.shuffle(l)                                # sans notoriété : au hasard, comme avant
        l = sorted(l, key=lambda e: -vues.get(e["lien"], 0))[:n]
        out = []
        for e in sorted(l, key=lambda e: e["annee"]):
            t = re.sub(r"\s*\([^()]*\d{3,4}[^()]*\)\s*$", "", e["texte"])
            out.append({"annee": e["annee"], "texte": t[:1].upper() + t[1:]})
        return out

    celeb = [e for k in s for e in s[k] if "célébration" in k]
    journees = [e["texte"] for e in celeb if "internation" in e["sous"] or re.search(r"journée (mondiale|internationale)", e["texte"], re.I)]
    nat = [e["texte"] for e in celeb if "nationa" in e["sous"] and "internation" not in e["sous"]]
    france = [t for t in nat if t.lower().startswith("france")]
    nationales = [t for t in nat if not t.lower().startswith("france")]
    data = {"date": auj.isoformat(), "titre": titre,
            "evenements": meilleurs(ev_c, 3), "naissances": meilleurs(na_c, 3), "deces": [],
            "journees": [j for j in journees if not j.lower().startswith("pas de")][:2],
            "france": france[:1], "nationales": nationales[:1]}
    try:
        data["anecdotes"] = lire_anecdotes()
    except Exception as e:
        log("Ce jour-là : anecdotes indisponibles", repr(e)[:120])
    ecrire("jour.json", json.dumps(data, ensure_ascii=False).encode("utf-8"))
    jour_fait = auj
    log("Ce jour-là : %d événements, %d naissances, %d décès, %d journées" % (
        len(data["evenements"]), len(data["naissances"]), len(data["deces"]), len(data["journees"])))


# ---------- 2 sexies. Webcams (images réduites pour l'iPad) ----------
# WEBCAMS = « Nom;source;lat;lon;altitude | … » avec source = viewsurf:<n° de page pv.viewsurf.com>
# ou webcamhd:<image>:<config> (app.webcam-hd.com) ou image:<adresse d'une image rafraîchie>. Les images d'origine (4K, panoramas de 7000 px)
# sont trop lourdes pour le vieil iPad : le relais les réduit et les dépose dans /web/webcams.
WEBCAMS = [x.strip() for x in os.environ.get("WEBCAMS", "").split("|") if x.strip()]
webcams_derniere = 0
pillow_pret = False


def preparer_pillow():
    global pillow_pret
    if pillow_pret:
        return True
    try:
        import PIL  # noqa: F401
    except ImportError:
        import subprocess, sys
        log("Webcams : installation de Pillow…")
        r = subprocess.run([sys.executable, "-m", "pip", "install", "-q", "--disable-pip-version-check", "pillow"],
                           capture_output=True, text=True)
        if r.returncode != 0:
            log("Webcams : installation impossible", r.stderr[-300:])
            return False
    pillow_pret = True
    return True


def telecharger(url, limite=40_000_000):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (ecran-maison)"})
    with urllib.request.urlopen(req, timeout=40) as r:
        return r.read(limite)


def reduire(octets, nom, largeur, hauteur_max):
    from PIL import Image
    import io
    im = Image.open(io.BytesIO(octets))
    im.draft("RGB", (largeur, hauteur_max))          # décodage JPEG directement à taille réduite
    im = im.convert("RGB")
    im.thumbnail((largeur, hauteur_max), Image.LANCZOS)
    sortie = io.BytesIO()
    im.save(sortie, "JPEG", quality=82, optimize=True, progressive=True)
    ecrire(os.path.join("webcams", nom), sortie.getvalue())
    return im.size


def source_webcam(src):
    """→ (url de l'image d'origine, heure de prise de vue ISO ou None, vidéo HLS du dernier film ou None)"""
    genre, _, reste = src.partition(":")
    if genre == "viewsurf":
        # page publique → identifiant du film (webcam à films) ou du direct ; l'API du lecteur donne l'image en grand
        page = telecharger("https://pv.viewsurf.com/%s" % reste.strip(), 2_000_000).decode("utf-8", "replace")
        v = re.search(r'"source"\s*:\s*"([0-9a-f-]{20,})"', page)
        m = re.search(r"//(filmspv\.viewsurf\.com/[^\"' ]+?/media_(\d+))\.jpg", page)
        quand = datetime.datetime.fromtimestamp(int(m.group(2))).strftime("%Y-%m-%dT%H:%M") if m else None
        image, video = ("https://" + m.group(1) + ".jpg") if m else None, None
        if v:
            for serveur in ("platforms11", "platforms9", "platforms7"):
                try:
                    man = json.loads(telecharger("https://%s.joada.net/api/videos/manifest/%s" % (serveur, v.group(1)), 200_000).decode("utf-8"))
                    break
                except Exception:
                    man = {}
            image = image or man.get("poster")
            # vidéo seulement s'il existe une version HD (1080p) : le vieil iPad ne lit pas la 4K
            try:
                maitre = man.get("m3u8") or ""
                liste = telecharger(maitre, 100_000).decode("utf-8", "replace")
                for res, uri in re.findall(r"RESOLUTION=(\d+)x\d+[^\n]*\n([^\n#]+)", liste):
                    if int(res) <= 1920:
                        video = maitre.rsplit("/", 1)[0] + "/" + uri.strip()
                        break
            except Exception:
                pass
        if not image:
            raise ValueError("image introuvable")
        return image, quand, video
    if genre == "webcamhd":
        image, _, config = reste.partition(":")
        base = "https://app.webcam-hd.com/api/webcam/%s/%s/last-update?config=%s" % (image, image, config)
        quand = None
        try:
            lu = json.loads(telecharger(base, 100_000).decode("utf-8"))
            quand = datetime.datetime.strptime(lu["lastUpdate"][:16], "%Y-%m-%dT%H:%M").replace(
                tzinfo=datetime.timezone.utc).astimezone().strftime("%Y-%m-%dT%H:%M")
        except Exception:
            pass
        return ("https://app.webcam-hd.com/api/webcam-image/panorama/%s/mega_%s.jpg?config=%s" % (image, image, config),
                quand, None)
    if genre in ("image", "http", "https"):          # image fixe rafraîchie par le site (ex. Windy)
        return (src if genre != "image" else reste.strip()), None, None
    raise ValueError("source inconnue : " + src)


def maj_webcams():
    global webcams_derniere
    if time.time() - webcams_derniere < 9 * 60 or not preparer_pillow():
        return
    webcams_derniere = time.time()
    os.makedirs(os.path.join(WEB, "webcams"), exist_ok=True)
    try:
        with open(os.path.join(WEB, "webcams.json"), encoding="utf-8") as f:
            avant = {c["id"]: c for c in json.load(f).get("cams", [])}
    except Exception:
        avant = {}
    cams = []
    for x in WEBCAMS:
        p = [s.strip() for s in x.split(";")]
        if len(p) < 2:
            continue
        ident = re.sub(r"[^a-z0-9]+", "-", unicodedata.normalize("NFKD", p[0]).encode("ascii", "ignore").decode().lower()).strip("-")
        cam = {"id": ident, "nom": p[0]}
        for i, k in ((2, "lat"), (3, "lon"), (4, "alt")):
            try:
                cam[k] = float(p[i])
            except (IndexError, ValueError):
                pass
        try:
            url, quand, video = source_webcam(p[1])
            ancienne = avant.get(ident) or {}
            if quand and quand == ancienne.get("quand") and ancienne.get("largeur", 0) <= 1800 and os.path.exists(os.path.join(WEB, "webcams", ident + ".jpg")):
                cam.update({k: ancienne[k] for k in ("quand", "largeur", "hauteur", "v") if k in ancienne})
            else:
                octets = telecharger(url)
                empreinte = hashlib.md5(octets).hexdigest()[:12]
                if not quand and empreinte == ancienne.get("empreinte") and ancienne.get("largeur", 0) <= 1800 and os.path.exists(os.path.join(WEB, "webcams", ident + ".jpg")):
                    cam.update({k: ancienne[k] for k in ("quand", "largeur", "hauteur", "v", "empreinte") if k in ancienne})
                else:
                    l, h = reduire(octets, ident + ".jpg", 1800, 640)      # assez net pour l'iPad, sans saturer sa mémoire
                    reduire(octets, ident + "_tn.jpg", 420, 160)
                    cam.update({"quand": quand or datetime.datetime.now().strftime("%Y-%m-%dT%H:%M"), "largeur": l, "hauteur": h,
                                "v": int(time.time()), "empreinte": empreinte})
            if video:
                cam["video"] = video
            cam["img"] = "webcams/%s.jpg?v=%s" % (ident, cam.get("v", 0))
            cam["tn"] = "webcams/%s_tn.jpg?v=%s" % (ident, cam.get("v", 0))
            cams.append(cam)
        except Exception as e:
            log("Webcams : %s indisponible" % p[0], repr(e))
            if ident in avant:
                cams.append(avant[ident])          # on garde la dernière image connue
    if cams:
        ecrire("webcams.json", json.dumps({"maj": datetime.datetime.now().strftime("%Y-%m-%dT%H:%M"), "cams": cams},
                                          ensure_ascii=False).encode("utf-8"))


# ---------- 2 quinquies. Clubs amateurs (championnats et coupes FFF) ----------
# FOOT_FFF = « 17767=Chambly » (numéro de club FFF = nom court ; plusieurs clubs séparés par des virgules).
# Résultats, calendrier et classement de l'équipe première senior, lus sur l'API publique de la FFF
# (celle des sites des districts et ligues) ; la page ne peut pas la lire elle-même (pas de CORS) → foot_fff.json.
FOOT_FFF = [x.strip() for x in os.environ.get("FOOT_FFF", "").split(",") if x.strip()]
FFF = "https://api-dofa.fff.fr"
fff_derniere = 0
SIGLES = {"SAS", "ASC", "FCSR", "USCO", "ESTAC", "OGC", "AJA", "SCO", "USL", "USM", "ESA", "ASPTT"}
PETITS_MOTS = {"DE", "DU", "DES", "LA", "LE", "LES", "ST", "STE", "SUR", "EN", "AU", "ET"}


def fff_json(chemin):
    req = urllib.request.Request(FFF + chemin, headers={"User-Agent": "Mozilla/5.0 (ecran-maison)", "Accept": "application/ld+json"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read().decode("utf-8"))


def nom_club(n):
    """« CHAMBLY OISE FC » → « Chambly Oise FC » ; sigles (FC, US, AS…) gardés en capitales."""
    mots = []
    for m in (n or "").split():
        if m in PETITS_MOTS:
            mots.append(m.capitalize() if m in ("ST", "STE") else m.lower())
        elif m == "S/MER":
            mots.append("s/Mer")
        elif len(m.strip(".")) <= 3 and "." not in m[:-1] or m in SIGLES:
            mots.append(m)
        else:
            mots.append(re.sub(r"[^\W\d_]+", lambda x: x.group(0).capitalize(), m))
    t = " ".join(mots)
    return t[:1].upper() + t[1:]


def est_nous(eq, club):
    return bool(eq) and (eq.get("club") or {}).get("cl_no") == club and eq.get("category_code") == "SEM" and eq.get("number") == 1


def match_fff(x, club):
    dom, ext = x.get("home") or {}, x.get("away") or {}
    if not x.get("date") or not (est_nous(dom, club) or est_nous(ext, club)):
        return None
    c = x.get("competition") or {}
    if c.get("type") not in ("CH", "CP") or x.get("seems_postponed") == "O":   # pas les amicaux
        return None
    h = re.match(r"(\d{1,2})H(\d{2})", x.get("time") or "")
    date = x["date"][:10] + ("T%02d:%s" % (int(h.group(1)), h.group(2)) if h else "T00:00")
    sd, se = x.get("home_score"), x.get("away_score")
    nom_c = c.get("name") or ""
    if c.get("type") == "CP" and "COUPE DE FRANCE" in nom_c.upper():
        nom_c = "Coupe de France"
    elif c.get("type") == "CP":
        nom_c = nom_club(nom_c)
    m = {"date": date, "heure": bool(h), "compet": nom_c, "type": c.get("type"),
         "dom": nom_club(dom.get("short_name")), "ext": nom_club(ext.get("short_name")),
         "logoDom": (dom.get("club") or {}).get("logo") or "", "logoExt": (ext.get("club") or {}).get("logo") or "",
         "nousDom": est_nous(dom, club), "termine": sd is not None and se is not None, "sd": sd, "se": se}
    if x.get("home_nb_tir_but") is not None and x.get("away_nb_tir_but") is not None:
        m["tab"] = [x["home_nb_tir_but"], x["away_nb_tir_but"]]
    if c.get("type") == "CH":
        m["poule"] = [c.get("cp_no"), (x.get("phase") or {}).get("number"), (x.get("poule") or {}).get("stage_number"),
                      (x.get("poule") or {}).get("name") or "", (x.get("poule_journee") or {}).get("number")]
    return m


def classement_fff(cp, phase, poule, club):
    l = fff_json("/api/compets/%s/phases/%s/poules/%s/classement_journees" % (cp, phase, poule)).get("hydra:member") or []
    table = []
    for e in l:
        eq = e.get("equipe") or {}
        bp, bc = e.get("goals_for_count"), e.get("goals_against_count")
        table.append({"rang": e.get("rank"), "nom": nom_club(eq.get("short_name")), "pts": e.get("point_count"),
                      "j": e.get("total_games_count"), "g": e.get("won_games_count"), "n": e.get("draw_games_count"),
                      "p": e.get("lost_games_count"),
                      "diff": bp - bc if isinstance(bp, int) and isinstance(bc, int) else e.get("goals_diff"),
                      "nous": est_nous(eq, club)})
    table.sort(key=lambda t: t["rang"] or 99)
    return table


def equipe_fff(club, court):
    debut = (datetime.date.today() - datetime.timedelta(days=90)).isoformat()
    chemin, matchs, vus, logo = "/api/clubs/%d/matchs?ma_dat%%5Bafter%%5D=%s" % (club, debut), [], set(), ""
    for _ in range(25):
        a = fff_json(chemin)
        for x in a.get("hydra:member") or []:
            m = match_fff(x, club)
            if m and x.get("ma_no") not in vus:
                vus.add(x.get("ma_no"))
                matchs.append(m)
            for cote in ("home", "away"):
                if est_nous(x.get(cote), club) and (x[cote].get("club") or {}).get("logo"):
                    logo = x[cote]["club"]["logo"]
        suite = (a.get("hydra:view") or {}).get("hydra:next")
        if not suite:
            break
        chemin = suite
    matchs.sort(key=lambda m: m["date"])
    res = {"nom": court, "court": court, "club": club, "logo": logo, "matchs": matchs}
    champ_ = [m for m in matchs if m.get("poule")]
    if champ_:
        p = champ_[-1]["poule"]
        res["compet"] = champ_[-1]["compet"] + (" · " + nom_club(p[3]) if p[3] else "")
        res["competCourt"] = champ_[-1]["compet"]
        try:
            res["table"] = classement_fff(p[0], p[1], p[2], club)
        except Exception as e:
            log("FFF : classement indisponible", repr(e))
    return res


def maj_fff():
    """Toutes les heures ; toutes les 14 min un jour de match ; toutes les 2 min pendant un match (score en direct)."""
    global fff_derniere
    maintenant = time.time()
    aujourdhui = datetime.date.today().isoformat()
    jour_de_match, pendant = False, False
    try:
        with open(os.path.join(WEB, "foot_fff.json"), encoding="utf-8") as f:
            for e in json.load(f).get("equipes", []):
                for m in e.get("matchs", []):
                    if m["date"][:10] == aujourdhui:
                        jour_de_match = True
                        try:
                            debut = datetime.datetime.strptime(m["date"], "%Y-%m-%dT%H:%M").timestamp()
                            pendant |= m.get("heure") and debut - 10 * 60 <= maintenant <= debut + 140 * 60
                        except ValueError:
                            pass
    except Exception:
        pass
    if maintenant - fff_derniere < (110 if pendant else 14 * 60 if jour_de_match else 55 * 60):
        return
    equipes = []
    for x in FOOT_FFF:
        num, _, court = x.partition("=")
        try:
            equipes.append(equipe_fff(int(num), court.strip() or num))
        except Exception as e:
            log("FFF : club %s indisponible" % num, repr(e))
    if equipes:
        fff_derniere = maintenant
        ecrire("foot_fff.json", json.dumps({"maj": datetime.datetime.now().strftime("%Y-%m-%dT%H:%M"), "equipes": equipes},
                                           ensure_ascii=False).encode("utf-8"))


def boucle_fff():
    while True:
        try:
            maj_fff()
        except Exception as e:
            log("FFF :", repr(e))
        time.sleep(60)


# ---------- 2. Netatmo ----------
def post(url, data):
    req = urllib.request.Request(url, data=urllib.parse.urlencode(data).encode(), method="POST")
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.load(r)


def get(url, token, params=None):
    if params:
        url += "?" + urllib.parse.urlencode(params)
    req = urllib.request.Request(url, headers={"Authorization": "Bearer " + token})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.load(r)


def charger_refresh():
    try:
        with open(CONF) as f:
            return json.load(f)["refresh_token"]
    except Exception:
        return os.environ["NETATMO_REFRESH_TOKEN"]


def sauver_refresh(rt):
    tmp = CONF + ".tmp"
    with open(tmp, "w") as f:
        json.dump({"refresh_token": rt}, f)
    os.replace(tmp, CONF)


def nouveau_jeton():
    t = post(API + "/oauth2/token", {
        "grant_type": "refresh_token",
        "refresh_token": charger_refresh(),
        "client_id": os.environ["NETATMO_CLIENT_ID"],
        "client_secret": os.environ["NETATMO_CLIENT_SECRET"],
    })
    sauver_refresh(t["refresh_token"])
    return t["access_token"], time.time() + t.get("expires_in", 10800) - 300


def releve(token):
    pieces = []
    for h in get(API + "/api/homesdata", token)["body"].get("homes", []):
        noms = {r["id"]: r.get("name", "?") for r in h.get("rooms", [])}
        if not noms:
            continue
        etat = get(API + "/api/homestatus", token, {"home_id": h["id"]})["body"]["home"]
        for r in etat.get("rooms", []):
            t = r.get("therm_measured_temperature")
            if t is None:
                continue
            pieces.append({"nom": noms.get(r["id"], "?"), "temp": t,
                           "consigne": r.get("therm_setpoint_temperature")})
    return pieces


token, expire = None, 0


def maj_netatmo():
    global token, expire
    try:
        if not token or time.time() > expire:
            token, expire = nouveau_jeton()
        p = releve(token)
        ecrire("interieur.json", json.dumps(p, ensure_ascii=False).encode("utf-8"))
        log("Netatmo OK :", ", ".join("%s %.1f°" % (x["nom"], x["temp"]) for x in p))
    except urllib.error.HTTPError as e:
        log("Erreur Netatmo", e.code, e.read()[:300])
        token = None
    except Exception as e:
        log("Erreur Netatmo", repr(e))
        token = None


# ---------- 3. Sonos (UPnP local, port 1400 des enceintes) ----------
SONOS = os.environ.get("SONOS", "1") != "0"
SONOS_PORT_API = int(os.environ.get("SONOS_PORT_API", "8099"))
SONOS_RESEAU = os.environ.get("SONOS_RESEAU", "")   # ex. 192.168.1.0/24 (ou 192.168.1)
SONOS_IPS = [x.strip() for x in os.environ.get("SONOS_IPS", "").split(",") if x.strip()]
SONOS_PAS_VOLUME = int(os.environ.get("SONOS_PAS_VOLUME", "3"))

AV = ("/MediaRenderer/AVTransport/Control", "urn:schemas-upnp-org:service:AVTransport:1")
GRC = ("/MediaRenderer/GroupRenderingControl/Control", "urn:schemas-upnp-org:service:GroupRenderingControl:1")
ZGT = ("/ZoneGroupTopology/Control", "urn:schemas-upnp-org:service:ZoneGroupTopology:1")


def soap(ip, service, action, args=None, delai=4):
    chemin, urn = service
    corps = "".join("<%s>%s</%s>" % (k, html.escape(str(v)), k) for k, v in (args or {}).items())
    env = ('<?xml version="1.0" encoding="utf-8"?><s:Envelope xmlns:s="http://schemas.xmlsoap.org/soap/envelope/" '
           's:encodingStyle="http://schemas.xmlsoap.org/soap/encoding/"><s:Body><u:%s xmlns:u="%s">%s</u:%s>'
           '</s:Body></s:Envelope>') % (action, urn, corps, action)
    req = urllib.request.Request("http://%s:1400%s" % (ip, chemin), data=env.encode("utf-8"), method="POST",
                                 headers={"Content-Type": 'text/xml; charset="utf-8"',
                                          "SOAPACTION": '"%s#%s"' % (urn, action)})
    with urllib.request.urlopen(req, timeout=delai) as r:
        return r.read().decode("utf-8", "replace")


def champ(xml, nom):
    m = re.search(r"<(?:\w+:)?%s(?:\s[^>]*)?>(.*?)</(?:\w+:)?%s>" % (nom, nom), xml, re.S)
    return html.unescape(m.group(1)) if m else ""


def attr(balise, nom):
    m = re.search(r'\s%s="([^"]*)"' % nom, balise)
    return html.unescape(m.group(1)) if m else ""


def adresses_reseau(reseau=None):
    res = []
    for r in [x.strip() for x in (reseau if reseau is not None else SONOS_RESEAU).split(",") if x.strip()]:
        if "/" not in r:
            r = r.rstrip(".") + ".0/24"
        res += [str(h) for h in ipaddress.ip_network(r, strict=False).hosts()]
    return res


def port_ouvert(ip):
    try:
        with socket.create_connection((ip, 1400), timeout=0.6):
            return ip
    except OSError:
        return None


connues = list(SONOS_IPS)
topo = {"t": 0, "groupes": []}
verrou = threading.Lock()


def topologie():
    """Groupes d'enceintes : [{id, ip, nom}] (ip = coordinateur du groupe)."""
    global connues
    if time.time() - topo["t"] < 60 and topo["groupes"]:
        return topo["groupes"]
    with verrou:
        xml = None
        for ip in connues:
            try:
                xml = champ(soap(ip, ZGT, "GetZoneGroupState", delai=3), "ZoneGroupState")
                break
            except Exception:
                continue
        if xml is None:
            cand = adresses_reseau()
            if cand:
                log("Recherche des enceintes Sonos sur %d adresses…" % len(cand))
                with ThreadPoolExecutor(128) as ex:
                    ouverts = [i for i in ex.map(port_ouvert, cand) if i]
                for ip in ouverts:
                    try:
                        xml = champ(soap(ip, ZGT, "GetZoneGroupState", delai=3), "ZoneGroupState")
                        break
                    except Exception:
                        continue
        if xml is None:
            topo["t"], topo["groupes"] = time.time() - 40, []   # nouvel essai dans 20 s
            return []
        groupes, ips = [], []
        for m in re.finditer(r"<ZoneGroup\s([^>]*)>(.*?)</ZoneGroup>", xml, re.S):
            coord = attr(" " + m.group(1), "Coordinator")
            ip_coord, noms = None, []
            for b in re.findall(r"<(?:ZoneGroupMember|Satellite)\s[^>]*>", m.group(2)):
                u = re.search(r"//([\d.]+):1400", attr(b, "Location"))
                if u:
                    ips.append(u.group(1))
                if attr(b, "UUID") == coord and u:
                    ip_coord = u.group(1)
                if b.startswith("<ZoneGroupMember") and attr(b, "Invisible") != "1":
                    n = attr(b, "ZoneName")
                    if n and n not in noms:
                        noms.insert(0, n) if attr(b, "UUID") == coord else noms.append(n)
            if ip_coord and noms:
                groupes.append({"id": coord, "ip": ip_coord, "nom": " + ".join(noms)})
        nouv = sorted(set(ips))
        if nouv != sorted(connues):
            log("Sonos :", ", ".join(g["nom"] for g in groupes))
        connues = nouv or connues
        topo["t"], topo["groupes"] = time.time(), groupes
        return groupes


def secondes(t):
    try:
        h, m, s = [int(x) for x in t.split(":")]
        return h * 3600 + m * 60 + s
    except Exception:
        return 0


# Radio : Sonos ne donne que le logo de la station. On cherche la pochette de la chanson (« Artiste - Titre »)
# dans le catalogue public d'iTunes, puis de Deezer en secours. Une seule recherche par chanson, en arrière-plan, gardée en mémoire.
POCHETTES = {}            # clé -> url ("" si rien trouvé)
pochettes_en_cours = set()


def _norm(x):
    x = unicodedata.normalize("NFKD", x or "").encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", " ", re.sub(r"\(.*?\)|\[.*?\]|feat\..*|ft\..*", " ", x)).strip()


def _correspond(artiste, titre, a2, t2):
    a, t, a2, t2 = _norm(artiste), _norm(titre), _norm(a2), _norm(t2)
    if not a or not t or not a2 or not t2:
        return False
    mots_a = [m for m in a.split() if len(m) > 2] or a.split()
    artiste_ok = a in a2 or a2 in a or any(m in a2.split() for m in mots_a)
    titre_ok = t in t2 or t2 in t or t.split()[0] == t2.split()[0]
    return artiste_ok and titre_ok


def _chercher_pochette(cle, artiste, titre):
    url = ""
    try:
        q = urllib.parse.urlencode({"term": artiste + " " + titre, "entity": "song", "limit": 8, "country": "FR"})
        with urllib.request.urlopen("https://itunes.apple.com/search?" + q, timeout=10) as r:
            for x in json.loads(r.read().decode("utf-8", "replace")).get("results", []):
                if x.get("artworkUrl100") and _correspond(artiste, titre, x.get("artistName"), x.get("trackName")):
                    url = x["artworkUrl100"].replace("100x100bb", "600x600bb")
                    break
    except Exception as e:
        log("Pochette iTunes impossible :", repr(e))
    if not url:
        try:
            q = urllib.parse.urlencode({"q": 'artist:"%s" track:"%s"' % (artiste, titre), "limit": 8})
            with urllib.request.urlopen("https://api.deezer.com/search?" + q, timeout=10) as r:
                for x in json.loads(r.read().decode("utf-8", "replace")).get("data", []):
                    alb = x.get("album") or {}
                    if alb.get("cover_xl") and _correspond(artiste, titre, (x.get("artist") or {}).get("name"), x.get("title")):
                        url = alb["cover_xl"]
                        break
        except Exception as e:
            log("Pochette Deezer impossible :", repr(e))
    if len(POCHETTES) > 500:
        POCHETTES.clear()
    POCHETTES[cle] = url
    pochettes_en_cours.discard(cle)


def pochette_chanson(artiste, titre):
    if not artiste or not titre or len(titre) > 120:
        return ""
    cle = _norm(artiste) + "|" + _norm(titre)
    if cle in POCHETTES:
        return POCHETTES[cle]
    if cle not in pochettes_en_cours:
        pochettes_en_cours.add(cle)
        threading.Thread(target=_chercher_pochette, args=(cle, artiste, titre), daemon=True).start()
    return ""


STATIONS = {}             # adresse du flux -> nom de la station (fiche Sonos de la radio en cours)


def nom_station(ip, uri):
    if uri in STATIONS:
        return STATIONS[uri]
    nom = ""
    try:
        mi = soap(ip, AV, "GetMediaInfo", {"InstanceID": 0})
        nom = champ(champ(mi, "CurrentURIMetaData"), "title").strip()
        if re.match(r"^[\s\d_.:/-]*$", nom):
            nom = ""
    except Exception:
        pass
    if len(STATIONS) > 100:
        STATIONS.clear()
    STATIONS[uri] = nom
    return nom


def etat_groupe(g):
    ip = g["ip"]
    e = {"id": g["id"], "nom": g["nom"], "etat": "?", "titre": "", "artiste": "", "album": "",
         "pochette": "", "volume": None, "pos": 0, "duree": 0}
    try:
        e["etat"] = champ(soap(ip, AV, "GetTransportInfo", {"InstanceID": 0}), "CurrentTransportState")
        pi = soap(ip, AV, "GetPositionInfo", {"InstanceID": 0})
        meta = champ(pi, "TrackMetaData")
        e["titre"] = champ(meta, "title")
        e["artiste"] = champ(meta, "creator")
        e["album"] = champ(meta, "album")
        flux = champ(meta, "streamContent")
        if flux and not e["artiste"]:           # radio : « Artiste - Titre »
            a, _, t = flux.partition(" - ")
            e["artiste"], e["titre"] = (a, t) if t else (e["titre"], flux)
        art = champ(meta, "albumArtURI")
        if art:
            e["pochette"] = art if art.startswith("http") else "http://%s:1400%s" % (ip, art)
        e["pos"], e["duree"] = secondes(champ(pi, "RelTime")), secondes(champ(pi, "TrackDuration"))
        uri = (champ(pi, "TrackURI") or "").lower()       # d'où vient le son : sert à l'écran « En écoute »
        e["source"] = ("airplay" if "airplay" in uri else "tv" if "htastream" in uri else "spotify" if "spotify" in uri else
                       "radio" if ("sonosapi-stream" in uri or "mp3radio" in uri or "x-sonosapi-hls" in uri) else "")
        if e["source"] == "radio":
            # certains services radio donnent un numéro interne (« 770023 ») au lieu d'un titre : on prend le nom de la station
            def numero(x):
                return bool(re.match(r"^[\s\d_.:/-]*$", x or ""))
            if numero(e["titre"]) or numero(e["artiste"]):
                nom = nom_station(ip, uri)
                if numero(e["titre"]):
                    e["titre"] = nom or "Radio"
                if numero(e["artiste"]) or e["artiste"] == e["titre"]:
                    e["artiste"] = ""
        if e["source"] == "radio" and flux and " - " in flux:       # radio : pochette de la chanson en cours
            pc = pochette_chanson(e["artiste"], e["titre"])
            if pc:
                e["logo_radio"], e["pochette"] = e["pochette"], pc
        e["volume"] = int(champ(soap(ip, GRC, "GetGroupVolume", {"InstanceID": 0}), "CurrentVolume") or 0)
        if APPLETV:
            atv_position(e)
    except Exception as ex:
        e["erreur"] = repr(ex)
        topo["t"] = 0                            # topologie à revoir
    return e


def commande(g, a):
    ip = g["ip"]
    if a in ("play", "pause", "next", "prev"):
        action = {"play": "Play", "pause": "Pause", "next": "Next", "prev": "Previous"}[a]
        args = {"InstanceID": 0}
        if a == "play":
            args["Speed"] = 1
        soap(ip, AV, action, args)
    elif a in ("volup", "voldown"):
        soap(ip, GRC, "SnapshotGroupVolume", {"InstanceID": 0})
        soap(ip, GRC, "SetRelativeGroupVolume",
             {"InstanceID": 0, "Adjustment": SONOS_PAS_VOLUME if a == "volup" else -SONOS_PAS_VOLUME})
    else:
        raise ValueError("action inconnue")
    time.sleep(0.35)


# ---------- 4. Delta Dore (box Tydom, connexion locale) ----------
# Variables : TYDOM_HOTE (adresse IP de la box), TYDOM_MAC (12 caractères, sur l'étiquette de la box)
# et soit TYDOM_MDP (mot de passe de la box), soit DELTADORE_EMAIL + DELTADORE_MDP (compte de l'appli Tydom,
# utilisé une seule fois pour récupérer le mot de passe de la box, ensuite gardé dans /config/tydom.json).
TYDOM_HOTE = os.environ.get("TYDOM_HOTE", "")
TYDOM_PORT = int(os.environ.get("TYDOM_PORT", "443"))
TYDOM_MAC = os.environ.get("TYDOM_MAC", "").replace(":", "").replace("-", "").upper()
TYDOM_RESEAU = os.environ.get("TYDOM_RESEAU", "")         # sinon SONOS_RESEAU ; sert à trouver la box si TYDOM_HOTE est vide
TYDOM = bool(TYDOM_MAC)
TYDOM_ACCUEIL = [x.strip() for x in os.environ.get("TYDOM_ACCUEIL", "").split(",") if x.strip()]   # lumières de l'écran principal
TYDOM_CONF = "/config/tydom.json"
DD_AUTH = ("https://deltadoreadb2ciot.b2clogin.com/deltadoreadb2ciot.onmicrosoft.com/v2.0/"
           ".well-known/openid-configuration?p=B2C_1_AccountProviderROPC_SignIn")
DD_CLIENT = "8782839f-3264-472a-ab87-4d4e23524da4"
DD_SCOPE = "openid profile offline_access " + " ".join("https://deltadoreadb2ciot.onmicrosoft.com/iotapi/" + x for x in (
    "video_config", "video_allowed", "sites_management_allowed", "sites_management_gateway_credentials",
    "sites_management_camera_credentials", "comptage_europe_collect_reader", "comptage_europe_site_config_contributor",
    "pilotage_allowed", "consent_mgt_contributor", "b2caccountprovider_manage_account", "b2caccountprovider_allow_view_account",
    "tydom_backend_allowed", "websocket_remote_access", "orkestrator_device", "orkestrator_view", "orkestrator_space",
    "orkestrator_connector", "orkestrator_endpoint", "rule_management_allowed", "collect_read_datas"))


def post_multipart(url, champs):
    """Envoi « multipart/form-data », comme l'appli Tydom."""
    borne = "----ecran" + os.urandom(8).hex()
    corps = b"".join(("--%s\r\nContent-Disposition: form-data; name=\"%s\"\r\n\r\n" % (borne, k)).encode() + v.encode("utf-8") + b"\r\n"
                     for k, v in champs.items()) + ("--%s--\r\n" % borne).encode()
    req = urllib.request.Request(url, data=corps, method="POST", headers={"Content-Type": "multipart/form-data; boundary=" + borne})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        try:
            err = json.loads(e.read().decode("utf-8", "replace"))
            detail = "%s — %s" % (err.get("error", ""), (err.get("error_description") or "").split("\r\n")[0][:160])
        except Exception:
            detail = "HTTP %d" % e.code
        raise RuntimeError("connexion au compte Delta Dore refusée : " + detail)
DD_SITES = "https://prod.iotdeltadore.com/sitesmanagement/api/v1/sites?gateway_mac="


def mdp_tydom():
    try:
        with open(TYDOM_CONF) as f:
            return json.load(f)["mdp"]
    except Exception:
        pass
    if os.environ.get("TYDOM_MDP"):
        return os.environ["TYDOM_MDP"]
    email, mdp = os.environ.get("DELTADORE_EMAIL"), os.environ.get("DELTADORE_MDP")
    if not (email and mdp):
        raise RuntimeError("mot de passe de la box Tydom absent (TYDOM_MDP ou DELTADORE_EMAIL/DELTADORE_MDP)")
    with urllib.request.urlopen(DD_AUTH, timeout=30) as r:
        jeton_url = json.load(r)["token_endpoint"]
    t = post_multipart(jeton_url, {"username": email, "password": mdp, "grant_type": "password",
                                   "client_id": DD_CLIENT, "scope": DD_SCOPE})
    sites = get(DD_SITES + TYDOM_MAC, t["access_token"]).get("sites", [])
    for site in sites:
        gw = site.get("gateway") or {}
        if gw.get("mac", "").upper() == TYDOM_MAC and gw.get("password"):
            tmp = TYDOM_CONF + ".tmp"
            with open(tmp, "w") as f:
                json.dump({"mdp": gw["password"]}, f)
            os.chmod(tmp, 0o600)
            os.replace(tmp, TYDOM_CONF)
            log("Delta Dore : mot de passe de la box récupéré et gardé")
            return gw["password"]
    raise RuntimeError("box Tydom %s introuvable sur le compte Delta Dore" % TYDOM_MAC)


class WS:
    """Client websocket minimal (sans dépendance) avec authentification digest, comme l'appli Tydom."""

    def __init__(self, hote, port, chemin, utilisateur, mdp, distant=False):
        ctx = ssl.create_default_context()
        ctx.options |= getattr(ssl, "OP_LEGACY_SERVER_CONNECT", 0x4)
        if not distant:                           # la box utilise un certificat auto-signé et un vieux TLS
            ctx.check_hostname = False
            ctx.verify_mode = ssl.CERT_NONE
            try:
                ctx.minimum_version = ssl.TLSVersion.TLSv1
                ctx.set_ciphers("DEFAULT:@SECLEVEL=0")
            except (ssl.SSLError, ValueError, AttributeError):
                pass
        self.prefixe = b"\x02" if distant else b""
        self.ctx, self.hote, self.port, self.chemin = ctx, hote, port, chemin
        # 1) demande sans authentification pour obtenir le « nonce »
        s = self._ouvrir()
        s.sendall(("GET %s HTTP/1.1\r\nHost: %s:%d\r\nAccept: */*\r\n\r\n" % (chemin, hote, port)).encode())
        tete = self._lire_tete(s)
        s.close()
        m = re.search(r'nonce="([^"]+)"', tete)
        if not m:
            raise RuntimeError("la box n'a pas proposé d'authentification")
        royaume = (re.search(r'realm="([^"]+)"', tete) or [None, "protected area"])[1]
        ha1 = hashlib.md5(("%s:%s:%s" % (utilisateur, royaume, mdp)).encode()).hexdigest()
        ha2 = hashlib.md5(("GET:%s" % chemin).encode()).hexdigest()
        cnonce = os.urandom(8).hex()
        rep = hashlib.md5(("%s:%s:00000001:%s:auth:%s" % (ha1, m.group(1), cnonce, ha2)).encode()).hexdigest()
        auth = ('Digest username="%s", realm="%s", nonce="%s", uri="%s", response="%s", qop=auth, nc=00000001, cnonce="%s"'
                % (utilisateur, royaume, m.group(1), chemin, rep, cnonce))
        # 2) ouverture du websocket
        cle = base64.b64encode(os.urandom(16)).decode()
        s = self._ouvrir()
        s.sendall(("GET %s HTTP/1.1\r\nHost: %s:%d\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
                   "Sec-WebSocket-Key: %s\r\nSec-WebSocket-Version: 13\r\nAuthorization: %s\r\n\r\n"
                   % (chemin, hote, port, cle, auth)).encode())
        tete = self._lire_tete(s)
        if " 101 " not in tete.split("\r\n")[0]:
            s.close()
            raise PermissionError("connexion refusée par la box : " + tete.split("\r\n")[0])
        self.s, self.verrou = s, threading.Lock()

    def _ouvrir(self):
        brut = socket.create_connection((self.hote, self.port), timeout=40)
        return self.ctx.wrap_socket(brut, server_hostname=self.hote)

    @staticmethod
    def _lire_tete(s):
        d = b""
        while b"\r\n\r\n" not in d:
            b = s.recv(4096)
            if not b:
                break
            d += b
        return d.decode("latin-1")

    def envoyer(self, donnees):
        donnees = self.prefixe + donnees
        n = len(donnees)
        tete = bytes([0x82]) + (bytes([0x80 | n]) if n < 126 else
                                bytes([0x80 | 126]) + struct.pack(">H", n) if n < 65536 else
                                bytes([0x80 | 127]) + struct.pack(">Q", n))
        masque = os.urandom(4)
        corps = bytes(b ^ masque[i % 4] for i, b in enumerate(donnees))
        with self.verrou:
            self.s.sendall(tete + masque + corps)

    def _exact(self, n):
        d = b""
        while len(d) < n:
            b = self.s.recv(n - len(d))
            if not b:
                raise ConnectionError("box Tydom déconnectée")
            d += b
        return d

    def recevoir(self):
        """Renvoie un message complet (bytes) ; répond aux pings."""
        morceaux = b""
        while True:
            a, b = self._exact(2)
            n = b & 0x7F
            if n == 126:
                n = struct.unpack(">H", self._exact(2))[0]
            elif n == 127:
                n = struct.unpack(">Q", self._exact(8))[0]
            masque = self._exact(4) if b & 0x80 else None
            d = self._exact(n)
            if masque:
                d = bytes(x ^ masque[i % 4] for i, x in enumerate(d))
            op = a & 0x0F
            if op == 0x9:                       # ping → pong
                with self.verrou:
                    self.s.sendall(bytes([0x8A, 0x80 | len(d)]) + b"\0\0\0\0" + d)
                continue
            if op == 0x8:
                raise ConnectionError("box Tydom : fermeture")
            if op == 0xA:
                continue
            morceaux += d
            if a & 0x80:
                return morceaux.lstrip(b"\x02")

    def ping(self):
        with self.verrou:
            self.s.sendall(bytes([0x89, 0x80]) + os.urandom(4))

    def fermer(self):
        try:
            self.s.close()
        except Exception:
            pass


def requete_tydom(methode, uri, corps=None):
    b = json.dumps(corps) if corps is not None else ""
    return ("%s %s HTTP/1.1\r\nContent-Length: %d\r\nContent-Type: application/json; charset=UTF-8\r\n"
            "Transac-Id: %d\r\n\r\n%s" % (methode, uri, len(b), int(time.time() * 1000), b)).encode("ascii")


def lire_reponse(brut):
    """Message HTTP de la box → (uri d'origine, objet JSON ou None)."""
    tete, _, corps = brut.partition(b"\r\n\r\n")
    lignes = tete.decode("latin-1").split("\r\n")
    entetes = {l.split(":", 1)[0].strip().lower(): l.split(":", 1)[1].strip() for l in lignes[1:] if ":" in l}
    uri = entetes.get("uri-origin") or (lignes[0].split(" ")[1] if not lignes[0].startswith("HTTP") else "")
    if "chunked" in entetes.get("transfer-encoding", "").lower():
        res, i = b"", 0
        while True:
            j = corps.find(b"\r\n", i)
            if j < 0:
                break
            try:
                t = int(corps[i:j].split(b";")[0], 16)
            except ValueError:
                break
            if t == 0:
                break
            res += corps[j + 2:j + 2 + t]
            i = j + 2 + t + 2
        corps = res
    try:
        return uri, json.loads(corps.decode("utf-8")) if corps.strip() else None
    except Exception:
        return uri, None


TYPES = {"light": "lumiere", "shutter": "volet", "awning": "volet", "window": "volet", "belmonte": "volet",
         "klineShutter": "volet", "plug": "prise", "gate": "portail", "garage_door": "portail"}


def est_tydom(ip):
    """Vrai si l'appareil répond comme une box Tydom (demande d'authentification sur /mediation/client)."""
    try:
        ctx = ssl.create_default_context()
        ctx.check_hostname, ctx.verify_mode = False, ssl.CERT_NONE
        ctx.options |= getattr(ssl, "OP_LEGACY_SERVER_CONNECT", 0x4)
        try:
            ctx.minimum_version = ssl.TLSVersion.TLSv1
            ctx.set_ciphers("DEFAULT:@SECLEVEL=0")
        except (ssl.SSLError, ValueError, AttributeError):
            pass
        with socket.create_connection((ip, TYDOM_PORT), timeout=15) as brut:
            with ctx.wrap_socket(brut, server_hostname=ip) as s:
                s.settimeout(20)
                s.sendall(("GET /mediation/client?mac=%s&appli=1 HTTP/1.1\r\nHost: %s\r\n\r\n" % (TYDOM_MAC, ip)).encode())
                tete = s.recv(2048).decode("latin-1")
        diag[ip] = tete.split("\r\n")[0][:60] + (" [Digest]" if "Digest" in tete else "")
        return ip if (" 401" in tete.split("\r\n")[0] and "Digest" in tete) else None
    except Exception as e:
        diag[ip] = type(e).__name__
        return None


diag = {}


def trouver_tydom():
    reseau = TYDOM_RESEAU or SONOS_RESEAU
    if not reseau:
        return None
    cand = adresses_reseau(reseau)
    log("Delta Dore : recherche de la box sur %d adresses…" % len(cand))
    with ThreadPoolExecutor(64) as ex:
        ouverts = [i for i in ex.map(lambda ip: ip if port_ouvert_n(ip, TYDOM_PORT) else None, cand) if i]
    for ip in ouverts:
        if est_tydom(ip):
            log("Delta Dore : box trouvée à l'adresse", ip)
            return ip
    log("Delta Dore : pas de box Tydom sur le réseau local (%s)" % ", ".join("%s → %s" % (k, v) for k, v in diag.items()))
    return None


def port_ouvert_n(ip, port):
    try:
        with socket.create_connection((ip, port), timeout=0.6):
            return True
    except OSError:
        return False



# ---------- 3 bis. Apple TV : position exacte de la lecture (pyatv) ----------
# En AirPlay, Sonos connaît la durée mais pas la position. L'Apple TV, elle, sait où on en est :
# une fois jumelée (code affiché sur la télé, à taper sur http://<NAS>:8099/appletv), le relais lui demande
# la position toutes les 2 s et la donne à l'écran. Les identifiants du jumelage sont gardés dans /config
# (jamais dans /web) : ils survivent à une recréation du conteneur.
APPLETV = os.environ.get("APPLETV", "1") != "0"
APPLETV_HOTE = os.environ.get("APPLETV_HOTE", "")
FICHIER_ATV_ANCIEN = os.path.join(os.path.expanduser("~"), ".ecran-maison", "appletv.json")   # perdu si le conteneur est recréé
FICHIER_ATV = os.path.join(os.path.dirname(CONF), "appletv.json") if os.path.isdir(os.path.dirname(CONF)) else FICHIER_ATV_ANCIEN
atv = {"pyatv": False, "connecte": False, "nom": "", "lecture": None, "maj": 0, "erreur": "", "trouves": [], "appairage": None}
atv_boucle = None


def preparer_pyatv():
    # srptools 2.0 a changé sa façon d'être appelé et casse le jumelage de pyatv : on garde la 1.x
    import subprocess, sys
    from importlib import metadata
    def version(nom):
        try:
            return metadata.version(nom)
        except Exception:
            return None
    paquets = []
    if not version("pyatv"):
        paquets.append("pyatv")
    if not version("srptools") or version("srptools").startswith("2"):
        paquets.append("srptools<2")
    if paquets:
        log("Apple TV : installation de", ", ".join(paquets), "…")
        r = subprocess.run([sys.executable, "-m", "pip", "install", "-q", "--disable-pip-version-check"] + paquets,
                           capture_output=True, text=True)
        if r.returncode != 0:
            log("Apple TV : installation impossible", r.stderr[-300:])
            return False
    try:
        import pyatv  # noqa: F401
        return True
    except ImportError as e:
        log("Apple TV : pyatv inutilisable", repr(e))
        return False


def atv_identifiants():
    for chemin in (FICHIER_ATV, FICHIER_ATV_ANCIEN):
        try:
            with open(chemin) as f:
                d = json.load(f)
        except Exception:
            continue
        if chemin != FICHIER_ATV:          # ancien emplacement : on le met à l'abri
            try:
                atv_sauver(d)
            except OSError as e:
                log("Apple TV : jumelage non déplacé", repr(e))
        return d
    return None


def atv_sauver(d):
    os.makedirs(os.path.dirname(FICHIER_ATV), exist_ok=True)
    with open(FICHIER_ATV, "w") as f:
        json.dump(d, f)
    os.chmod(FICHIER_ATV, 0o600)


def atv_hotes():
    """Adresses à interroger : APPLETV_HOTE, sinon les appareils AirPlay (port 7000) du réseau qui ne sont pas des Sonos."""
    if APPLETV_HOTE:
        return [APPLETV_HOTE]
    reseau = SONOS_RESEAU or (".".join(connues[0].split(".")[:3]) if connues else "")
    cand = [ip for ip in adresses_reseau(reseau) if ip not in connues]
    with ThreadPoolExecutor(128) as ex:
        return [ip for ip, ok in zip(cand, ex.map(lambda i: port_ouvert_n(i, 7000), cand)) if ok]


async def atv_chercher(hotes=None):
    import pyatv
    from pyatv.const import OperatingSystem
    hotes = hotes or await asyncio.get_event_loop().run_in_executor(None, atv_hotes)
    if not hotes:
        return []
    confs = await pyatv.scan(asyncio.get_event_loop(), hosts=hotes, timeout=5)
    return [c for c in confs if c.device_info.operating_system == OperatingSystem.TvOS]


async def atv_debut_jumelage(ident):
    import pyatv
    from pyatv.const import Protocol
    confs = [c for c in atv["trouves"] if c.identifier == ident] or [c for c in await atv_chercher() if c.identifier == ident]
    if not confs:
        raise RuntimeError("Apple TV introuvable")
    if atv["appairage"]:
        try:
            await atv["appairage"][0].close()
        except Exception:
            pass
    h = await pyatv.pair(confs[0], Protocol.AirPlay, asyncio.get_event_loop())
    await h.begin()
    atv["appairage"] = (h, confs[0])


async def atv_fin_jumelage(code):
    if not atv["appairage"]:
        raise RuntimeError("aucun jumelage en cours : touchez d'abord « Jumeler »")
    h, conf = atv["appairage"]
    h.pin(int(code))
    await h.finish()
    ok = h.has_paired
    if ok:
        atv_sauver({"id": conf.identifier, "hote": str(conf.address), "nom": conf.name, "airplay": h.service.credentials})
    await h.close()
    atv["appairage"] = None
    return ok


async def atv_suivre():
    import pyatv
    from pyatv.const import Protocol, DeviceState
    boucle = asyncio.get_event_loop()
    while True:
        ident = atv_identifiants()
        if not ident:
            atv["connecte"] = False
            await asyncio.sleep(10)
            continue
        appareil = None
        try:
            confs = await pyatv.scan(boucle, hosts=[ident["hote"]], timeout=5)
            confs = [c for c in confs if c.identifier == ident["id"]]
            if not confs:                                    # l'adresse a changé : on la cherche sur le réseau
                confs = [c for c in await atv_chercher() if c.identifier == ident["id"]]
                if confs:
                    ident["hote"] = str(confs[0].address)
                    atv_sauver(ident)
            if not confs:
                raise RuntimeError("Apple TV injoignable")
            confs[0].set_credentials(Protocol.AirPlay, ident["airplay"])
            appareil = await pyatv.connect(confs[0], boucle)
            atv["connecte"], atv["nom"], atv["erreur"] = True, ident.get("nom", ""), ""
            log("Apple TV connectée :", atv["nom"])
            while True:
                p = await appareil.metadata.playing()
                etat = {DeviceState.Playing: "lecture", DeviceState.Paused: "pause"}.get(p.device_state, "")
                try:
                    appli = (appareil.metadata.app.name or "") if appareil.metadata.app else ""
                except Exception:
                    appli = ""
                atv["lecture"] = {"etat": etat, "titre": p.title or "", "serie": p.series_name or "",
                                  "pos": p.position or 0, "duree": p.total_time or 0, "appli": appli}
                atv["maj"] = time.time()
                cle_aff = hashlib.md5(((p.title or "") + "|" + (p.series_name or "")).encode("utf-8")).hexdigest()[:10]
                if not p.title:                              # sans titre, on redemande l'affiche toutes les minutes (pas de piste pour savoir si c'est un autre programme)
                    cle_aff = hashlib.md5(("|" + str(int(time.time() // 60))).encode("utf-8")).hexdigest()[:10]
                nouvelle = atv.get("affiche_cle") != cle_aff
                if nouvelle or (not atv.get("affiche") and time.time() - atv.get("affiche_essai", 0) > 30):
                    # nouvelle vidéo, ou affiche pas encore reçue : on (re)demande l'affiche, toutes les 30 s au plus
                    if nouvelle:
                        atv["affiche_cle"] = cle_aff
                        if p.title:                          # sans titre, on garde l'ancienne image jusqu'à la nouvelle (pas de clignotement)
                            atv["affiche"] = None
                    atv["affiche_essai"] = time.time()
                    try:
                        a = await appareil.metadata.artwork(width=800, height=None)
                        if a and a.bytes:
                            atv["affiche"] = (a.bytes, a.mimetype or "image/jpeg")
                    except Exception as e:
                        if nouvelle:
                            log("Apple TV : affiche indisponible", repr(e)[:120])
                await asyncio.sleep(2)
        except Exception as e:
            atv["connecte"], atv["erreur"] = False, repr(e)[:200]
            log("Apple TV :", atv["erreur"])
        finally:
            if appareil:
                try:
                    appareil.close()
                except Exception:
                    pass
        await asyncio.sleep(20)


def demarrer_appletv():
    global atv_boucle
    if not preparer_pyatv():
        return
    atv["pyatv"] = True
    atv_boucle = asyncio.new_event_loop()
    asyncio.set_event_loop(atv_boucle)
    atv_boucle.run_until_complete(atv_suivre())


def atv_executer(coro, delai=40):
    if not atv_boucle:
        raise RuntimeError("Apple TV pas encore prête (installation en cours ?)")
    return asyncio.run_coroutine_threadsafe(coro, atv_boucle).result(delai)


def atv_position(e):
    """Complète l'état d'un groupe Sonos en AirPlay avec la position donnée par l'Apple TV."""
    l = atv["lecture"]
    if not l or time.time() - atv["maj"] > 15 or not l["etat"]:
        return
    # son de l'Apple TV arrivant sur Sonos par l'entrée TV (Netflix…) : Sonos le signale « tv », sans titre.
    # Si l'Apple TV joue réellement et que Sonos aussi, on le traite comme de l'AirPlay
    if e.get("source") == "tv" and l["etat"] == "lecture" and e.get("etat") == "PLAYING":
        e["source"] = "airplay"
    if e.get("source") != "airplay":
        return
    e["appli"] = l.get("appli") or ""          # nom de l'appli (YouTube, Netflix…) : la page peut y associer une image personnelle
    if l["titre"] and atv.get("affiche") and atv.get("affiche_cle"):
        # l'affiche de l'Apple TV n'est utilisée que si l'appli donne un titre : sans titre (Netflix…),
        # l'Apple TV peut renvoyer l'image d'une autre appli, on préfère la vignette maison
        e["pochette_atv"] = "/appletv/affiche?k=" + atv["affiche_cle"]
    # en AirPlay, Sonos garde souvent le titre (et l'image) de la vidéo précédente : quand l'Apple TV annonce ce qu'elle lit, on la croit
    if l["titre"] and l["titre"] != e.get("titre"):
        e["titre"], e["artiste"], e["album"] = l["titre"], l.get("serie") or "", ""
    elif not l["titre"]:
        # appli qui ne dit pas ce qu'elle lit (Netflix…) : plutôt « Netflix » que le titre périmé de Sonos
        e["titre"], e["artiste"], e["album"], e["pochette"] = l.get("appli") or "Apple TV", "sur l'Apple TV", "", ""
        e["sans_temps"], e["pos"], e["duree"] = True, 0, 0
    if l["etat"] == "lecture":
        e["etat"] = "PLAYING"
    elif l["etat"] == "pause":
        e["etat"] = "PAUSED_PLAYBACK"
    if not l["titre"]:
        return
    meme_titre = l["titre"] and (l["titre"].lower() in (e["titre"] or "").lower() or (e["titre"] or "").lower() in l["titre"].lower())
    if not l["duree"]:
        # certaines applis (TF1+, M6+…) ne donnent ni durée ni position fiables, et Sonos garde la durée de la vidéo précédente :
        # mieux vaut ne rien afficher que des temps faux
        if meme_titre:
            e["pos"], e["duree"], e["sans_temps"] = 0, 0, True
        return
    meme = meme_titre or (not e["duree"]) or abs(l["duree"] - e["duree"]) <= max(5, 0.03 * l["duree"])
    if meme:
        e["pos"], e["duree"], e["pos_exacte"] = int(l["pos"]), int(l["duree"]), True
        if atv.get("affiche"):
            e["pochette_atv"] = "/appletv/affiche?k=" + atv["affiche_cle"]


def page_appletv(message=""):
    ident = atv_identifiants()
    l = atv["lecture"] or {}
    h = ['<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">',
         '<title>Apple TV · écran maison</title><style>body{font:17px -apple-system,Roboto,sans-serif;background:#0f1730;color:#fff;margin:0;padding:24px;max-width:560px}',
         'a.b,button{display:inline-block;background:#fff;color:#0f1730;border:0;border-radius:12px;padding:12px 18px;font:600 17px sans-serif;text-decoration:none;margin:6px 0}',
         'input{font:600 28px monospace;width:7em;padding:8px;border-radius:10px;border:0;text-align:center;letter-spacing:.2em}.m{background:#2a3b6b;padding:12px;border-radius:10px}',
         'small{opacity:.65}</style><h1>Apple TV</h1>']
    if message:
        h.append('<p class="m">%s</p>' % html.escape(message))
    if not atv["pyatv"]:
        h.append("<p>Préparation en cours (installation de pyatv)… Rechargez dans une minute.</p>")
    elif ident:
        h.append("<p>Jumelée avec <b>%s</b> · %s</p>" % (html.escape(ident.get("nom", "")), "connectée" if atv["connecte"] else "connexion en cours… " + html.escape(atv["erreur"])))
        if l.get("etat"):
            h.append("<p>En %s : <b>%s</b> %s · %d min / %d min</p>" % ("lecture" if l["etat"] == "lecture" else "pause", html.escape(l["titre"]),
                     html.escape(l["serie"]), l["pos"] // 60, l["duree"] // 60))
        h.append('<p><a class="b" href="/appletv/chercher">Jumeler une autre Apple TV</a></p>')
    else:
        h.append('<p>Aucune Apple TV jumelée.</p><p><a class="b" href="/appletv/chercher">Chercher les Apple TV</a></p>')
    if atv["appairage"]:
        h.append('<form action="/appletv/code"><p>Tapez le code affiché sur la télévision :</p><input name="code" inputmode="numeric" autocomplete="off" autofocus> '
                 '<button>Valider</button></form>')
    if atv["trouves"] and not atv["appairage"]:
        h.append("<p>Apple TV trouvées :</p>")
        for c in atv["trouves"]:
            h.append('<p><a class="b" href="/appletv/jumeler?id=%s">Jumeler « %s »</a> <small>%s</small></p>' % (
                urllib.parse.quote(c.identifier), html.escape(c.name), html.escape(str(c.address))))
    return "".join(h)


class Tydom:
    def __init__(self):
        self.ws, self.equip, self.verrou, self.pret = None, {}, threading.Lock(), False

    def boucle(self):
        attente = 10
        hote = TYDOM_HOTE
        while True:
            try:
                distant = False
                if not hote:
                    hote = trouver_tydom()
                if not hote or hote == "mediation.tydom.com":
                    hote, distant = "mediation.tydom.com", True
                    log("Delta Dore : connexion par le serveur Delta Dore")
                self.ws = WS(hote, 443 if distant else TYDOM_PORT, "/mediation/client?mac=%s&appli=1" % TYDOM_MAC, TYDOM_MAC, mdp_tydom(), distant)
                log("Delta Dore : connecté à la box" + (" (via le serveur Delta Dore)" if distant else " (" + hote + ")"))
                attente = 10
                for m, u in (("GET", "/ping"), ("GET", "/configs/file"), ("POST", "/refresh/all"), ("GET", "/devices/data")):
                    self.ws.envoyer(requete_tydom(m, u))
                dernier = dernier_ping = time.time()
                self.ws.s.settimeout(10 if distant else 30)
                while True:
                    try:
                        self.traiter(self.ws.recevoir())
                    except socket.timeout:
                        pass
                    if distant and time.time() - dernier_ping > 15:      # le serveur coupe les liaisons muettes
                        self.ws.ping()
                        dernier_ping = time.time()
                    if time.time() - dernier > 60:          # garder la liaison et rafraîchir les états
                        self.ws.envoyer(requete_tydom("GET", "/ping"))
                        self.ws.envoyer(requete_tydom("GET", "/devices/data"))
                        dernier = time.time()
            except PermissionError as e:
                log("Delta Dore :", e, "— vérifiez TYDOM_MAC et le mot de passe")
                try:
                    os.remove(TYDOM_CONF)                  # le mot de passe sera redemandé au compte
                except OSError:
                    pass
                attente = 600
            except Exception as e:
                log("Delta Dore : liaison perdue", repr(e))
                if "compte Delta Dore refusée" in str(e):
                    attente = 6 * 3600        # identifiants refusés : ne pas insister (éviter un blocage du compte)
                if not TYDOM_HOTE:
                    hote = None                      # l'adresse a pu changer : on cherchera de nouveau
            self.pret = False
            if self.ws:
                self.ws.fermer()
            time.sleep(attente)
            attente = min(attente * 2, 600) if attente < 600 else 600

    def traiter(self, brut):
        uri, d = lire_reponse(brut)
        if d is None:
            return
        with self.verrou:
            if uri.startswith("/configs/file") and isinstance(d, dict):
                for e in d.get("endpoints", []):
                    cle = "%s_%s" % (e.get("id_device"), e.get("id_endpoint"))
                    usage = e.get("last_usage") or e.get("first_usage") or ""
                    x = self.equip.setdefault(cle, {"id": cle})
                    x.update({"dev": e.get("id_device"), "ep": e.get("id_endpoint"), "nom": e.get("name") or cle,
                              "usage": usage, "type": TYPES.get(usage, "autre")})
                self.pret = True
                log("Delta Dore :", ", ".join("%s (%s)" % (x["nom"], x["type"]) for x in self.equip.values()
                                             if x.get("type") != "autre") or "aucun équipement")
            elif uri.startswith("/devices/data") or uri.startswith("/devices/") and "/data" in uri:
                for dev in d if isinstance(d, list) else [d]:
                    if not isinstance(dev, dict):
                        continue
                    for ep in dev.get("endpoints", []):
                        cle = "%s_%s" % (dev.get("id"), ep.get("id"))
                        x = self.equip.setdefault(cle, {"id": cle, "dev": dev.get("id"), "ep": ep.get("id"),
                                                        "nom": cle, "type": "autre"})
                        for v in ep.get("data") or []:
                            if v.get("validity", "upToDate") != "expired" and v.get("name"):
                                x.setdefault("valeurs", {})[v["name"]] = v.get("value")

    def liste(self):
        res = []
        with self.verrou:
            for x in self.equip.values():
                if x.get("type") == "autre":
                    continue
                v = x.get("valeurs", {})
                e = {"id": x["id"], "nom": x["nom"], "type": x["type"]}
                if x["type"] in ("lumiere", "prise"):
                    if "level" in v and v["level"] is not None:
                        e["niveau"] = v["level"]
                        e["allume"] = v["level"] > 0
                    elif "plugCmd" in v or "on" in v:
                        e["allume"] = v.get("on") in (True, "ON") or v.get("plugCmd") == "ON"
                elif x["type"] == "volet" and v.get("position") is not None:
                    e["position"] = v["position"]       # 100 = ouvert, 0 = fermé
                res.append(e)
        return sorted(res, key=lambda e: e["nom"])

    def commande(self, ident, action, valeur=None):
        with self.verrou:
            x = self.equip.get(ident)
        if not x or not self.ws or not self.pret:
            raise LookupError("équipement inconnu ou box non connectée")
        v = x.get("valeurs", {})
        if action in ("on", "off", "basculer"):
            allume = (v.get("level") or 0) > 0 or v.get("on") in (True, "ON") or v.get("plugCmd") == "ON"
            on = (not allume) if action == "basculer" else action == "on"
            if x["type"] == "prise" and "level" not in v:
                nom, val = "plugCmd", "ON" if on else "OFF"
            elif "level" in v:
                nom, val = "level", 100 if on else 0
            else:
                nom, val = "levelCmd", "ON" if on else "OFF"
        elif action in ("haut", "bas", "stop"):
            nom, val = "positionCmd", {"haut": "UP", "bas": "DOWN", "stop": "STOP"}[action]
        elif action == "position":
            nom, val = "position", max(0, min(100, int(valeur)))
        elif action == "niveau":
            nom, val = "level", max(0, min(100, int(valeur)))
        else:
            raise ValueError("action inconnue")
        self.ws.envoyer(requete_tydom("PUT", "/devices/%s/endpoints/%s/data" % (x["dev"], x["ep"]),
                                      [{"name": nom, "value": val}]))
        if nom in ("level", "position"):                    # affichage immédiat, confirmé ensuite par la box
            with self.verrou:
                x.setdefault("valeurs", {})[nom] = val
        threading.Timer(1.5, lambda: self.ws and self.ws.envoyer(requete_tydom("GET", "/devices/data"))).start()


tydom = Tydom() if TYDOM else None


class ApiSonos(BaseHTTPRequestHandler):
    def repondre(self, code, obj):
        b = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def do_GET(self):
        u = urllib.parse.urlparse(self.path)
        q = dict(urllib.parse.parse_qsl(u.query))
        try:
            if u.path == "/maison":
                if not tydom:
                    return self.repondre(404, {"erreur": "Delta Dore non configuré"})
                self.repondre(200, {"connecte": tydom.pret, "equipements": tydom.liste(), "accueil": TYDOM_ACCUEIL})
            elif u.path == "/maison/cmd":
                if not tydom:
                    return self.repondre(404, {"erreur": "Delta Dore non configuré"})
                tydom.commande(q.get("id"), q.get("a", ""), q.get("v"))
                self.repondre(200, {"ok": True, "equipements": tydom.liste()})
            elif u.path.startswith("/appletv"):
                return self.appletv(u.path, q)
            elif u.path == "/sonos":
                self.repondre(200, {"groupes": [etat_groupe(g) for g in topologie()]})
            elif u.path == "/sonos/cmd":
                g = next((x for x in topologie() if x["id"] == q.get("id")), None)
                if not g:
                    return self.repondre(404, {"erreur": "groupe introuvable"})
                commande(g, q.get("a", ""))
                self.repondre(200, etat_groupe(g))
            else:
                self.repondre(404, {"erreur": "inconnu"})
        except Exception as ex:
            self.repondre(500, {"erreur": repr(ex)})

    def appletv(self, chemin, q):
        msg = ""
        try:
            if chemin == "/appletv/affiche":
                a = atv.get("affiche")
                if not a:
                    return self.repondre(404, {"erreur": "pas d'affiche"})
                self.send_response(200)
                self.send_header("Content-Type", a[1])
                self.send_header("Access-Control-Allow-Origin", "*")
                self.send_header("Cache-Control", "max-age=86400")
                self.send_header("Content-Length", str(len(a[0])))
                self.end_headers()
                self.wfile.write(a[0])
                return
            if chemin == "/appletv/etat":
                l = dict(atv["lecture"] or {})
                return self.repondre(200, {"jumelee": bool(atv_identifiants()), "connectee": atv["connecte"], "nom": atv["nom"],
                                           "lecture": l, "il_y_a": round(time.time() - atv["maj"]) if atv["maj"] else None, "erreur": atv["erreur"]})
            if chemin == "/appletv/chercher":
                atv["trouves"] = atv_executer(atv_chercher(), 60)
                msg = "%d Apple TV trouvée(s)." % len(atv["trouves"]) if atv["trouves"] else "Aucune Apple TV trouvée sur le réseau (allumée ?)."
            elif chemin == "/appletv/jumeler":
                atv_executer(atv_debut_jumelage(q.get("id", "")))
                msg = "Un code s'affiche sur la télévision."
            elif chemin == "/appletv/code":
                ok = atv_executer(atv_fin_jumelage(re.sub(r"\D", "", q.get("code", ""))))
                atv["trouves"] = []
                msg = "Jumelage réussi ! L'écran connaît maintenant la position exacte de la lecture." if ok else "Le jumelage a échoué : recommencez."
        except Exception as ex:
            msg = "Erreur : " + repr(ex)[:200]
        b = page_appletv(msg).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def log_message(self, *a):
        pass


def demarrer_sonos():
    srv = ThreadingHTTPServer(("0.0.0.0", SONOS_PORT_API), ApiSonos)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    g = topologie() if SONOS else []
    log("API Sonos sur le port %d — %s" % (SONOS_PORT_API,
        ", ".join(x["nom"] for x in g) if g else "aucune enceinte trouvée pour l'instant"))


# ---------- Mise à jour du relais lui-même ----------
# Entre 3 h et 5 h, si une nouvelle version de relais.py est publiée, le relais la télécharge, vérifie qu'elle démarre,
# puis se remplace sur place : le conteneur n'est ni recréé ni redémarré, /config et le jumelage restent intacts.
# RELAIS_AUTO=0 pour désactiver.
RELAIS_AUTO = os.environ.get("RELAIS_AUTO", "1") != "0"
RELAIS_COPIE = "/config/relais_auto.py"
DEMARRE = time.monotonic()


def empreinte_relais():
    if os.environ.get("RELAIS_EMPREINTE"):
        return os.environ["RELAIS_EMPREINTE"]
    try:
        with open(__file__, "rb") as f:
            return hashlib.md5(f.read()).hexdigest()
    except (NameError, OSError):
        return ""   # lancé sans fichier : la première version vue sert de référence


relais_actuel = empreinte_relais()


def maj_relais(heure=None):
    global relais_actuel
    heure = datetime.datetime.now().hour if heure is None else heure
    if not RELAIS_AUTO or (relais_actuel and not (3 <= heure < 5 and time.monotonic() - DEMARRE > 3600)):
        return
    try:
        with urllib.request.urlopen(DEPOT + "relais.py?t=%d" % time.time(), timeout=30) as r:
            nouv = r.read()
        e = hashlib.md5(nouv).hexdigest()
        if not relais_actuel:
            relais_actuel = e
        if e == relais_actuel:
            return
        if len(nouv) < 50000 or b"RELAIS_ESSAI" not in nouv or b"def maj_relais" not in nouv:
            return log("Relais : version téléchargée invalide, ignorée")
        import subprocess, sys
        tmp = RELAIS_COPIE + ".tmp"
        with open(tmp, "wb") as f:
            f.write(nouv)
        # essai à blanc : le nouveau programme se charge entièrement puis s'arrête avant de démarrer quoi que ce soit
        r = subprocess.run([sys.executable, tmp], env=dict(os.environ, RELAIS_ESSAI="1"), capture_output=True, timeout=120)
        if r.returncode != 0 or b"ESSAI OK" not in r.stdout:
            return log("Relais : la nouvelle version ne démarre pas, on garde l'actuelle :", r.stderr.decode("utf-8", "replace")[-200:])
        os.replace(tmp, RELAIS_COPIE)
        log("Relais : nouvelle version, relance")
        os.execve(sys.executable, [sys.executable, RELAIS_COPIE], dict(os.environ, RELAIS_EMPREINTE=e))
    except Exception as ex:
        log("Mise à jour du relais :", repr(ex))


if os.environ.get("RELAIS_ESSAI") == "1":
    print("ESSAI OK", flush=True)
    raise SystemExit(0)
log("Relais démarré — Netatmo %s" % ("activé" if NETATMO else "non configuré"))
if TYDOM:
    threading.Thread(target=tydom.boucle, daemon=True).start()
if FOOT_FFF:
    threading.Thread(target=boucle_fff, daemon=True).start()
if APPLETV and SONOS:
    threading.Thread(target=demarrer_appletv, daemon=True).start()
if SONOS or TYDOM:
    try:
        demarrer_sonos()
    except Exception as e:
        log("API Sonos impossible :", repr(e))
while True:
    maj_relais()
    maj_page()
    maj_lutin()
    if ACTUS and actus_a_faire():
        maj_actus()
    if AGENDA_ICS:
        maj_agenda()
    maj_cantine()
    if os.environ.get("CE_JOUR", "1") != "0":
        try:
            maj_jour()
        except Exception as e:
            log("Ce jour-là :", repr(e))
    if WEBCAMS:
        try:
            maj_webcams()
        except Exception as e:
            log("Webcams :", repr(e))
    if NETATMO:
        maj_netatmo()
    time.sleep(INTERVALLE)
