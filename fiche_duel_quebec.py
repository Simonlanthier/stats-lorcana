#!/usr/bin/env python3
"""Fiche de duel : importe les tournois Lorcana du Québec et calcule les stats d'un joueur.

Rien à installer à part Python 3.9 ou plus récent.

  python fiche_duel_quebec.py importer --limite 5          petit test
  python fiche_duel_quebec.py importer --depuis 2026-09-01 import complet depuis une date
  python fiche_duel_quebec.py joueur "TonPseudo"           stats d'un joueur
  python fiche_duel_quebec.py joueur --id 12345            même chose, par identifiant
  python fiche_duel_quebec.py avenir                       prochains Set Championships et LQ

Les données vont dans quebec.db. On peut arrêter l'import (Ctrl+C) et le relancer :
les tournois déjà importés sont sautés, sauf ceux des 3 derniers jours, qui sont relus.
API non officielle : elle peut changer sans avertissement.
"""
import argparse, json, os, re, sqlite3, sys, time
import urllib.error, urllib.parse, urllib.request
import html, xml.etree.ElementTree as ET
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo
from email.utils import parsedate_to_datetime

API = os.environ.get("PLAYHUB_API", "https://api.cloudflare.ravensburgerplay.com/hydraproxy/api/v2")
PAUSE = float(os.environ.get("PLAYHUB_PAUSE", "0.4"))  # secondes entre deux requêtes

# L'API cherche par rayon, pas par province : on couvre le Québec avec des cercles,
# puis on garde seulement les adresses québécoises.
CENTRES = [
    ("Montréal", 45.50, -73.57, 100), ("Gatineau", 45.48, -75.70, 100),
    ("Québec", 46.81, -71.21, 100), ("Mont-Laurier", 46.55, -75.50, 100),
    ("Saguenay", 48.43, -71.07, 120), ("Rimouski", 48.45, -68.52, 120),
    ("Gaspé", 48.83, -64.48, 150), ("Sept-Îles", 50.21, -66.38, 150),
    ("Rouyn-Noranda", 48.24, -79.02, 120), ("Chibougamau", 49.91, -74.37, 150),
    ("Îles-de-la-Madeleine", 47.38, -61.86, 60),
]

SCHEMA = """
CREATE TABLE IF NOT EXISTS tournois(id INTEGER PRIMARY KEY, nom TEXT, date TEXT, magasin TEXT, ville TEXT, format TEXT);
CREATE TABLE IF NOT EXISTS joueurs(id INTEGER PRIMARY KEY, nom TEXT, vu_le TEXT);
CREATE TABLE IF NOT EXISTS classements(tournoi INTEGER, joueur INTEGER, rang INTEGER, PRIMARY KEY(tournoi, joueur));
CREATE TABLE IF NOT EXISTS matchs(id INTEGER PRIMARY KEY, tournoi INTEGER, ronde INTEGER, j1 INTEGER, j2 INTEGER,
  resultat TEXT, gagnant INTEGER, parties_gagnant INTEGER, parties_perdant INTEGER);
CREATE TABLE IF NOT EXISTS exterieur(tournoi INTEGER PRIMARY KEY, date TEXT, joueurs INTEGER, genre TEXT);
CREATE INDEX IF NOT EXISTS i1 ON matchs(j1);
CREATE INDEX IF NOT EXISTS i2 ON matchs(j2);
"""


def get(chemin, params=None):
    url = f"{API}{chemin}" + ("?" + urllib.parse.urlencode(params, doseq=True) if params else "")
    req = urllib.request.Request(url, headers={
        "Accept": "application/json", "User-Agent": "fiche-de-duel/0.1",
        "Referer": "https://tcg.ravensburgerplay.com/"})
    for essai in range(4):
        time.sleep(PAUSE)
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                return json.load(r)
        except urllib.error.HTTPError as e:
            if e.code not in (408, 425, 429, 500, 502, 503, 504) or essai == 3:
                raise
            attente = e.headers.get("Retry-After") or ""
            time.sleep(min(int(attente), 60) if attente.isdigit() else 2 ** (essai + 1))
        except (urllib.error.URLError, TimeoutError):
            if essai == 3:
                raise
            time.sleep(2 ** (essai + 1))


def pages(chemin, params=None):
    page = 1
    while page:
        d = get(chemin, {**(params or {}), "page": page, "page_size": 100})
        yield from d.get("results") or []
        suivante = d.get("next_page_number")
        page = suivante if suivante and suivante > page else None


def au_quebec(ev):
    m = ev.get("store") or {}
    adresse = ev.get("full_address") or m.get("full_address") or ""
    # Le code postal est le signe le plus fiable : G, H et J sont au Québec.
    for texte in (adresse, m.get("zipcode") or ""):
        cp = re.search(r"\b([A-Z])\d[A-Z][ -]?\d[A-Z]\d\b", texte.upper())
        if cp:
            return cp.group(1) in "GHJ"
    if (m.get("state") or "").strip().lower() in ("qc", "quebec", "québec"):
        return True
    return bool(re.search(r",\s*(QC|Qu[ée]bec)\s*(,|$)", adresse, re.I)) and "canada" in adresse.lower() \
        or bool(re.search(r",\s*QC\b", adresse))


EXCLUS = ("escaparium",)  # magasins ignorés : tournois remplis de bots

def exclu(ev):
    nom = ((ev.get("store") or {}).get("name") or "").lower()
    return any(x in nom for x in EXCLUS)


def nom_de(x):
    for bloc in (x.get("user_event_status") or {}, x.get("player") or {}):
        if bloc.get("best_identifier"):
            return bloc["best_identifier"]
    return x.get("player_name") or x.get("username") or x.get("display_name")


def importer_tournoi(db, ev, connus=None):
    """Renvoie (nb de matchs, nb de résultats illisibles). Tout est écrit d'un coup, ou rien.
    Avec connus, garde seulement ces joueurs ; leurs autres adversaires deviennent le joueur 0."""
    det = get(f"/events/{ev['id']}/")
    rondes = [r for ph in det.get("tournament_phases") or [] for r in ph.get("rounds") or []]
    jour = (det.get("start_datetime") or ev.get("start_datetime") or "")[:10]
    noms, matchs, rangs, illisibles = {}, [], {}, 0

    for no, r in enumerate(rondes, 1):
        for m in pages(f"/tournament-rounds/{r['id']}/matches/paginated/"):
            rel = sorted(m.get("player_match_relationships") or [], key=lambda x: x.get("player_order") or 0)
            ids = []
            for x in rel:
                pid = (x.get("player") or {}).get("id")
                if pid is not None:
                    ids.append(pid)
                    noms[pid] = nom_de(x) or noms.get(pid)
            ids = ids or list(m.get("players") or [])
            g = m.get("winning_player")
            if m.get("match_is_bye") or len(ids) == 1:
                res, g = "bye", ids[0] if ids else None
            elif m.get("match_is_intentional_draw") or m.get("match_is_unintentional_draw"):
                res, g = "nulle", None
            elif g is not None and g in ids:
                res = "victoire"
            else:
                res, g, illisibles = "inconnu", None, illisibles + 1
            if ids and m.get("id") is not None:
                matchs.append((m["id"], ev["id"], no, ids[0], ids[1] if len(ids) > 1 else None, res, g,
                               m.get("games_won_by_winner"), m.get("games_won_by_loser")))

    # Rang final : dernière ronde qui a un classement. Les joueurs absents de celle-ci
    # (éliminés avant un top) gardent leur rang précédent, mais toujours derrière les finalistes.
    for r in reversed(rondes):
        deja = len(rangs)
        lignes = list(pages(f"/tournament-rounds/{r['id']}/standings/paginated/"))
        if not lignes:
            try:
                lignes = get(f"/tournament-rounds/{r['id']}/standings/").get("standings") or []
            except urllib.error.HTTPError:
                lignes = []
        for s in lignes:
            pid, rang = (s.get("player") or {}).get("id"), s.get("rank") or s.get("placement")
            if pid is not None:
                noms[pid] = noms.get(pid) or nom_de(s)
                if rang:
                    rangs.setdefault(pid, max(rang, deja + 1))
        if rangs and set(noms) <= set(rangs):
            break

    mag = det.get("store") or ev.get("store") or {}
    if connus is not None:
        ev["total"] = len(set(noms) | set(rangs))
        garde = lambda i: i if i is None or i in connus else 0
        matchs = [(m[0], m[1], m[2], garde(m[3]), garde(m[4]), m[5], garde(m[6]), m[7], m[8])
                  for m in matchs if m[3] in connus or m[4] in connus]
        rangs = {p: r for p, r in rangs.items() if p in connus}
        noms = {p: n for p, n in noms.items() if p in connus}
    with db:
        db.execute("INSERT OR REPLACE INTO tournois VALUES(?,?,?,?,?,?)", (
            ev["id"], det.get("name") or ev.get("name"), jour, mag.get("name"), mag.get("city"),
            (det.get("gameplay_format") or {}).get("name")))
        for pid, n in noms.items():
            db.execute("""INSERT INTO joueurs VALUES(?,?,?) ON CONFLICT(id) DO UPDATE
                SET nom=excluded.nom, vu_le=excluded.vu_le WHERE excluded.vu_le>=joueurs.vu_le""",
                       (pid, n or f"Joueur {pid}", jour))
        db.executemany("INSERT OR REPLACE INTO classements VALUES(?,?,?)",
                       [(ev["id"], p, r) for p, r in rangs.items()])
        db.executemany("INSERT OR REPLACE INTO matchs VALUES(?,?,?,?,?,?,?,?,?)", matchs)
    return len(matchs), illisibles


# Modèles de tournoi du Play Hub (préfixe de event_configuration_template).
# Le nom sert de secours : les modèles peuvent changer d'une extension à l'autre.
MODELES = {"5cefb083": "LQ", "b6f02bc3": "SC"}

def type_avenir(ev):
    nom = (ev.get("name") or "").lower()
    if re.search(r"\blq\b|local qualifier", nom):
        return "LQ"
    modele = MODELES.get(str(ev.get("event_configuration_template") or "")[:8])
    if modele:
        return modele
    if "champ" in nom and not re.search(r"c[ée]l[ée]bration|ligue|league", nom):
        return "SC"
    return None


# Soirées Weekly Play : le modèle du Play Hub, ou un événement qui revient le même jour dans la même boutique.
WEEKLY = "810d4ea0"
SPECIAUX = re.compile(r"pre-?release|avant-premi|champ|quest|winterspell|priv|learn", re.I)

def weekly_play(evs):
    """Une ligne par boutique et jour de la semaine. jour : 0 = lundi. d : [début, identifiant, prix] de chaque date."""
    groupes = {}
    for ev in evs:
        hebdo = str(ev.get("event_configuration_template") or "").startswith(WEEKLY)
        nom = ev.get("name") or ""
        if re.search(r"priv[ée]|private", nom, re.I) or not hebdo and SPECIAUX.search(nom):
            continue
        try:
            debut = datetime.fromisoformat(ev["start_datetime"].replace("Z", "+00:00")).astimezone(ZoneInfo(ev.get("timezone") or "America/Toronto"))
        except (ValueError, KeyError):
            continue
        mag = ev.get("store") or {}
        groupes.setdefault((mag.get("id") or mag.get("name"), debut.weekday()), []).append((debut, hebdo, ev))
    liste = []
    for (_, jour), l in groupes.items():
        if not any(h for _, h, _ in l) and len({d.date() for d, _, _ in l}) < 2:
            continue
        l.sort(key=lambda x: x[0])
        ev = next((e for _, h, e in l if h), l[0][2])
        liste.append({**lieu(ev), "jour": jour, "format": (ev.get("gameplay_format") or {}).get("name"),
                      "d": [[e["start_datetime"], e["id"], e.get("cost_in_cents")] for _, _, e in l]})
    return sorted(liste, key=lambda x: (x["jour"], x["magasin"] or ""))


def lieu(ev):
    mag = ev.get("store") or {}
    adresse = ev.get("full_address") or mag.get("full_address") or ""
    ville = re.search(r"(?:^|[\n,])\s*([^\n,]+?),?\s+QC\b", adresse)
    return {"fuseau": ev.get("timezone") or "America/Toronto", "magasin": mag.get("name"),
            "ville": (ville.group(1) if ville else mag.get("city") or "").title(),
            "lat": ev.get("latitude") or mag.get("latitude"), "lon": ev.get("longitude") or mag.get("longitude")}


# Position approximative de chaque secteur postal (3 premiers caractères). Source : GeoNames, CC BY 4.0.
CODES_POSTAUX = os.environ.get("CODES_POSTAUX", "https://raw.githubusercontent.com/symerio/postal-codes-data/"
                               "3a94317a6192e7e576c078538dfe665048d42edf/data/geonames/CA.txt")

def codes_postaux():
    """Secteurs du Québec et d'Ottawa. Vide si la source ne répond pas : la page cache alors la distance."""
    try:
        with urllib.request.urlopen(CODES_POSTAUX, timeout=30) as r:
            lignes = [l.split("\t") for l in r.read().decode("utf-8").splitlines()]
        return {l[1]: [round(float(l[9]), 3), round(float(l[10]), 3)] for l in lignes
                if len(l) > 10 and re.fullmatch(r"[GHJ]\d[A-Z]|K[124][A-Z]", l[1])}
    except (OSError, ValueError) as e:
        print(f"Codes postaux indisponibles : {e}")
        return {}


# Flux RSS publics. On garde seulement le titre, la date et le lien vers l'article.
FLUX = {
    "Laughing Place": "https://www.laughingplace.com/tag/disney-lorcana/feed/",
    "Wargamer": "https://www.wargamer.com/disney-lorcana/feed",
    "Bleeding Cool": "https://bleedingcool.com/tag/disney-lorcana/feed/",
    "Lorcana Player": "https://lorcanaplayer.com/news/feed/",
}

def actualites():
    """Écrit actualites.json. Un flux en panne est ignoré."""
    vus, liste = set(), []
    for source, url in FLUX.items():
        site = urllib.parse.urlparse(url).netloc.removeprefix("www.")
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "fiche-de-duel/0.1 (+https://lorcanaqc.github.io)"})
            with urllib.request.urlopen(req, timeout=30) as r:
                articles = ET.fromstring(r.read(5_000_000)).iter("item")
            nb = 0
            for x in articles:
                titre, lien = " ".join(html.unescape(x.findtext("title") or "").split()), (x.findtext("link") or "").strip()
                u = urllib.parse.urlparse(lien)
                if not titre or u.scheme != "https" or u.netloc.removeprefix("www.") != site or lien in vus:
                    continue
                vus.add(lien)
                liste.append({"titre": titre, "lien": lien, "source": source,
                              "date": parsedate_to_datetime(x.findtext("pubDate")).date().isoformat()})
                nb += 1
            print(f"Actualités, {source} : {nb}")
        except (OSError, ValueError, TypeError, ET.ParseError) as e:
            print(f"Actualités, {source} indisponible : {e}")
    liste.sort(key=lambda n: n["date"], reverse=True)
    with open("actualites.json", "w", encoding="utf-8") as f:
        json.dump(liste[:15], f, ensure_ascii=False)


def avenir(db, a):
    """Écrit actualites.json et a_venir.json, lus par generer_site.py."""
    actualites()
    trouves, autres = {}, {}
    for _, lat, lon, rayon in CENTRES:
        for ev in pages("/events/", {
                "game_slug": "disney-lorcana", "latitude": lat, "longitude": lon, "num_miles": rayon,
                "display_statuses": "upcoming", "start_date_after": f"{date.today()}T00:00:00Z"}):
            genre = type_avenir(ev)
            if exclu(ev) or not au_quebec(ev) or not ev.get("start_datetime"):
                continue
            if not genre:
                autres[ev["id"]] = ev
                continue
            trouves[ev["id"]] = {
                "id": ev["id"], "type": genre, "nom": ev.get("name"), "debut": ev["start_datetime"], **lieu(ev),
                "prix": ev.get("cost_in_cents"), "inscrits": ev.get("registered_user_count"),
                "places": ev.get("capacity")}
    liste = sorted(trouves.values(), key=lambda e: e["debut"])
    hebdo = weekly_play(autres.values())
    print(f"{len(hebdo)} soirées Weekly Play dans {len({x['magasin'] for x in hebdo})} boutiques")
    with open("a_venir.json", "w", encoding="utf-8") as f:
        json.dump({"maj": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "t": liste, "h": hebdo, "cp": codes_postaux()}, f, ensure_ascii=False)
    print(f"{len(liste)} tournois à venir : {sum(e['type'] == 'LQ' for e in liste)} LQ, "
          f"{sum(e['type'] == 'SC' for e in liste)} Set Championships")


# Grands tournois hors Québec : DLC, leurs side events et CCQ, trouvés par leur nom ou leur organisateur.
NOMS_EXT = ("CCQ", "Championship Qualif", "Lorcana Challenge", "DLC")
ORGANISATEURS = (17203, 19463)  # Pastimes Events, Fanfinity
MOTIF_EXT = re.compile(r"\bCCQ\b|championship qualif|\bDLC\b|disney lorcana challenge", re.I)

def genre_ext(nom, total):
    if re.search(r"side event", nom, re.I):
        return "Side event"
    if re.search(r"\bCCQ\b|championship qualif", nom, re.I):
        return "CCQ"
    if re.search(r"main event", nom, re.I) or total >= 300 and not re.search(r"\d\s*(am|pm)\b", nom, re.I):
        return "DLC"
    return "Side event"


def importer_exterieur(db, a):
    """Garde seulement les joueurs déjà vus dans un tournoi du Québec : aucun nouveau joueur n'est ajouté."""
    connus = {r[0] for r in db.execute("SELECT id FROM joueurs")}
    recent = (date.today() - timedelta(days=a.relire)).isoformat()
    faits = {r[0] for r in db.execute("SELECT tournoi FROM exterieur WHERE date < ?", (recent,))}
    faits |= {r[0] for r in db.execute("SELECT id FROM tournois WHERE id NOT IN (SELECT tournoi FROM exterieur)")}
    trouves = {}
    for filtre in [{"name": n} for n in NOMS_EXT] + [{"store": s} for s in ORGANISATEURS]:
        for ev in pages("/events/", {"game_slug": "disney-lorcana", "display_statuses": "past",
                                     "start_date_after": "2025-06-01T00:00:00Z",
                                     "start_date_before": f"{date.today()}T23:59:59Z", **filtre}):
            if ("store" in filtre or MOTIF_EXT.search(ev.get("name") or "")) and not au_quebec(ev) and not exclu(ev):
                trouves[ev["id"]] = ev
    liste = sorted((e for i, e in trouves.items() if i not in faits),
                   key=lambda e: e.get("starting_player_count") or 0, reverse=True)
    print(f"Hors Québec : {len(trouves)} DLC, side events et CCQ, {len(liste)} à lire.", flush=True)
    for n, ev in enumerate(liste, 1):
        jour, nom = (ev.get("start_datetime") or "")[:10], ev.get("name") or ""
        try:
            # La première ronde suffit pour savoir si un joueur connu a participé.
            rondes = [r for ph in get(f"/events/{ev['id']}/").get("tournament_phases") or [] for r in ph.get("rounds") or []]
            ici = set()
            for m in pages(f"/tournament-rounds/{rondes[0]['id']}/matches/paginated/") if rondes else ():
                ici |= {(x.get("player") or {}).get("id") for x in m.get("player_match_relationships") or []}
            ev["total"] = len(ici)
            if ici & connus:
                nb, _ = importer_tournoi(db, ev, connus)
                print(f"[{n}/{len(liste)}] {jour} {nom} : {nb} matchs de {len(ici & connus)} joueurs connus", flush=True)
            with db:
                db.execute("INSERT OR REPLACE INTO exterieur VALUES(?,?,?,?)",
                           (ev["id"], jour, ev["total"], genre_ext(nom, ev["total"])))
        except (urllib.error.URLError, TimeoutError, ValueError) as e:
            print(f"[{n}/{len(liste)}] ÉCHEC {nom} : {e}", flush=True)


def importer(db, a):
    with db:
        for x in EXCLUS:
            db.execute("DELETE FROM tournois WHERE lower(magasin) LIKE ?", (f"%{x}%",))
        db.execute("DELETE FROM matchs WHERE tournoi NOT IN (SELECT id FROM tournois)")
        db.execute("DELETE FROM classements WHERE tournoi NOT IN (SELECT id FROM tournois)")
        db.execute("""DELETE FROM joueurs WHERE id NOT IN (SELECT joueur FROM classements
            UNION SELECT j1 FROM matchs UNION SELECT j2 FROM matchs WHERE j2 IS NOT NULL)""")
    trouves, hors = {}, set()
    for ville, lat, lon, rayon in CENTRES:
        for ev in pages("/events/", {
                "game_slug": "disney-lorcana", "latitude": lat, "longitude": lon, "num_miles": rayon,
                "display_statuses": "past", "start_date_after": f"{a.depuis}T00:00:00Z",
                "start_date_before": f"{a.jusqua}T23:59:59Z"}):
            if exclu(ev):
                continue
            if au_quebec(ev):
                trouves[ev["id"]] = ev
            else:
                hors.add(ev["id"])
        print(f"  {ville} : {len(trouves)} tournois québécois trouvés jusqu'ici", flush=True)
    # Les tournois tout récents sont relus : leurs résultats peuvent encore être corrigés.
    recent = (date.today() - timedelta(days=a.relire)).isoformat()
    faits = {r[0] for r in db.execute("SELECT id FROM tournois WHERE date < ?", (recent,))}
    liste = sorted((e for i, e in trouves.items() if i not in faits),
                   key=lambda e: e.get("start_datetime") or "", reverse=True)
    print(f"{len(trouves)} au Québec, {len(hors)} hors Québec ignorés, {len(liste)} à importer.")
    if a.limite:
        liste = liste[:a.limite]
    total_illisibles = echecs = 0
    for n, ev in enumerate(liste, 1):
        try:
            nb, ill = importer_tournoi(db, ev)
        except (urllib.error.URLError, TimeoutError, ValueError) as e:
            echecs += 1
            print(f"[{n}/{len(liste)}] ÉCHEC {ev.get('name')} : {e}")
            continue
        total_illisibles += ill
        print(f"[{n}/{len(liste)}] {(ev.get('start_datetime') or '')[:10]} {ev.get('name')} : {nb} matchs", flush=True)
    if total_illisibles:
        print(f"Attention : {total_illisibles} matchs sans résultat lisible, exclus des stats.")
    if echecs:
        print(f"{echecs} tournois en échec. Relance la même commande pour réessayer.")
    importer_exterieur(db, a)


def joueur(db, a):
    if a.id:
        trouves = db.execute("SELECT id, nom FROM joueurs WHERE id=?", (a.id,)).fetchall()
    else:
        if not a.pseudo:
            sys.exit("Écris un pseudo, ou utilise --id.")
        tous = db.execute("SELECT id, nom FROM joueurs").fetchall()
        p = a.pseudo.casefold()
        trouves = [j for j in tous if j[1].casefold() == p] or [j for j in tous if p in j[1].casefold()]
    if not trouves:
        sys.exit("Aucun joueur trouvé dans les tournois importés.")
    if len(trouves) > 1:
        print("Plusieurs joueurs possibles. Relance avec --id :")
        for i, n in trouves[:30]:
            print(f"  {i}  {n}")
        return
    pid, nom = trouves[0]
    rangs = [r[0] for r in db.execute("SELECT rang FROM classements WHERE joueur=?", (pid,))]
    duels = {}
    for j1, j2, res, g in db.execute(
            "SELECT j1, j2, resultat, gagnant FROM matchs WHERE (j1=? OR j2=?) AND resultat IN ('victoire','nulle')",
            (pid, pid)):
        d = duels.setdefault(j2 if j1 == pid else j1, [0, 0, 0])
        d[2 if res == "nulle" else 0 if g == pid else 1] += 1
    v, d, n = (sum(x[k] for x in duels.values()) for k in range(3))
    noms = dict(db.execute("SELECT id, nom FROM joueurs"))
    print(f"\n{nom} (identifiant {pid})")
    print(f"Tournois classés : {len(rangs)}   Top 1 : {sum(r == 1 for r in rangs)}   Top 4 : {sum(r <= 4 for r in rangs)}")
    print(f"Bilan : {v} V - {d} D - {n} N" + (f"   ({100 * v / (v + d + n):.0f} % de victoires)" if v + d + n else ""))
    print("\nFace-à-face (V-D-N)")
    for adv, x in sorted(duels.items(), key=lambda kv: -sum(kv[1])):
        print(f"  {noms.get(adv, adv)} : {x[0]}-{x[1]}-{x[2]}")


def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    p = argparse.ArgumentParser(description="Stats Lorcana du Québec")
    p.add_argument("--db", default="quebec.db")
    s = p.add_subparsers(dest="cmd", required=True)
    i = s.add_parser("importer")
    i.add_argument("--depuis", type=date.fromisoformat, default=date.today() - timedelta(days=90), help="AAAA-MM-JJ")
    i.add_argument("--jusqua", type=date.fromisoformat, default=date.today(), help="AAAA-MM-JJ")
    i.add_argument("--limite", type=int, help="nombre maximum de tournois")
    i.add_argument("--relire", type=int, default=3, help="relire les tournois des N derniers jours")
    j = s.add_parser("joueur")
    j.add_argument("pseudo", nargs="?")
    j.add_argument("--id", type=int)
    s.add_parser("avenir")
    a = p.parse_args()
    db = sqlite3.connect(a.db)
    db.executescript(SCHEMA)
    try:
        {"importer": importer, "avenir": avenir, "joueur": joueur}[a.cmd](db, a)
    except KeyboardInterrupt:
        print("\nArrêté. Relance la même commande pour continuer.")
    except urllib.error.URLError as e:
        sys.exit(f"L'API ne répond pas comme prévu : {e}")


if __name__ == "__main__":
    main()
