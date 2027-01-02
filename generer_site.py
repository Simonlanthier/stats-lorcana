#!/usr/bin/env python3
"""Fabrique site/index.html à partir de quebec.db. Une seule page, données incluses.

Pour retirer un joueur du site : écrire son identifiant dans retraits.txt (un par ligne).
"""
import json, os, re, shutil, sqlite3, unicodedata

db = sqlite3.connect("quebec.db")
retires = set()
if os.path.exists("retraits.txt"):
    with open("retraits.txt", encoding="utf-8") as f:
        retires = {int(l) for l in f if l.strip().isdigit()}

tournois = db.execute("""SELECT id, nom, date, magasin, ville FROM tournois
    WHERE id IN (SELECT tournoi FROM matchs UNION SELECT tournoi FROM classements)
    AND lower(coalesce(magasin, '')) NOT LIKE '%escaparium%'""").fetchall()  # tournois remplis de bots

def championnat(nom):
    """Set et Store Championships. Pas les ligues ni les soirées World Championship Celebration."""
    nom = (nom or "").lower()
    if nom == "tournoi lorcana fabled randolph saint-jérôme":  # Set Championship officiel, mal nommé
        return 1
    return int("champ" in nom and not re.search(r"c[ée]l[ée]bration|ligue|league", nom))

rangs, matchs = {}, {}
for t, j, r in db.execute("SELECT tournoi, joueur, rang FROM classements"):
    rangs.setdefault(t, []).append([0 if j in retires else j, r])
for t, a, b, res, g, pg, pp in db.execute("""SELECT tournoi, j1, j2, resultat, gagnant, parties_gagnant,
        parties_perdant FROM matchs WHERE resultat IN ('victoire','nulle') AND j2 IS NOT NULL ORDER BY tournoi, ronde"""):
    issue = 0 if res == "nulle" else 1 if g == a else 2
    matchs.setdefault(t, []).append([0 if a in retires else a, 0 if b in retires else b, issue, pg, pp])
ext = {}  # DLC, side events et CCQ hors Québec : nombre de joueurs et genre
if db.execute("SELECT 1 FROM sqlite_master WHERE name='exterieur'").fetchone():
    ext = {i: [n, g] for i, n, g in db.execute("SELECT tournoi, joueurs, genre FROM exterieur")}
vus = {x[0] for t in tournois for x in rangs.get(t[0], [])} | {i for t in tournois for m in matchs.get(t[0], []) for i in m[:2]}
donnees = {
    "maj": db.execute("SELECT max(date) FROM tournois").fetchone()[0],
    "debut": db.execute("SELECT min(date) FROM tournois").fetchone()[0],
    "j": {i: n for i, n in db.execute("SELECT id, nom FROM joueurs") if i in vus and i not in retires},
    "t": [[n, d, m, v, rangs.get(i, []), matchs.get(i, []), 0 if i in ext else championnat(n), *ext.get(i, [])] for i, n, d, m, v in tournois],
}

if os.path.exists("actualites.json"):  # titres des flux RSS, même commande
    with open("actualites.json", encoding="utf-8") as f:
        donnees["ac"] = json.load(f)
if os.path.exists("a_venir.json"):  # écrit par « fiche_duel_quebec.py avenir »
    with open("a_venir.json", encoding="utf-8") as f:
        donnees["av"] = json.load(f)
if os.path.exists("weekly.txt") and "av" in donnees:  # soirées ajoutées à la main
    from datetime import datetime, timedelta
    from zoneinfo import ZoneInfo
    SEMAINE = ("lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche")
    hebdo, la = donnees["av"].setdefault("h", []), datetime.now(ZoneInfo("America/Toronto"))
    deja = {((x["magasin"] or "").lower(), x["jour"]) for x in hebdo}
    for n, ligne in enumerate(open("weekly.txt", encoding="utf-8-sig"), 1):
        if not ligne.strip() or ligne.startswith("#"):
            continue
        try:
            mag, ville, jours, heure, fmt, prix, pos, lien = (x.strip() for x in ligne.split("|"))
            hh, mm = map(int, heure.replace("h", ":").split(":"))
            lat, lon = map(float, pos.split(","))
            prix = round(100 * float(prix.replace("$", "").replace(",", "."))) if prix else None
            for jour in (SEMAINE.index(j.strip().lower()) for j in jours.split(",")):
                if (mag.lower(), jour) in deja:
                    continue
                un = (la + timedelta(days=(jour - la.weekday()) % 7)).replace(hour=hh, minute=mm, second=0, microsecond=0)
                hebdo.append({"magasin": mag, "ville": ville, "fuseau": "America/Toronto", "lat": lat, "lon": lon, "jour": jour,
                              "format": fmt, "lien": lien if lien.startswith("https://") else "",
                              "d": [[(un + timedelta(days=7 * s)).isoformat(), 0, prix] for s in range(5)]})
        except ValueError:  # une ligne mal écrite ne doit pas bloquer le site
            print(f"weekly.txt, ligne {n} ignorée : {ligne.strip()}")

def nouvelles():
    """nouvelles.txt : champs Date, Titre, Lien (facultatif), Texte, et pour la version anglaise Titre EN et Texte EN (facultatifs). Une ligne --- entre deux nouvelles."""
    liste = []
    for bloc in re.split(r"(?m)^---+\s*$", open("nouvelles.txt", encoding="utf-8-sig").read()):
        n, champ = {}, None
        for ligne in bloc.strip().splitlines():
            m = re.match(r"(Date|Titre EN|Titre|Lien|Texte EN|Texte)\s*:\s*(.*)", ligne, re.I)
            if m:
                champ, ligne = m[1].lower(), m[2]
            if champ:
                n[champ] = (n[champ] + "\n" + ligne) if champ in n else ligne
        if n.get("titre"):
            lien = n.get("lien", "").strip()
            sans_accent = unicodedata.normalize("NFKD", n["titre"]).encode("ascii", "ignore").decode().lower()
            liste.append({"id": re.sub(r"[^a-z0-9]+", "-", sans_accent).strip("-"),
                          "date": n.get("date", "").strip(), "titre": n["titre"].strip(),
                          "texte": n.get("texte", "").strip(), "lien": lien if lien.startswith("https://") else "",
                          **({"en": [n["titre en"].strip(), n["texte en"].strip()]} if n.get("titre en") and n.get("texte en") else {})})
    return sorted(liste, key=lambda n: n["date"], reverse=True)

def invitations():
    """invitations.txt : une ligne par joueur. Joueur | National ou LQ | tournoi (facultatif) | date (facultative)."""
    liste = []
    for ligne in open("invitations.txt", encoding="utf-8-sig"):
        c = [x.strip() for x in ligne.split("|")] + ["", "", ""]
        if c[0] and not c[0].startswith("#"):
            liste.append(c[:4])
    return sorted(liste, key=lambda i: i[3], reverse=True)

def spoilers():
    """spoilers.txt : champs Carte, Encre, Numero, Image. Une ligne --- entre deux cartes, la plus récente en haut. Images dans spoilers/."""
    liste, noms = [], ("amber", "amethyst", "emerald", "ruby", "sapphire", "steel")
    for bloc in re.split(r"(?m)^---+\s*$", open("spoilers.txt", encoding="utf-8-sig").read()):
        c = {k.lower(): v.strip() for k, v in re.findall(r"(?mi)^(Carte|Encre|Numero|Image)[ \t]*:[ \t]*(.*)$", bloc)}
        image = os.path.basename(c.get("image", ""))
        if not c.get("carte") or not os.path.isfile(f"spoilers/{image}"):
            continue
        os.makedirs("site/spoilers", exist_ok=True)
        shutil.copy(f"spoilers/{image}", "site/spoilers/")
        encres = [noms.index(x.strip().lower()) for x in c.get("encre", "").split("/") if x.strip().lower() in noms]
        liste.append([c["carte"], encres, c.get("numero", ""), image])
    return liste

if os.path.exists("spoilers.txt"):
    donnees["sp"] = spoilers()
if os.path.exists("nouvelles.txt"):
    donnees["nv"] = nouvelles()
if os.path.exists("invitations.txt"):
    donnees["inv"] = invitations()

ENCRES = ("Ambre", "Améthyste", "Émeraude", "Rubis", "Saphir", "Acier")

def regles_archetypes():
    """archetypes.txt : couleurs | archétype | copies minimum | débuts de noms de cartes séparés par ;"""
    regles = []
    if os.path.exists("archetypes.txt"):
        for n, ligne in enumerate(open("archetypes.txt", encoding="utf-8-sig"), 1):
            if not ligne.strip() or ligne.startswith("#"):
                continue
            try:
                couleurs, nom, copies, cartes = (x.strip() for x in ligne.split("|"))
                encres = None if couleurs == "Toutes" else "".join(sorted(str(ENCRES.index(x.strip())) for x in couleurs.split("/")))
                regles.append((encres, nom, int(copies), tuple(x.strip() for x in cartes.split(";") if x.strip())))
            except ValueError:  # une ligne mal écrite ne doit pas bloquer le site
                print(f"archetypes.txt, ligne {n} ignorée : {ligne.strip()}")
    return regles

def archetype(regles, encres, deck, cartes):
    for e, nom, copies, debuts in regles:
        if e in (None, encres) and sum(n for i, n in deck if cartes[i][0].startswith(debuts)) >= copies:
            return nom
    return "Autre"

# Le Play Hub ne publie pas les decks de ces DLC : on renvoie à la page InkDecks du tournoi.
INKDECKS = {
    1325863: "https://inkdecks.com/lorcana-tournaments/dlc-tampa-saturday-main-event-disney-lorcana-challenge-tournament-decks-364642",
    1254364: "https://inkdecks.com/lorcana-tournaments/dlc-london-main-event-1-final-standings-tournament-decks-364419",
    1254365: "https://inkdecks.com/lorcana-tournaments/dlc-london-main-event-2-final-standings-tournament-decks-364422",
}

def dlc():
    """dlc.txt : une ligne par DLC, identifiant du Play Hub | nom. Chaque classement est un fichier à part, chargé au besoin."""
    liste, regles = [], regles_archetypes()
    for ligne in open("dlc.txt", encoding="utf-8-sig"):
        i, _, nom = (x.strip() for x in ligne.partition("|"))
        if i.isdigit() and os.path.exists(f"dlc/{i}.json"):
            with open(f"dlc/{i}.json", encoding="utf-8") as f:
                d = json.load(f)
            d["j"] = [[j[0], 0, "Joueur retiré", *j[3:]] if j[1] in retires else j for j in d["j"]]
            avec_matchs = os.path.exists(f"dlc/{i}-matchs.json")
            if avec_matchs:
                with open(f"dlc/{i}-matchs.json", encoding="utf-8") as f:
                    k = json.load(f)
                for j in d["j"]:  # sans liste de cartes, les couleurs affichées dans les matchs
                    j[8] = j[8] or k["e"].get(str(j[1]), "")
                k = {"r": k["r"], "m": [[m[0], *(0 if x in retires else x for x in m[1:3]), *m[3:]] for m in k["m"]]}
                os.makedirs("site/dlc", exist_ok=True)
                with open(f"site/dlc/{i}-matchs.json", "w", encoding="utf-8") as f:
                    json.dump(k, f, ensure_ascii=False, separators=(",", ":"))
            os.makedirs("site/dlc", exist_ok=True)
            if os.path.exists(f"dlc/{i}-decks.json"):
                with open(f"dlc/{i}-decks.json", encoding="utf-8") as f:
                    k = json.load(f)
                k["d"] = {p: l for p, l in k["d"].items() if int(p) not in retires}
                for j in d["j"]:
                    deck = k["d"].get(str(j[1]))
                    j.append(int(bool(deck)))  # 1 = deck à montrer
                    if deck and regles:
                        j.append(archetype(regles, j[8], deck, k["c"]))
                with open(f"site/dlc/{i}-decks.json", "w", encoding="utf-8") as f:
                    json.dump(k, f, ensure_ascii=False, separators=(",", ":"))
            with open(f"site/dlc/{i}.json", "w", encoding="utf-8") as f:
                json.dump(d, f, ensure_ascii=False, separators=(",", ":"))
            liens = "" if os.path.exists(f"dlc/{i}-decks.json") else INKDECKS.get(int(i), "")  # le lien part quand on a les decks
            # Best of : image du deck le mieux classé de chaque paire de couleurs, dans dlc/<DLC>-bestof-<couleurs>.webp.
            meilleurs = {}
            for j in d["j"]:
                if len(j[8]) == 2 and len(j) > 9 and j[9]:
                    meilleurs.setdefault(j[8], j[1])
            bestof = []
            for e, joueur in meilleurs.items():
                if joueur and os.path.exists(f"dlc/{i}-bestof-{e}.webp"):
                    shutil.copy(f"dlc/{i}-bestof-{e}.webp", "site/dlc/")
                    bestof.append([e, joueur])
            liste.append([int(i), nom, d["date"], len(d["j"]), int(avec_matchs), liens, bestof])
    return liste

if os.path.exists("dlc.txt"):
    donnees["dlc"] = dlc()

PAGE = r"""<!DOCTYPE html>
<html lang="fr-CA"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="robots" content="noindex"><title>LORCANA QC</title>
<meta name="description" content="Les tournois Disney Lorcana au Québec : résultats, stats des joueurs, classement, Set Championships et decks de DLC."><meta property="og:type" content="website"><meta property="og:site_name" content="LORCANA QC"><meta property="og:locale" content="fr_CA"><meta property="og:url" content="https://lorcanaqc.github.io/"><meta property="og:title" content="LORCANA QC : tournois et stats du Québec"><meta property="og:description" content="Les tournois Disney Lorcana au Québec : résultats, stats des joueurs, classement, Set Championships et decks de DLC."><meta property="og:image" content="https://lorcanaqc.github.io/apercu.jpg"><meta property="og:image:width" content="1200"><meta property="og:image:height" content="630"><meta property="og:image:alt" content="LORCANA QC, tournois, stats et classement des joueurs du Québec"><meta name="twitter:card" content="summary_large_image"><meta name="theme-color" content="#10162a">
<script>const EN=(()=>{let l=new URLSearchParams(location.search).get("lang");if(!l)try{l=localStorage.getItem("langue")}catch{}return l=="en"})(),tr=(f,e)=>EN?e:f;if(EN)document.documentElement.lang="en-CA";(()=>{let c;try{c=localStorage.getItem("theme")}catch{}if(c?c!="clair":matchMedia("(prefers-color-scheme:dark)").matches)document.documentElement.className=c=="noir"?"sombre noir":"sombre"})()</script>
<style>
@import url("https://fonts.googleapis.com/css2?family=Barlow:wght@400;600&family=Barlow+Condensed:wght@700&display=swap");
*{box-sizing:border-box}body{margin:0;background:#eef1f9;color:#131a2b;font:17px/1.5 Barlow,system-ui,sans-serif}
h1,h2,.gros{font-family:"Barlow Condensed","Arial Narrow",sans-serif;line-height:1.05;margin:0;font-weight:700}
.c{max-width:1080px;margin:auto;padding:0 20px}
header{background:#10162a}header>div{display:flex;flex-wrap:wrap;gap:12px 8px;align-items:center;min-height:76px;padding-top:12px;padding-bottom:12px}
header a{display:flex;align-items:center;gap:10px;font:700 26px "Barlow Condensed",sans-serif;color:#fff;text-decoration:none}header svg{width:20px;height:26px}
form{display:flex;gap:6px;width:400px;max-width:100%;padding:5px;background:#fff;border-radius:12px}
input{flex:1;min-width:0;padding:9px 12px;font:inherit;border:0;border-radius:8px;background:none;color:#131a2b}input::placeholder{color:#5c667e}
button{font:600 16px Barlow,sans-serif;cursor:pointer}form button{padding:9px 16px;border:0;border-radius:8px;background:#ffc83d;color:#131a2b;transition:background .15s}form button:hover{background:#ffd976}
:focus-visible{outline:3px solid #5b8cff;outline-offset:2px}
.encre{position:relative;overflow:hidden;color:#fff;background:radial-gradient(60% 62% at 80% 64%,#2c4796,transparent),#10162a}
.encre>.c{position:relative;padding-top:20px;padding-bottom:80px}.encre>.c>p:last-child{margin:10px 0 0}.encre+.c>.rk:first-child{margin-top:4px}.sites.rep{margin-top:-24px}.encre p{max-width:30em;font-size:19px;color:#c9d2e8;margin:16px 0 26px}
.encre h1{font-size:clamp(46px,8vw,76px);overflow-wrap:anywhere}.encre em{font-style:normal;color:#ffc83d}
.vague{position:absolute;left:0;bottom:-1px;width:100%;height:50px;display:block}
.goutte{position:absolute;right:40px;top:26px;width:210px}#ici form{width:500px}#ici input{font-size:19px;padding:12px 14px}
.faits{display:flex;flex-wrap:wrap;gap:16px 56px;padding:28px 0 12px}.faits .gros{display:block;font-size:46px;color:#1f4fbf}
.gris{color:#525c73}.encre .gris{color:#c9d2e8}
.carte{background:#fff;border-radius:14px;padding:22px 24px;min-width:0;box-shadow:0 1px 2px #131a2b14,0 8px 24px #131a2b0f}.rep{position:relative;margin-top:-56px}h2{font-size:27px;margin-bottom:12px}
.nom{display:flex;align-items:center;gap:22px}.rond{flex:none;display:grid;place-items:center;width:92px;height:92px;border-radius:50%;background:#ffc83d;color:#131a2b;font-size:50px}
.sceau{margin-left:auto;flex:none;padding:16px 28px 18px;border:2px solid #ffc83d;border-radius:14px;background:#10162acc;text-align:center}.sceau .gros{font-size:58px;color:#ffc83d;white-space:nowrap}.sceau b,.sceau .gris{display:block}.sceau b{margin-top:6px;font-size:19px}
.tuiles{position:relative;display:grid;grid-template-columns:1fr 1fr 1.2fr 1.6fr;gap:14px;margin:-56px 0 16px}.tuiles .gros{font-size:46px;white-space:nowrap}
.tuiles .carte{display:grid;align-content:center;text-align:center}.tuiles .taux{display:flex;justify-content:center;gap:18px}.or{background:#ffc83d}.or .gris{color:#3d3210}.taux{display:flex;align-items:center;justify-content:space-between;gap:10px}
.anneau{flex:none;width:58px;height:58px;border-radius:50%;background:radial-gradient(closest-side,#fff 68%,transparent 70%),conic-gradient(#1f4fbf var(--p),#dde3f1 0)}
.forme{display:flex;flex-wrap:wrap;align-items:center;gap:6px;margin-bottom:16px;padding-top:16px;padding-bottom:16px}.forme b{margin-right:10px}
.forme i{display:grid;place-items:center;width:30px;height:30px;border-radius:8px;font:700 15px Barlow,sans-serif}.forme .v{color:#fff}.forme .d,.forme .e{color:#131a2b}
.deux{display:grid;grid-template-columns:minmax(0,2fr) minmax(0,1fr);gap:16px;align-items:start;margin-bottom:16px}
.nuit{background:radial-gradient(320px 220px at 100% 0,#2c4796,transparent 75%),#10162a;color:#fff}.nuit .gris{color:#c9d2e8}.nuit .gros{font-size:64px;color:#ffc83d}
.defile{overflow-x:auto}table{width:100%;border-collapse:collapse}th{text-align:left;font-weight:600;font-size:14px;color:#525c73}
td,th{padding:11px 12px 11px 0;border-bottom:1px solid #e4e9f4}td.n{white-space:nowrap;font-variant-numeric:tabular-nums}
.lien{background:none;border:0;padding:0;color:#1f4fbf;text-align:left}.lien:hover{text-decoration:underline}
.barre{display:flex;gap:2px;height:12px;min-width:90px;border-radius:6px;overflow:hidden}.barre i{display:block}.v{background:#1f4fbf}.e{background:#a4abbd}.d{background:#f0994a}
.leg{font-size:14px;margin-top:14px}.leg i{display:inline-block;width:11px;height:11px;border-radius:3px;margin:0 6px 0 14px}.leg i:first-child{margin-left:0}
#duel p{display:flex;justify-content:space-between;gap:10px;margin:0;padding:9px 0;border-top:1px solid #ffffff26}
.r{display:inline-block;white-space:nowrap;min-width:42px;padding:2px 8px;border-radius:8px;text-align:center;background:#e9edf7}.r1{background:#ffc83d}.r2{background:#cbd3e2}.r3{background:#e9b48a}
.rk{font-size:40px;margin:24px 0 14px}.rangs{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,330px),1fr));gap:16px}.rangs.jou{grid-template-columns:repeat(auto-fit,minmax(min(100%,440px),1fr))}.wr{display:flex;flex-wrap:wrap;align-items:baseline;justify-content:space-between;gap:0 12px}.wr small{font-size:15px;font-weight:400;opacity:.75}.rangs td:last-child{text-align:right;padding-right:0}.rangs tr:last-child td,.btq tr:has(+tr[hidden]) td{border:0}.qui{width:100%;overflow-wrap:anywhere}.qui a{color:#1f4fbf;font-weight:600;text-decoration:none}.qui a:hover{text-decoration:underline}
.choix{list-style:none;margin:0;padding:0}.choix li{border-top:1px solid #e4e9f4;padding:10px 0}.choix a{color:#1f4fbf;font-weight:600}
header .menu{font:600 16px Barlow,sans-serif;padding:8px 9px;border-radius:8px;background:#ffffff1f}header .menu:hover{background:#ffffff38}#tete{margin-left:auto}#tete form{width:238px}#tete button{padding-left:11px;padding-right:11px}#tete input{padding:9px 0 9px 10px}header>.c{min-height:92px;padding:18px 20px}
.filtres{display:flex;flex-wrap:wrap;align-items:end;gap:14px;margin-bottom:12px}.filtres label{font-size:14px;font-weight:600;color:#525c73}.filtres input,.filtres select{display:block;width:100%;height:44px;margin-top:4px;padding:0 12px;border:1px solid #b9c2d6;border-radius:8px;background:#fff;color:#131a2b;font:16px Barlow,sans-serif}.filtres .f-cp{width:120px}.filtres .f-ou{flex:1 1 180px}#combien{margin:0 0 4px}
.av{width:100%}.av a{color:#1f4fbf;font-weight:600;text-decoration:none}.av a:hover{text-decoration:underline}.plein{color:#a83c00;font-weight:600}.sites{list-style:none;margin:0;padding:0;display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,290px),1fr));gap:16px}.sites a{display:grid;align-content:center;justify-items:center;gap:8px;height:100%;min-height:150px;padding:22px;border-radius:14px;border-bottom:5px solid var(--c);background:#10162a;color:#fff;text-align:center;text-decoration:none;box-shadow:0 8px 24px #131a2b26;transition:transform .15s,background .15s}.sites a:hover{background:#1b2547;transform:translateY(-3px)}.sites b{font:700 32px/1.05 "Barlow Condensed","Arial Narrow",sans-serif;overflow-wrap:anywhere}.sites span{color:#c9d2e8;font-size:16px}@media(prefers-reduced-motion:reduce){.sites a{transition:none}.sites a:hover{transform:none}}
#carte{height:380px;margin-bottom:18px;border-radius:10px;background:#dfe6ea;isolation:isolate;font:15px/1.4 Barlow,sans-serif}#carte .leaflet-popup-content{margin:12px 16px;max-height:220px;overflow-y:auto}#carte .leaflet-popup-content a{display:block;color:#1f4fbf;font-weight:600;text-decoration:none}#carte .leaflet-popup-content a:hover{text-decoration:underline}#carte .leaflet-popup-content div{margin-top:10px}.epingle svg{display:block;filter:drop-shadow(0 2px 2px #131a2b66)}.epingle:hover path,.epingle:focus path{fill:#10162a}
.lien-av{margin-top:16px}.lien-av a{color:#1f4fbf;font-weight:600}
.nouv{list-style:none;margin:0;padding:0}.nouv li{padding:13px 0;border-top:1px solid #e4e9f4}.nouv li:first-child{border:0;padding-top:0}.nouv a{color:#1f4fbf;font-weight:600;text-decoration:none;overflow-wrap:anywhere}.nouv a:hover{text-decoration:underline}.nouv.gros-titres a{font-size:19px;line-height:1.35}.nouv .gris{display:block;font-size:15px}.article{font-size:19px;line-height:1.6;max-width:800px}.article p{margin:0 0 18px;white-space:pre-line;overflow-wrap:anywhere}.article h2{margin:26px 0 8px}.article a{color:#1f4fbf;font-weight:600}.article a+a{margin-left:24px}.fiche .encre h1.titre-art{font-size:clamp(34px,6vw,56px)}
.nouv h3{margin:0;font-size:22px;line-height:1.25}.nouv p{margin:8px 0;white-space:pre-line;overflow-wrap:anywhere}.ext{background:#1f4fbf;color:#fff}.nat{background:#ffc83d}.inlq{background:#1f4fbf;color:#fff}.nouv .r{margin:0 6px 0 0;font-size:14px;font-weight:600}.actu{margin-top:-56px;position:relative}
.voir{margin-top:14px;padding:9px 16px;border:0;border-radius:8px;background:#ffc83d;color:#131a2b}.voir:hover{background:#ffd976}
.champ{margin-bottom:16px;scroll-margin-top:16px}.champ summary{display:flex;align-items:center;gap:12px;cursor:pointer;list-style:none}.champ summary::-webkit-details-marker{display:none}.champ h2{margin:0}.champ summary::after{content:"";width:10px;height:10px;margin:0 6px 4px auto;border:solid #1f4fbf;border-width:0 3px 3px 0;transform:rotate(45deg)}.champ[open] summary::after{transform:rotate(225deg);margin-bottom:-4px}.champ .defile,.champ p{margin:12px 0 0}
.plus{margin-top:16px;padding:9px 16px;border:0;border-radius:8px;background:#e9edf7;color:#131a2b}.plus:hover{background:#dbe2f2}
footer{padding-top:32px!important;padding-bottom:40px!important;font-size:14px}
@media(max-width:860px){.goutte{display:none}.tuiles{grid-template-columns:1fr 1fr}.tuiles .carte:nth-child(n+3){grid-column:span 2}#tete{max-width:100%}.deux{grid-template-columns:minmax(0,1fr)}}
@media(max-width:560px){.dlc tr:first-child{display:none}.dlc tr{display:grid;grid-template-columns:auto 1fr auto;gap:4px 12px;padding:12px 0;border-bottom:1px solid #e4e9f4}.dlc td{border:0;padding:0}.dlc .qui{min-width:0}.dlc .co{grid-column:2/-1;order:1}.dlc .pct,.dlc .pts{display:none}.dlc .de{grid-column:2/-1;order:2}.dlc .de:empty{display:none}.vd{min-height:40px}.ma tr:first-child{display:none}.ma tr{display:grid;grid-template-columns:1fr auto;gap:4px 12px;padding:12px 0;border-bottom:1px solid #e4e9f4}table.ma td,table.ma td:last-child{border:0;padding:0;text-align:left}.ma .ro,.ma .sc{font-size:15px}.ma .sc{order:-1;grid-column:2;grid-row:1}.ma .ro{grid-column:1;grid-row:1}.ma .av2{grid-column:1/-1}.ma td:empty{display:none}.ma .lien{min-height:32px}#carte{height:300px}header a:first-child{width:100%}header>div{justify-content:flex-start}#tete,#tete form{width:100%}.avt tr:first-child{display:none}.avt tr{display:grid;grid-template-columns:1fr auto auto;gap:4px 16px;padding:12px 0;border-bottom:1px solid #e4e9f4}.avt td{border:0;padding:0}.avt .av{grid-column:1/-1;order:-1}.fiche form{width:100%}.rond{width:60px;height:60px;font-size:34px}.nom{gap:14px;flex-wrap:wrap}.nom>div:nth-child(2){flex:1;min-width:0}.sceau{width:100%;margin:6px 0 0;padding:12px 16px 14px}.sceau .gros{font-size:44px}.fiche .encre h1{font-size:40px}.tuiles .carte{padding:16px}.tuiles .gros{font-size:34px}.anneau{width:40px;height:40px}.faits{gap:14px 32px}.faits .gros{font-size:36px}}
.encres{display:flex;flex-wrap:wrap;gap:8px;margin:0 0 16px;padding:0;border:0}.encres legend{padding:0;margin-bottom:4px;font-size:14px;font-weight:600;color:#525c73}.encres button{display:flex;align-items:center;gap:8px;min-height:44px;padding:0 14px;border:1px solid #b9c2d6;border-radius:8px;background:#fff;color:#131a2b}.encres button:hover{border-color:#1f4fbf}.encres button[aria-pressed=true]{background:#10162a;border-color:#10162a;color:#fff}
.gt{flex:none;width:13px;height:17px}.ink{display:inline-flex;align-items:center;gap:16px;white-space:nowrap}.ink>span{display:flex;gap:5px;min-width:31px}.dlc td.n,.dlc th{white-space:nowrap}.dlc .qui{min-width:150px}.vd+.vd{margin-left:6px}.vd{padding:6px 12px;border:0;border-radius:8px;background:#e9edf7;color:#131a2b;font-size:15px}.vd:hover{background:#dbe2f2}
.surink{display:flex;flex-wrap:wrap;align-items:center;gap:8px 14px;margin:0 0 16px}.surink p{margin:0}.surink a{text-decoration:none}
header>.c{display:grid;grid-template-columns:auto 1fr auto auto;gap:14px 8px;align-items:center}header>.c>a{width:auto!important}.menus{display:flex;flex-wrap:wrap;gap:4px 6px;justify-content:center;justify-self:center}.rang2{flex:0 0 100%;height:0}header .menus .menu{flex:none;padding:8px;width:auto;justify-content:center;white-space:nowrap}header #tete{margin:0}
@media(min-width:1091px){.menus{height:35px;align-content:flex-start}header>.c{padding-bottom:50px}}@media(max-width:1090px){.menus{grid-row:2;grid-column:1/-1;width:auto;justify-self:stretch}header #tete{grid-column:3}}@media(max-width:640px){.menus{display:grid;grid-template-columns:1fr 1fr;gap:8px}.rang2{display:none}}
.jours{display:flex;flex-wrap:wrap;gap:8px;margin:0 0 16px}.jours button{min-height:44px;padding:0 14px;border:1px solid #b9c2d6;border-radius:8px;background:#fff;color:#131a2b}.jours button:hover{border-color:#1f4fbf}.jours button[aria-pressed=true]{background:#10162a;border-color:#10162a;color:#fff}.jours button:disabled{opacity:.45}.wpj{margin:26px 0 4px;font-size:27px}.wp{list-style:none;margin:0;padding:0}.wp li{display:grid;grid-template-columns:86px minmax(0,1fr) 170px 96px 150px;gap:4px 16px;align-items:center;padding:12px 0;border-top:1px solid #e4e9f4}.wp li>b{font-size:19px;white-space:nowrap}.wp a{color:#1f4fbf;font-weight:600;text-decoration:none}.wp a:hover{text-decoration:underline}.wp .gris{display:block;font-size:15px}.sombre .jours button{background:#0f1630;color:#e6eaf5;border-color:#52608c}.sombre .jours button[aria-pressed=true]{background:#ffc83d;border-color:#ffc83d;color:#131a2b}.noir.sombre .jours button:not([aria-pressed=true]){background:#000;color:#ededed;border-color:#5c5c5c}.sombre .wp li{border-color:#2b3556}.noir.sombre .wp li{border-color:#2b2b2b}@media(max-width:760px){.wp li{grid-template-columns:86px minmax(0,1fr) auto}.wp .wf{grid-column:2;grid-row:2}.wp .wn{grid-column:2/-1;grid-row:3}.wp .wq{grid-column:2/-1}.wp .wp-p{grid-column:3;grid-row:2;text-align:right}}
@media(max-width:560px){header>.c{grid-template-columns:1fr auto}.menus{grid-template-columns:1fr 1fr}header .menus .menu{min-height:44px}header #tete{grid-row:3;grid-column:1/-1}header .outils{grid-row:1;grid-column:2}header #theme{position:static;grid-row:1;grid-column:2}}
.mxc{display:flex;flex-wrap:wrap;gap:8px;margin:0 0 22px}.mxc button{display:flex;align-items:center;gap:8px;min-height:44px;padding:0 14px;border:1px solid #b9c2d6;border-radius:22px;background:#fff;color:#131a2b}.mxc button:hover{border-color:#1f4fbf}.mxc button[aria-pressed=true]{background:#10162a;border-color:#10162a;color:#fff}.mxs{display:inline-flex;flex:none;gap:4px}
.mxf{display:grid;grid-template-columns:230px minmax(0,1fr);gap:14px 36px;align-items:start}.mxf h3{margin:0;font-size:34px;line-height:1.05}.mxf .mxn{display:block;margin:14px 0 0;font:700 64px/1 "Barlow Condensed","Arial Narrow",sans-serif}.mxf p{margin:4px 0 0}.mxb{list-style:none;margin:0;padding:0}.mxb li{display:grid;grid-template-columns:172px minmax(0,1fr) 52px;align-items:center;gap:12px;min-height:38px}.mxb span{display:flex;align-items:center;gap:8px}.mxb b{text-align:right;font-variant-numeric:tabular-nums}.mxb i{height:14px;border-radius:7px;background:#e9edf7;overflow:hidden}.mxb u{display:block;height:100%}.mxb .cv{background:#62c47c}.mxb .cj{background:#ffdb70}.mxb .cr{background:#f0766c}
.mxg{margin-top:20px}.mxg .defile{padding-bottom:6px}.mxg table{width:100%}.mxg th,.mxg td{padding:3px;border:0;text-align:center}.mxg thead th{height:150px;vertical-align:bottom;color:inherit}.mxg thead div{display:inline-flex;align-items:center;gap:8px;writing-mode:vertical-rl;transform:rotate(180deg);white-space:nowrap;font-size:15px;font-weight:600}.mxg thead .gt{transform:rotate(180deg)}.mxg tbody th{position:sticky;left:0;z-index:1;background:#fff;text-align:left}.mxg tbody button{display:flex;align-items:center;gap:9px;min-height:44px;padding:0 10px 0 4px;border:0;border-radius:8px;background:none;color:#131a2b;font-weight:600;white-space:nowrap}.mxg tbody button:hover{background:#e9edf7}.mxg tr.ici button{background:#ffc83d;color:#131a2b}.mxg table{border-collapse:collapse}.mxg thead td{vertical-align:bottom;text-align:right;padding:0 12px 8px;font-size:14px;font-weight:600}.mxg tbody th{padding:0;border:1px solid #c3cbdc}.mxg tbody button{width:100%;border-radius:0;padding:0 12px 0 10px}.mxg .pick{margin-left:auto;padding-left:14px;font-variant-numeric:tabular-nums}.mxg tbody td{min-width:52px;height:46px;padding:0;border:1px solid #c3cbdc;font-weight:600;font-variant-numeric:tabular-nums;color:#131a2b}.mxg .cv,.mxl .cv{background:#62c47c}.mxg .cj,.mxl .cj{background:#ffdb70}.mxg .cr,.mxl .cr{background:#f0766c}.mxg .cm0{background:#dfe4ef}.mxg .cx{color:#6a7590}.mxj ul{list-style:none;margin:16px 0 0;padding:0}.mxj li{display:grid;grid-template-columns:172px minmax(0,1fr) 52px 84px;align-items:center;gap:12px;min-height:38px}.mxj li span{display:flex;align-items:center;gap:8px}.mxj li>i{height:18px;border-radius:4px;background:#e9edf7;overflow:hidden}.mxj u{display:block;height:100%}.mxj b,.mxj small{text-align:right;font-variant-numeric:tabular-nums;white-space:nowrap}.mxj small{font-size:15px}.mxj h2:first-child{margin-top:0}.sombre .mxj li>i{background:#2b3556}.noir.sombre .mxj li>i{background:#2b2b2b}@media(max-width:760px){.mxj li{grid-template-columns:minmax(0,138px) minmax(0,1fr) 42px 66px;gap:8px}.mxj li span{font-size:15px}}@media(max-width:560px){.mxj li{grid-template-columns:1fr auto 66px;gap:4px 8px;padding:7px 0}.mxj li>i{order:4;grid-column:1/-1;height:12px}}.mxg .pk td{height:54px;padding:0;border:1px solid #c3cbdc;text-align:center;vertical-align:middle}.mxg .pk td:first-child{padding:0 12px 6px;border:0;text-align:right;vertical-align:bottom}.sombre .mxg .pk td{border-color:#3b4770}.noir.sombre .mxg .pk td{border-color:#3d3d3d}.mxg h2{margin:22px 0 10px}.mxg>p:last-child{margin-bottom:0}
.mxl{display:flex;flex-wrap:wrap;gap:8px 20px;margin:0 0 6px}.mxl span{display:flex;align-items:center;gap:7px}.mxl i{width:20px;height:20px;border-radius:4px}
.sombre .mxc button{background:#0f1630;color:#e6eaf5;border-color:#52608c}.sombre .mxc button[aria-pressed=true]{background:#ffc83d;border-color:#ffc83d;color:#131a2b}.sombre .mxb i{background-color:#2b3556}.sombre .mxg tbody th{background:#182038}.sombre .mxg tbody tr:not(.ici) button{color:#e6eaf5}.sombre .mxg tbody tr:not(.ici) button:hover{background:#2b3556}.noir.sombre .mxc button:not([aria-pressed=true]){background:#000;color:#ededed;border-color:#5c5c5c}.noir.sombre .mxb i{background-color:#2b2b2b}.noir.sombre .mxg tbody th{background:#121212}.sombre .mxg tbody th,.sombre .mxg tbody td{border-color:#3b4770}.sombre .mxg .cm0{background:#2b3556}.sombre .mxg .cx{color:#a7b1c9}.noir.sombre .mxg tbody th,.noir.sombre .mxg tbody td{border-color:#3d3d3d}.noir.sombre .mxg .cm0{background:#2b2b2b}
@media(max-width:760px){.mxf{grid-template-columns:minmax(0,1fr)}.mxb li{grid-template-columns:minmax(0,138px) minmax(0,1fr) 46px;gap:8px}.mxb span{font-size:15px}.mxg tbody button{gap:6px;padding:0 6px;font-size:14px}.mxg .pick{padding-left:4px}.mxg .mxs{gap:2px}.mxg .mxs .gt{width:10px;height:13px}.mxg tbody td{min-width:44px}}
#deck{width:min(760px,calc(100vw - 24px));max-height:calc(100dvh - 32px);padding:0;border:0;border-radius:14px;background:#fff;color:#131a2b;box-shadow:0 20px 60px #0008}#deck::backdrop{background:#0b1020b3}#deck>div{padding:22px 24px}#deck h2{margin:0 52px 4px 0;overflow-wrap:anywhere}#deck .infos{display:flex;flex-wrap:wrap;gap:4px 20px;margin:0 0 16px}#deck h3{margin:0 0 4px;font-size:16px}#deck ul{list-style:none;margin:0 0 18px;padding:0}#deck li{display:flex;gap:10px;padding:5px 0;border-top:1px solid #e4e9f4}#deck li b{flex:none;width:22px;font-variant-numeric:tabular-nums}#deck .cartes{columns:2 260px;column-gap:32px}#deck li,#deck h3{break-inside:avoid}#deck h3{break-after:avoid}#deck .fermer{position:absolute;right:14px;top:14px;width:44px;height:44px;border:0;border-radius:8px;background:none;color:inherit;font-size:26px;line-height:1}#deck .fermer:hover{background:#8883}#deck .voir{margin:0}#deck .bas{display:flex;flex-wrap:wrap;gap:10px;margin-top:16px}#deck .bas .vd{margin:0;padding:9px 16px;font-size:16px}
.ma td{padding:9px 12px 9px 0}.ma td:last-child{padding-right:0;text-align:right}.ma .av2{width:100%;overflow-wrap:anywhere}.ma .lien{font-size:17px}.ma .res{display:inline-grid;place-items:center;width:26px;height:26px;margin-right:8px;border-radius:7px;font-weight:600;font-size:14px}.ma .res.v{color:#fff}.ma .res.d,.ma .res.e{color:#131a2b}
.outils{display:flex;gap:6px;position:relative}@media(min-width:1091px){#langue{position:absolute;right:0;top:50px}}#theme,#langue{display:grid;place-items:center;width:44px;height:44px;padding:0;border:0;border-radius:8px;background:#ffffff1f;color:#ffc83d}#theme:hover,#langue:hover{background:#ffffff38}#theme svg{width:22px;height:22px}#theme .soleil,#theme .disque,.sombre #theme .lune,.noir #theme .disque{display:none}.sombre:not(.noir) #theme .disque,.noir #theme .soleil{display:block}
@media(max-width:560px){header>.c{position:relative}#theme{position:absolute;right:20px;top:12px}}
.sombre{color-scheme:dark}.sombre body{background:#0b1020;color:#e6eaf5}.sombre .vague path{fill:#0b1020}
.sombre .carte:not(.or,.nuit){background:#182038;box-shadow:0 0 0 1px #2b3556}.sombre .or{color:#131a2b}
.sombre .gris,.sombre th,.sombre .filtres label{color:#a7b1c9}.sombre .or .gris{color:#3d3210}
.sombre .carte a,.sombre .lien,.sombre footer a,.sombre .faits .gros{color:#8fb2ff}.sombre td,.sombre th,.sombre .choix li,.sombre .nouv li,.sombre .avt tr,.sombre .dlc tr,.sombre .ma tr{border-color:#2b3556}
.sombre .filtres input,.sombre .filtres select{background:#0f1630;color:#e6eaf5;border-color:#52608c}.sombre .filtres input::placeholder{color:#97a2bd}
.sombre .r:not(.r1,.r2,.r3,.nat,.ext,.inlq),.sombre .plus{background:#2b3556;color:#e6eaf5}.sombre .plus:hover{background:#38446d}.sombre .r1,.sombre .r2,.sombre .r3,.sombre .nat{color:#131a2b}
.sombre .anneau{background:radial-gradient(closest-side,#182038 68%,transparent 70%),conic-gradient(#5b8cff var(--p),#2b3556 0)}.sombre .v{background:#4470dc}.sombre .plein{color:#ffab73}.sombre .champ summary::after{border-color:#8fb2ff}
.sombre #deck .lien{color:#8fb2ff}.sombre .vd{background:#2b3556;color:#e6eaf5}.sombre .vd:hover{background:#38446d}.sombre #deck{background:#182038;color:#e6eaf5}.sombre #deck li{border-color:#2b3556}.noir.sombre .vd{background:#2b2b2b;color:#ededed}.noir.sombre .vd:hover{background:#3a3a3a}.noir.sombre #deck{background:#121212;color:#ededed}.noir.sombre #deck li{border-color:#2b2b2b}
.sombre .encres legend{color:#a7b1c9}.sombre .encres button{background:#0f1630;color:#e6eaf5;border-color:#52608c}.sombre .encres button[aria-pressed=true]{background:#ffc83d;border-color:#ffc83d;color:#131a2b}.noir.sombre .encres button:not([aria-pressed=true]){background:#000;color:#ededed;border-color:#5c5c5c}
.sombre .sites a{background:#182038}.sombre .sites a:hover{background:#223056}
.sombre #carte{background:#1b2740}.sombre #carte .leaflet-popup-content-wrapper,.sombre #carte .leaflet-popup-tip,.sombre #carte .leaflet-bar a{background:#182038;color:#e6eaf5;border-color:#2b3556}.sombre #carte .leaflet-popup-content a,.sombre #carte .leaflet-control-attribution a{color:#8fb2ff}.sombre #carte .leaflet-control-attribution{background:#182038cc;color:#a7b1c9}.sombre #carte .leaflet-tile-pane img{filter:brightness(.7)}.sombre .epingle:hover path,.sombre .epingle:focus path{fill:#ffc83d}
.noir.sombre body,.noir header,.noir .encre{background:#000}.noir.sombre .vague path{fill:#000}.noir .nuit{background:#121212;box-shadow:0 0 0 1px #2b2b2b}
.noir.sombre .carte:not(.or,.nuit){background:#121212;box-shadow:0 0 0 1px #2b2b2b}.noir.sombre .gris,.noir.sombre th,.noir.sombre .filtres label,.noir .encre p{color:#adadad}.noir.sombre .or .gris{color:#3d3210}
.noir.sombre body{color:#ededed}.noir.sombre td,.noir.sombre th,.noir.sombre .choix li,.noir.sombre .nouv li,.noir.sombre .avt tr,.noir.sombre .dlc tr,.noir.sombre .ma tr{border-color:#2b2b2b}
.noir.sombre .filtres input,.noir.sombre .filtres select{background:#000;color:#ededed;border-color:#5c5c5c}.noir.sombre .filtres input::placeholder{color:#9a9a9a}
.noir.sombre .r:not(.r1,.r2,.r3,.nat,.ext,.inlq),.noir.sombre .plus{background:#2b2b2b;color:#ededed}.noir.sombre .plus:hover{background:#3a3a3a}
.noir.sombre .anneau{background:radial-gradient(closest-side,#121212 68%,transparent 70%),conic-gradient(#5b8cff var(--p),#2b2b2b 0)}.noir.sombre .sites a{background:#121212}.noir.sombre .sites a:hover{background:#222}.noir.sombre .sites span{color:#adadad}
.noir.sombre #carte{background:#1a1a1a}.noir.sombre #carte .leaflet-popup-content-wrapper,.noir.sombre #carte .leaflet-popup-tip,.noir.sombre #carte .leaflet-bar a{background:#121212;color:#ededed;border-color:#2b2b2b}.noir.sombre #carte .leaflet-control-attribution{background:#121212cc;color:#adadad}
.spo{display:grid;grid-template-columns:repeat(auto-fill,minmax(min(100%,230px),1fr));gap:24px 20px;margin:0;padding:0;list-style:none}.spo button{display:block;width:100%;padding:0;border:0;background:none;border-radius:12px}.spo img{display:block;width:100%;aspect-ratio:920/1280;object-fit:cover;border-radius:12px;box-shadow:0 6px 18px #131a2b33}.spo button:hover img{box-shadow:0 0 0 3px #ffc83d}.spo b{display:flex;align-items:center;gap:6px;margin-top:10px;font-size:19px;font-weight:600}.spo .gris{display:block}#zoom{padding:0;border:0;background:none;max-width:calc(100vw - 24px)}#zoom::backdrop{background:#000c}#zoom img{display:block;max-width:100%;max-height:calc(100dvh - 32px);border-radius:16px}.bo{margin-top:20px}.bo.rep{margin-top:-56px}.bol{display:grid;grid-template-columns:repeat(auto-fill,minmax(min(100%,400px),1fr));gap:18px}.bol button{padding:0 0 12px;border:0;border-radius:10px;overflow:hidden;background:#e9edf7;color:#131a2b;text-align:left;font-weight:400}.bol button:hover{background:#dbe2f2}.bol img{display:block;width:100%;aspect-ratio:1600/1004;object-fit:cover;object-position:top;margin-bottom:10px}.bol b,.bol .gris{display:flex;align-items:center;gap:6px;padding:0 12px}.bol b{font-weight:600;font-size:19px}
#deck.large{width:min(1180px,calc(100vw - 24px))}#deck .boi{display:block;width:100%;height:auto;border-radius:8px}.sombre .bol button{background:#2b3556;color:#e6eaf5}.sombre .bol button:hover{background:#38446d}.noir.sombre .bol button{background:#2b2b2b;color:#ededed}.noir.sombre .bol button:hover{background:#3a3a3a}
</style></head><body>
<header><div class="c"><a href="#"><svg viewBox="0 0 20 26" aria-hidden="true"><path fill="#ffc83d" d="M10 0C7 7 1 11 1 17a9 9 0 0 0 18 0C19 11 13 7 10 0z"/></svg>LORCANA QC</a><nav class="menus" aria-label="Menu"><a class="menu" href="#" data-en="Home">Accueil</a><a class="menu" href="#weekly-play">Weekly Play</a><a class="menu" href="#set-championships">Set Championships</a><a class="menu" href="#local-qualifiers">Local Qualifiers</a><a class="menu" href="#sites" data-en="Lorcana Sites">Sites Lorcana</a><i class="rang2"></i><a class="menu" href="#classement" data-en="Rankings">Classement</a><a class="menu" href="#dlc">DLC</a><a class="menu" href="#best-of">Best of</a><a class="menu" href="#matrix">Matrix</a><a class="menu" href="#spoilers">Spoilers</a></nav><div id="tete"><form id="f"><input id="q" aria-label="Pseudo du Play Hub" placeholder="Ton pseudo" autocomplete="off"><button data-en="See my stats">Voir mes stats</button></form></div><div class="outils"><button id="langue" type="button" lang="en" title="English" aria-label="English (EN)">EN</button><button id="theme" type="button" aria-label="Changer de mode"><svg class="lune" viewBox="0 0 24 24" aria-hidden="true"><path fill="currentColor" d="M20 14.5A8.5 8.5 0 0 1 9.5 4 8.5 8.5 0 1 0 20 14.5z"/></svg><svg class="disque" viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="8.5" fill="#000" stroke="currentColor" stroke-width="2"/></svg><svg class="soleil" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" aria-hidden="true"><circle cx="12" cy="12" r="4.5" fill="currentColor"/><path d="M12 2v2M12 20v2M2 12h2M20 12h2M5 5l1.4 1.4M17.6 17.6 19 19M5 19l1.4-1.4M17.6 6.4 19 5"/></svg></button></div></div></header><script>if(EN){document.querySelectorAll("[data-en]").forEach(x=>x.textContent=x.dataset.en);const q=document.getElementById("q"),l=document.getElementById("langue");q.placeholder="Username";q.setAttribute("aria-label","Play Hub username");l.textContent="FR";l.lang="fr";l.title="Français";l.setAttribute("aria-label","Français (FR)")}</script>
<main id="m"></main><footer class="gris c" id="pied"></footer>
<script id="d" type="application/json">@@DONNEES@@</script>
<script>
const D=JSON.parse(document.getElementById("d").textContent),$=i=>document.getElementById(i);
const h=s=>String(s??"").replace(/[&<>"']/g,c=>"&#"+c.charCodeAt(0)+";");
const norm=s=>s.normalize("NFD").replace(/[\u0300-\u036f]/g,"").toLowerCase().replace(/[^\p{L}\p{N}]/gu,"");
const nom=i=>D.j[i]||tr("Joueur retiré","Removed player"),jour=d=>d?new Date(d+"T12:00").toLocaleDateString(LOC,{day:"numeric",month:"short",year:"numeric"}):"";
const LOC=tr("fr-CA","en-CA"),PC=tr(" %","%"),MOTS={tournoi:["tournament","tournaments"],match:["match","matches"],joueur:["player","players"],victoire:["win","wins"],nulle:["draw","draws"],"soirée":["event","events"]};const rang=r=>EN?r+(r%100>10&&r%100<14?"th":["th","st","nd","rd"][r%10]||"th"):r==1?"1er":r+"e",pc=(v,t)=>t?Math.round(100*v/t)+PC:"–",s=(n,m)=>EN?n+" "+(MOTS[m]||[m,m+"s"])[+(n!=1)]:n+" "+m+(n>1?"s":"");
// Version anglaise : tr("français","english") dans la page, trd() pour les mots qui viennent des fichiers .txt.
const DICO={"À venir":"Coming soon","Premiers LQ":"First LQs",Londres:"London",Ronde:"Round",Finale:"Final",Autre:"Other",lundi:"Monday",mardi:"Tuesday",mercredi:"Wednesday",jeudi:"Thursday",vendredi:"Friday",samedi:"Saturday",dimanche:"Sunday",janvier:"January","février":"February",mars:"March",avril:"April",mai:"May",juin:"June",juillet:"July","août":"August",septembre:"September",octobre:"October",novembre:"November","décembre":"December"};
const trd=x=>EN?String(x??"").replace(/dès le (\d+)(?:er)? (\p{L}+)/gu,(m,j,n)=>DICO[n]?`from ${DICO[n]} ${j}`:m).replace(/À venir|Premiers LQ|\p{L}+/gu,m=>DICO[m]||m):x;
if(EN){for(const e of D.dlc||[])e[1]=trd(e[1]);for(const i of D.inv||[]){if(i[0]=="À venir")i[0]=trd(i[0]);i[2]=trd(i[2])}for(const n of D.nv||[])if(n.en)[n.titre,n.texte]=n.en;else n.fr=1}
D.t.sort((a,b)=>(b[1]||"").localeCompare(a[1]||""));
const QC=D.t.filter(t=>!t[8]),nb=QC.reduce((a,t)=>a+t[5].length,0);
const nM={},nT={},nC={},nV={},nP={};for(const t of D.t){if(t[6])for(const r of t[4])if(r[1]==1)nC[r[0]]=(nC[r[0]]||0)+1;const la=new Set(t[4].map(r=>r[0]));for(const m of t[5])for(const i of [m[0],m[1]]){la.add(i);nM[i]=(nM[i]||0)+1;if(m[2]){const w=m[m[2]-1]==i?nV:nP;w[i]=(w[i]||0)+1}}for(const i of la)nT[i]=(nT[i]||0)+1}
// Win rate : victoires / (victoires + défaites), comme sur les fiches. Sous MIN_WR matchs, quelques bonnes soirées suffiraient pour être premier.
const MIN_WR=100,nW={};for(const i in nM)if(nM[i]>=MIN_WR)nW[i]=(nV[i]||0)/((nV[i]||0)+(nP[i]||0)||1);
const palmares=(titre,c,mot,note="")=>{const l=Object.entries(c).filter(x=>D.j[x[0]]).sort((a,b)=>b[1]-a[1]||nom(a[0]).localeCompare(nom(b[0]))).slice(0,10);return `<section class="carte"><h2${note?' class="wr"':""}>${titre}${note&&` <small>${note}</small>`}</h2>${l.length||note?"":tr("Aucun Set Championship dans la période importée pour l’instant.","No Set Championships in the imported period yet.")}<table>${l.map(([i,n])=>{const p=1+l.filter(x=>x[1]>n).length;return `<tr><td class="n"><b class="r r${p}">${rang(p)}</b></td><td class="qui"><a href="#j${i}">${h(nom(i))}</a></td><td class="n">${mot?s(n,mot):(100*n).toLocaleString(LOC,{minimumFractionDigits:1,maximumFractionDigits:1})+PC}</td></tr>`}).join("")}</table></section>`};
$("pied").textContent=`${s(QC.length,"tournoi")}${tr(" du Québec"," in Quebec")}, ${s(nb,"match")}, ${tr("du","from")} ${jour(D.debut)} ${tr("au","to")} ${jour(D.maj)}. ${tr("Site de fans, non affilié à Disney ni à Ravensburger. Les résultats viennent du Play Hub et peuvent contenir des erreurs.","Fan site, not affiliated with Disney or Ravensburger. Results come from the Play Hub and may contain errors.")}`;
const vague='<svg class="vague" viewBox="0 0 1440 70" preserveAspectRatio="none" aria-hidden="true"><path fill="#eef1f9" d="M0 38C180 4 330 6 520 32s330 38 520 12 290-34 400-14v40H0z"/></svg>';
const AV=(D.av?D.av.t:[]).filter(e=>new Date(e.debut)>new Date(Date.now()-36e5));
const quand=(e,o)=>new Date(e.debut).toLocaleString(LOC,{timeZone:e.fuseau,...o});
const lignesAv=l=>`<div class="defile"><table class="avt"><tr><th>Date</th><th${tr(">Tournoi<",">Tournament<")}/th><th${tr(">Inscrits<",">Registered<")}/th><th${tr(">Prix<",">Price<")}/th></tr>${l.map(e=>{const plein=e.places&&e.inscrits>=e.places;return `<tr><td class="n"><b>${quand(e,{weekday:"short",day:"numeric",month:"short"})}</b><br><span class="gris">${quand(e,{hour:"numeric",minute:"2-digit"})}</span></td><td class="av"><a href="https://tcg.ravensburgerplay.com/events/${+e.id}" target="_blank" rel="noopener">${h(e.nom)}</a><br><span class="gris">${h([e.magasin,e.ville].filter(Boolean).join(", "))}${e.km!=null?`${tr(" · environ "," · about ")}${Math.round(e.km)} km`:""}</span></td><td class="n">${e.inscrits??"–"}${e.places?" / "+e.places:""}${plein?'<br><span class="plein"'+tr(">Complet<",">Full<")+'/span>':""}</td><td class="n">${e.prix?(e.prix/100).toLocaleString(LOC,{style:"currency",currency:"CAD"}):"–"}</td></tr>`}).join("")}</table></div>`;
function boutiques(){const B=new Map;for(const t of QC){const k=norm(t[2]||"");if(!k)continue;if(!B.has(k))B.set(k,{noms:{},n:0,max:0,t:null});const b=B.get(k),j=Math.max(t[4].length,new Set(t[5].flatMap(m=>[m[0],m[1]])).size);b.n++;b.noms[t[2]]=(b.noms[t[2]]||0)+1;if(j>b.max){b.max=j;b.t=t}}
const L=[...B.values()].map(b=>({...b,nom:Object.entries(b.noms).sort((x,y)=>y[1]-x[1])[0][0]}));
const bloc=(titre,cle,mot,plus)=>{const l=L.filter(b=>b[cle]).sort((a,b)=>b[cle]-a[cle]||a.nom.localeCompare(b.nom)).slice(0,plus?10:40);return `<section class="carte"><h2>${titre}</h2><table>${l.map(b=>{const p=1+l.filter(x=>x[cle]>b[cle]).length;return `<tr><td class="n"><b class="r r${p}">${rang(p)}</b></td><td class="qui"><b>${h(b.nom)}</b>${plus?`<br><span class="gris">${h(b.t[0])}, ${jour(b.t[1])}</span>`:""}</td><td class="n">${s(b[cle],mot)}</td></tr>`}).join("")}</table></section>`};
return bloc(tr("Le plus gros tournoi","Biggest tournament"),"max","joueur",true)+bloc(tr("Le plus de tournois","Most tournaments"),"n","tournoi",false)}
// La liste de droite montre autant de boutiques qu'il faut pour finir à la même hauteur que celle de gauche.
function egalise(){const g=document.querySelector(".btq");if(!g)return;const [a,b]=g.children,T=b.querySelector("table"),l=[...T.rows];T.style.height="";l.forEach((x,i)=>x.hidden=i>=10);
if(a.offsetTop!=b.offsetTop)return;g.style.alignItems="start";const H=a.offsetHeight;for(let i=10;i<l.length;i++){l[i].hidden=false;if(b.offsetHeight>H){l[i].hidden=true;break}}
T.style.height=T.offsetHeight+Math.max(0,H-b.offsetHeight)+"px";g.style.alignItems=""}
addEventListener("resize",egalise);if(document.fonts)document.fonts.addEventListener("loadingdone",egalise);
function ranking(){$("tete").append($("f"));document.body.className="fiche";
$("m").innerHTML=`<section class="encre"><div class="c"><h1${tr(">Classement<",">Rankings<")}/h1><p>${tr("Les joueurs et les boutiques les plus actifs du Québec, depuis le ","Quebec’s most active players and stores since ")}${jour(D.debut)}.</p></div>${vague}</section><div class="c"><h2 class="rk">${tr("Classement des joueurs","Player rankings")}</h2><div class="rangs jou">${palmares(tr("Le plus de matchs joués","Most matches played"),nM,"match")}${palmares(tr("Le plus de tournois joués","Most tournaments played"),nT,"tournoi")}${palmares(tr("Meilleur win rate","Best win rate"),nW,"",`${tr(`Minimum ${MIN_WR} matchs, sans les nulles`,`Minimum ${MIN_WR} matches, draws excluded`)}`)}${palmares(tr("Le plus de Set Championships gagnés","Most Set Championships won"),nC,"victoire")}</div><h2 class="rk">${tr("Classement des boutiques","Store rankings")}</h2><div class="rangs btq">${boutiques()}</div></div>`;egalise();scrollTo(0,0)}
const SITES=[["Ravensburger Play Hub",tr("Inscriptions et résultats des tournois","Tournament registration and results"),"https://tcg.ravensburgerplay.com/","#e0304c"],["Disney Lorcana",tr("Site officiel du jeu","Official game site"),"https://disneylorcana.com/en/","#ffc83d"],["InkDecks",tr("Méta et decks de tournoi","Meta and tournament decks"),"https://inkdecks.com/","#d9a441"],["Duels.ink",tr("Jouer en ligne","Play online"),"https://duels.ink/","#a4abbd"],["Dreamborn.ink",tr("Construire ses decks","Build your decks"),"https://dreamborn.ink/","#8b6cf0"],["Elorcana",tr("Classement Elo des joueurs","Player Elo rankings"),"https://elorcana.com/","#f0994a"],["Lorcana Hunter",tr("Méta, decklists et tournois","Meta, decklists and tournaments"),"https://lorcanahunter.com/","#35a34a"],["Collectr",tr("Suivre la valeur de sa collection","Track your collection’s value"),"https://app.getcollectr.com/","#5bd0c8"],["TCGplayer",tr("Prix et achat de cartes","Card prices and shopping"),"https://www.tcgplayer.com/search/lorcana-tcg/product?productLineName=lorcana-tcg","#1a94d6"]];
// Spoilers : cartes du prochain set, ajoutées à la main dans spoilers.txt.
function spoilers(){$("tete").append($("f"));document.body.className="fiche";const S=D.sp||[];let c=null;
$("m").innerHTML=`<section class="encre"><div class="c"><h1>Spoilers</h1><p>${tr("Les cartes déjà dévoilées d’Into the Inkdark. En boutique dès le 5 février, partout le 12 février 2027.","The Into the Inkdark cards revealed so far. In local game stores from February 5, everywhere on February 12, 2027.")}</p></div>${vague}</section><div class="c"><section class="carte rep"><fieldset class="encres"><legend>${tr("Couleur d’encre","Ink color")}</legend>${ENCRES.map((x,i)=>`<button type="button" data-i="${i}" aria-pressed="false">${goutte(i)}${x[0]}</button>`).join("")}</fieldset><ul class="spo" id="spo" aria-live="polite"></ul></section></div>`;
const dessine=()=>{const l=S.filter(x=>c==null||x[1].includes(c));$("spo").innerHTML=l.map(x=>`<li><button type="button" data-z="${h(x[3])}" aria-label="${tr("Agrandir ","Enlarge ")}${h(x[0])}"><img src="spoilers/${h(x[3])}" ${tr(`alt="Carte `,`alt="Card: `)}${h(x[0])}" loading="lazy"></button><b>${x[1].map(goutte).join("")}${h(x[0])}</b><span class="gris">${h(x[2])}</span></li>`).join("")||"<li>"+tr("Aucune carte de cette couleur pour l’instant.","No cards in this color yet.")+"</li>"};if(!S.length){document.querySelector(".rep").innerHTML=""+tr("<h2>Premières cartes à venir</h2><p>Le Lorecast spécial sur Into the Inkdark est le mardi 12 janvier à 12 h 30, heure du Québec. Les cartes dévoilées seront ajoutées ici.</p>","<h2>First cards coming soon</h2><p>The special Into the Inkdark Lorecast is on Tuesday, January 12 at 12:30 p.m. Quebec time. Revealed cards will be added here.</p>")+"";return scrollTo(0,0)}dessine();
document.querySelector(".encres").onclick=e=>{const b=e.target.closest("button");if(!b)return;c=c==b.dataset.i?null:+b.dataset.i;document.querySelectorAll(".encres button").forEach(x=>x.setAttribute("aria-pressed",x.dataset.i==c&&c!=null));dessine()};
$("spo").onclick=e=>{const b=e.target.closest("[data-z]");if(!b)return;let z=$("zoom");if(!z){z=document.createElement("dialog");z.id="zoom";z.onclick=()=>z.close();document.body.append(z)}z.innerHTML=`<img src="spoilers/${h(b.dataset.z)}" alt="${h(b.firstChild.alt)}">`;z.showModal()};scrollTo(0,0)}
function sites(){$("tete").append($("f"));document.body.className="fiche";
$("m").innerHTML=`<section class="encre"><div class="c"><h1${tr(">Sites Lorcana<",">Lorcana Sites<")}/h1><p>${tr("Tous les sites utiles, à un clic. Chaque site s’ouvre dans un nouvel onglet.","All the useful sites, one click away. Each site opens in a new tab.")}</p></div>${vague}</section><div class="c"><ul class="sites rep">${SITES.map(([n,d,u,c])=>`<li><a href="${h(u)}" target="_blank" rel="noopener" style="--c:${c}"><b>${n}</b><span>${d}</span></a></li>`).join("")}</ul></div>`;scrollTo(0,0)}
// Carte : Leaflet, chargé seulement sur les pages de tournois à venir. Fond de carte OpenStreetMap.
let leaflet;
const chargeCarte=()=>leaflet??=new Promise((ok,non)=>{const u="https://cdn.jsdelivr.net/npm/leaflet@1.9.4/dist/leaflet",c=document.createElement("link"),j=document.createElement("script");
c.rel="stylesheet";c.href=u+".css";c.integrity="sha256-p4NxAoJBhIIN+hmNHrzRCf9tD/miZyoHS5obTRR9BMY=";j.src=u+".js";j.integrity="sha256-20nQCchB9co0qIjJZRGuk2/Z9VM+kNiyxNV1lvTlZBo=";c.crossOrigin=j.crossOrigin="";
let n=0;c.onload=j.onload=()=>{if(++n==2)ok()};c.onerror=j.onerror=()=>{leaflet=null;non()};document.head.append(c,j)});
// Fond de carte OpenFreeMap (gratuit, sans clé), recoloré. En cas de panne : tuiles OpenStreetMap.
let fond,ouverte,calque;const nuit=()=>document.documentElement.classList.contains("sombre");
const script=(u,i)=>new Promise((ok,non)=>{const j=document.createElement("script");j.src="https://cdn.jsdelivr.net/npm/"+u;j.integrity=i;j.crossOrigin="";j.onload=ok;j.onerror=non;document.head.append(j)});
const couleurs=s=>{const n=nuit(),c=(jour,soir)=>n?soir:jour;for(const l of s.layers){const i=l.id,met=(k,v)=>{(l.paint??={})[k]=v};
if(l.type=="background")met("background-color",c("#c0f2d5","#1b2740"));
else if(l.type=="fill"){if(l.paint)delete l.paint["fill-pattern"];if(/^water/.test(i))met("fill-color",c("#83d7ea","#0d1830"));else if(/wood|park/.test(i)){met("fill-color",c("#aeeec9","#1c3040"));met("fill-opacity",.8)}else if(/grass|cemetery/.test(i))met("fill-color",c("#b8f0cf","#1c2d40"));else if(/^landuse/.test(i)){met("fill-color",c("#f4eee2","#27334f"));met("fill-opacity",.8)}else if(n){met("fill-color","#27334f");met("fill-outline-color","#34416a")}}
else if(l.type=="line"){const b=/casing/.test(i);if(/^waterway/.test(i))met("line-color",c("#83d7ea","#0d1830"));else if(/^boundary/.test(i))met("line-color",c("#3c4a5c","#8b97b8"));else if(/^(highway|bridge|tunnel).*(motorway|trunk|primary)/.test(i))met("line-color",b?c("#7f93bd","#2a365a"):c("#9fb3d6","#5b6da3"));else if(/^(highway|bridge|tunnel).*(secondary|link)/.test(i))met("line-color",b?c("#a9b9d6","#2a365a"):c("#c3d0e6","#435182"));else if(n)met("line-color",b?"#232e4c":"#34416a")}
else if(l.type=="symbol"){if(/^label/.test(i)){(l.layout??={})["text-field"]=["coalesce",["get",tr("name:fr","name:en")],["get","name"]];met("text-color",c("#1f2937","#e6eaf5"));met("text-halo-color",c("#fff","#131b31"));met("text-halo-width",1.4)}else if(n&&!/shield/.test(i)){met("text-color",/water/.test(i)?"#7f9ad0":"#b4bfd8");met("text-halo-color","#131b31")}}}
if(!document.documentElement.classList.contains("noir"))return s;
const N={"#1b2740":"#1a1a1a","#0d1830":"#000000","#1c3040":"#202020","#1c2d40":"#1e1e1e","#27334f":"#292929","#34416a":"#363636","#2a365a":"#111111","#5b6da3":"#636363","#435182":"#4a4a4a","#232e4c":"#222222","#131b31":"#000000","#7f9ad0":"#8a8a8a","#8b97b8":"#8c8c8c","#b4bfd8":"#b0b0b0"};
return JSON.parse(JSON.stringify(s).replace(/#[0-9a-f]{6}/g,x=>N[x]||x))};
const chargeFond=()=>fond??=(async()=>{if(!document.createElement("canvas").getContext("webgl2"))throw 0;
const st=fetch("https://tiles.openfreemap.org/styles/bright").then(r=>r.ok?r.json():Promise.reject());st.catch(()=>{});
await script("maplibre-gl@5.24.2/dist/maplibre-gl.js","sha256-6ZgdNFWrBbxJPxG37BYUjURFM1ci3B9I7/uKvM+Jbbk=");await script("@maplibre/maplibre-gl-leaflet@0.1.4/leaflet-maplibre-gl.js","sha256-Hmz4yz61/ZCYeaob82o4P7UGyaWy27+rq85lopTdH8s=");return st})();
const bulle=l=>`<b>${h([l[0].magasin,l[0].ville].filter(Boolean).join(", "))}</b>${l.map(e=>`<div><a href="https://tcg.ravensburgerplay.com/events/${+e.id}" target="_blank" rel="noopener">${h(e.nom)}</a>${quand(e,{weekday:"short",day:"numeric",month:"short"})}, ${quand(e,{hour:"numeric",minute:"2-digit"})}<br>${e.inscrits??"–"}${e.places?" / "+e.places:""} ${tr("inscrits","registered")}${e.places&&e.inscrits>=e.places?' <span class="plein"'+tr(">Complet<",">Full<")+'/span>':""}</div>`).join("")}`;
// Weekly Play : une soirée par boutique et par jour, avec sa prochaine date.
const JOURS=tr(["Lundi","Mardi","Mercredi","Jeudi","Vendredi","Samedi","Dimanche"],["Monday","Tuesday","Wednesday","Thursday","Friday","Saturday","Sunday"]),prixWp=e=>e.prix?(e.prix/100).toLocaleString(LOC,{style:"currency",currency:"CAD"}):"–",heureWp=e=>quand(e,{hour:"numeric",minute:"2-digit"}),lienWp=(e,t)=>e.id||e.lien?`<a href="${e.id?"https://tcg.ravensburgerplay.com/events/"+ +e.id:h(e.lien)}" target="_blank" rel="noopener">${h(t)}</a>`:`<b>${h(t)}</b>`;
const WP=(D.av&&D.av.h||[]).map(x=>{const d=x.d.find(d=>new Date(d[0])>new Date(Date.now()-36e5));return d&&new Date(d[0])<new Date(Date.now()+21*864e5)&&{...x,debut:d[0],id:d[1],prix:d[2],nom:x.format||"Weekly Play"}}).filter(Boolean);
const bulleWp=l=>`<b>${h([l[0].magasin,l[0].ville].filter(Boolean).join(", "))}</b>${l.map(e=>`<div>${lienWp(e,`${JOURS[e.jour]}, ${heureWp(e)}`)}${h(e.format||"")}${e.prix?", "+prixWp(e):""}</div>`).join("")}`;
const ligneWp=(e,j)=>`<li><b>${heureWp(e)}</b><span class="wq">${lienWp(e,e.magasin)}<span class="gris">${j?JOURS[e.jour]+", ":""}${h(e.ville)}${e.km!=null?`${tr(" · environ "," · about ")}${Math.round(e.km)} km`:""}</span></span><span class="wf">${h(e.format||tr("Format à confirmer","Format to be confirmed"))}</span><span class="wp-p">${prixWp(e)}</span><span class="wn gris">${tr("Prochaine : ","Next: ")}${quand(e,{day:"numeric",month:"short"})}</span></li>`;
const lignesWp=(l,tri)=>tri=="jour"?JOURS.map((n,i)=>{const x=l.filter(e=>e.jour==i);return x.length?`<h2 class="wpj">${n}</h2><ul class="wp">${x.map(e=>ligneWp(e)).join("")}</ul>`:""}).join(""):`<ul class="wp">${l.map(e=>ligneWp(e,1)).join("")}</ul>`;
function prochains(genre){const lq=genre=="LQ",wp=genre=="WP",liste=wp?WP:AV.filter(e=>e.type==genre);let jour=-1;$("tete").append($("f"));document.body.className="fiche";
$("m").innerHTML=`<section class="encre"><div class="c"><h1>${wp?"Weekly Play":lq?"Local Qualifiers":"Set Championships"}</h1><p>${wp?tr("Où jouer à Lorcana chaque semaine au Québec.","Where to play Lorcana every week in Quebec."):`${tr("Les prochains ","Upcoming ")}${lq?"Local Qualifiers (LQ)":"Set Championships"}${tr(" annoncés au Québec sur le Play Hub."," announced in Quebec on the Play Hub.")}`}</p></div>${vague}</section><div class="c"><section class="carte rep"><div id="carte" role="region" aria-label="${tr("Carte des tournois","Tournament map")}"></div>${wp?`<div class="jours" role="group" aria-label="${tr("Jour de la semaine","Day of the week")}">${[tr("Tous","All"),...JOURS].map((n,i)=>`<button type="button" data-j="${i-1}" aria-pressed="${!i}"${i&&!WP.some(e=>e.jour==i-1)?" disabled":""}>${n}</button>`).join("")}</div>`:""}<div class="filtres"></div><p class="gris" id="combien" aria-live="polite"></p><div id="av"></div></section></div>`;
const CP=D.av&&D.av.cp||{},geo=Object.keys(CP).length>0,sel=(id,o)=>`<select id="${id}">${o.map(([v,n])=>`<option value="${v}">${n}</option>`).join("")}</select>`;
$("m").querySelector(".filtres").innerHTML=(geo?`<label class="f-cp"${tr(">Code postal<",">Postal code<")}input id="cp" placeholder="H2G 2J8" maxlength="7" autocomplete="postal-code" aria-describedby="combien"></label><label>Distance${sel("km",[["",tr("Toutes","All")],[25,"25 km"],[50,"50 km"],[100,"100 km"],[250,"250 km"]])}</label>`:"")+`<label>${tr("Trier par","Sort by")}${sel("tri",[wp?["jour",tr("Jour","Day")]:["date","Date"],...(geo?[["km","Distance"]]:[]),["prix",tr("Prix","Price")],...(wp?[]:[["libre",tr("Places libres","Open spots")]])])}</label><label class="f-ou">${tr("Magasin ou ville","Store or city")}<input id="ou" type="search" ${tr(`placeholder="Tous"`,`placeholder="All"`)} autocomplete="off"></label>`;
const dist=(a,b,c,d)=>{const r=Math.PI/180,x=Math.sin((c-a)*r/2)**2+Math.cos(a*r)*Math.cos(c*r)*Math.sin((d-b)*r/2)**2;return 12742*Math.asin(Math.sqrt(x))};
let carte,points,montres=[];
const epingles=()=>{if(!carte)return;points.clearLayers();const lieux={};
montres.filter(e=>e.lat!=null&&e.lon!=null).forEach(e=>(lieux[[(+e.lat).toFixed(4),(+e.lon).toFixed(4)]]??=[]).push(e));
const v=Object.values(lieux),icone=L.divIcon({className:"epingle",iconSize:[30,40],iconAnchor:[15,39],popupAnchor:[0,-34],html:'<svg width="30" height="40" viewBox="0 0 30 40" aria-hidden="true"><path fill="#0288d1" stroke="#fff" stroke-width="2" d="M15 1C7 1 1 7 1 15c0 10 14 24 14 24s14-14 14-24C29 7 23 1 15 1z"/><circle cx="15" cy="15" r="5" fill="#fff"/></svg>'});
v.forEach(l=>{const m=[l[0].magasin,l[0].ville].filter(Boolean).join(", ");L.marker([l[0].lat,l[0].lon],{icon:icone,title:m,alt:m,riseOnHover:true}).bindPopup((wp?bulleWp:bulle)(l),{maxWidth:270}).addTo(points)});
if(v.length)carte.fitBounds(v.map(l=>[l[0].lat,l[0].lon]),{paddingTopLeft:[30,50],paddingBottomRight:[30,20],maxZoom:12,animate:false});else carte.setView([46.3,-72.6],7)};
const dessine=()=>{const brut=geo?$("cp").value.toUpperCase().replace(/[^A-Z0-9]/g,""):"",p=CP[brut.slice(0,3)],libre=e=>e.places?e.places-(e.inscrits||0):-1e9;
const q=norm($("ou").value),rayon=geo?$("km").value:"",max=p&&rayon,tri=$("tri").value;
const l=liste.filter(e=>jour<0||e.jour==jour).filter(e=>!q||norm([e.nom,e.magasin,e.ville].join(" ")).includes(q)).map(e=>({...e,km:p&&e.lat!=null&&e.lon!=null?dist(p[0],p[1],e.lat,e.lon):null})).filter(e=>!max||e.km!=null&&e.km<=+max);
const cle={date:()=>0,jour:e=>e.jour*1e4+ +quand(e,{hour:"2-digit",hour12:false}).replace(/\D/g,"")*100+ +quand(e,{minute:"2-digit"}).replace(/\D/g,""),km:e=>e.km??1e9,prix:e=>e.prix||1e9,libre:e=>-libre(e)}[tri];l.sort((a,b)=>cle(a)-cle(b)||a.debut.localeCompare(b.debut));
const avis=p?"":brut.length>2?tr("Code postal inconnu : essaie un code du Québec ou d’Ottawa.","Unknown postal code: try one from Quebec or Ottawa."):rayon?`${tr(`Entre ton code postal pour voir les tournois à ${rayon} km ou moins.`,`Enter your postal code to see tournaments within ${rayon} km.`)}`:tri=="km"?tr("Entre ton code postal pour trier par distance.","Enter your postal code to sort by distance."):"";
montres=l;epingles();
$("combien").innerHTML=(avis?`<span class="plein">${avis}</span><br>`:"")+`${l.length} ${tr("sur","of")} ${s(liste.length,wp?"soirée":"tournoi")}${max?`${tr(`, à ${rayon} km ou moins de ${brut.slice(0,3)}`,` within ${rayon} km of ${brut.slice(0,3)}`)}`:""}`;
$("av").innerHTML=(l.length?wp?lignesWp(l,tri):lignesAv(l):`<p>${!D.av?tr("La liste n’est pas disponible pour l’instant. Réessaie plus tard.","The list is not available right now. Try again later."):liste.length?tr("Aucun tournoi ne correspond. Agrandis la distance ou enlève un filtre.","No matching tournaments. Increase the distance or remove a filter."):tr("Aucun tournoi annoncé pour l’instant.","No tournaments announced yet.")}</p>`)+(D.av?`<p class="gris">${wp?tr("Soirées","Events"):tr("Inscriptions","Registrations")}${tr(" en date du "," as of ")}${new Date(D.av.maj).toLocaleString(LOC,{timeZone:"America/Toronto",day:"numeric",month:"long",hour:"numeric",minute:"2-digit"}).replace(/\.$/,"")}. ${wp?tr("Une boutique peut annuler ou déplacer une soirée : clique sur son nom pour confirmer. Un tiret veut dire que le prix n’est pas indiqué.","A store may cancel or move an event: click its name to confirm. A dash means the price is not listed."):tr("Clique sur un tournoi pour voir les places à jour et t’inscrire.","Click a tournament to see current spots and register.")}${geo?''+tr(" Les distances sont à vol d’oiseau, à partir du secteur postal ("," Distances are as the crow flies, from the postal area (")+'<a href="https://www.geonames.org/">GeoNames</a>).':""}</p>`:"")};
$("m").querySelector(".filtres").oninput=dessine;if(wp)$("m").querySelector(".jours").onclick=ev=>{const b=ev.target.closest("button");if(!b)return;jour=+b.dataset.j;$("m").querySelectorAll(".jours button").forEach(x=>x.setAttribute("aria-pressed",x==b));dessine()};dessine();scrollTo(0,0);
const boite=$("carte");if(!liste.some(e=>e.lat!=null&&e.lon!=null))boite.remove();else chargeCarte().then(()=>{if(!boite.isConnected)return;
if(ouverte)ouverte.remove();ouverte=carte=L.map(boite,{maxZoom:18});carte.attributionControl.setPrefix('<a href="https://leafletjs.com">Leaflet</a>');points=L.layerGroup().addTo(carte);
epingles();const ma=carte;
chargeFond().then(s=>{if(ouverte==ma)calque=L.maplibreGL({style:couleurs(structuredClone(s))}).addTo(ma)}).catch(()=>{fond=null;if(ouverte==ma)L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png",{maxZoom:18,attribution:'© <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>'}).addTo(ma)})}).catch(()=>boite.remove())}
// DLC : classement final du Play Hub, recherche par nom et par couleurs du deck.
const ENCRES=[["Amber","#f2a900"],["Amethyst","#8b4fc0"],["Emerald","#2e9a45"],["Ruby","#d6283f"],["Sapphire","#1e8fd0"],["Steel","#8994a3"]],classements={};
const goutte=i=>`<svg class="gt" viewBox="0 0 20 26" aria-hidden="true"><path fill="${ENCRES[i][1]}" d="M10 0C7 7 1 11 1 17a9 9 0 0 0 18 0C19 11 13 7 10 0z"/></svg>`;
const boutons=(e,j)=>(j[9]?`<button type="button" class="vd" data-deck="${j[1]}" aria-label="${tr("Deck de ","Deck: ")}${h(j[2])}">Deck</button>`:"")+(e[4]&&j[1]?`<button type="button" class="vd" data-matchs="${j[1]}" aria-label="${tr("Matchs de ","Matches: ")}${h(j[2])}"${tr(">Matchs<",">Matches<")}/button>`:"");
const ouvre=(ev,e,J)=>{const b=ev.target.closest("[data-deck],[data-matchs]");if(!b)return;const j=J.find(j=>j[1]==(b.dataset.deck||b.dataset.matchs));b.dataset.deck?montreDeck(e,j,J):montreMatchs(e,j,J)};
const noteEncres=(j,l)=>{const c=j[8],n=[...c].map(c=>ENCRES[c][0]).join(" / ");return c?`<span class="ink" title="${n}"><span${l?' style="min-width:0"':""}${j[10]?` role="img" aria-label="${n}"`:""}>${[...c].map(goutte).join("")}</span>${j[10]?h(trd(j[10])):n}</span>`:""};
// Fenêtre partagée par les decks et les matchs. Renvoie la fonction qui la remplit, ou faux si une autre a été ouverte depuis.
function fenetre(titre,e,j,J){let f=$("deck");if(!f){f=document.createElement("dialog");f.id="deck";f.setAttribute("aria-labelledby","dt");document.body.append(f)}
f.onclick=ev=>{if(ev.target==f||ev.target.closest(".fermer"))f.close();else ouvre(ev,e,J)};f.classList.toggle("large",titre=="Best of");const jeton=f.jeton={};
const remplir=x=>{if(f.jeton!=jeton)return false;f.innerHTML=`<div><button type="button" class="fermer" ${tr(`aria-label="Fermer"`,`aria-label="Close"`)}>×</button><h2 id="dt">${titre=="Best of"?"Best of "+[...j[8]].map(c=>ENCRES[c][0]).join(" "):EN?h(j[2])+"’s "+(titre=="Deck"?"deck":"matches"):titre+" de "+h(j[2])}</h2><p class="gris infos"><span>${titre=="Best of"?h(j[2])+", ":""}${h(e[1])}, ${rang(j[0])}</span>${noteEncres(j,1)}</p>${x}</div>`;return true};
remplir("<p>"+tr("Chargement…","Loading…")+"</p>");if(!f.open)f.showModal();f.scrollTop=0;return remplir}
const fichiers={},charge=n=>fichiers[n]??=fetch(`dlc/${n}.json`).then(r=>r.ok?r.json():Promise.reject()).catch(x=>{delete fichiers[n];throw x}),panne="<p>"+tr("Les données n’ont pas pu être chargées. Ferme cette fenêtre et réessaie.","The data could not be loaded. Close this window and try again.")+"</p>";
async function montreMatchs(e,j,J){const remplir=fenetre("Matchs",e,j,J);let d;try{d=await charge(e[0]+"-matchs")}catch{return remplir(panne)}
const qui=new Map(J.map(x=>[x[1],x])),moi=j[1],l=d.m.filter(m=>m[1]==moi||m[2]==moi);
remplir(l.length?`<table class="ma"><tr><th${tr(">Ronde<",">Round<")}/th><th${tr(">Adversaire<",">Opponent<")}/th><th>${J.some(x=>x[10])?tr("Son archétype","Their archetype"):tr("Ses couleurs","Their colors")}</th><th>Score</th><th></th></tr>${l.map(([r,a,b,i,g,p])=>{const A=a==moi,o=qui.get(A?b:a),seul=i>2,v=i==3||i==(A?1:2),n=i==0,c=n?"e":v?"v":"d";
return `<tr><td class="n ro">${trd(d.r[r])}</td><td class="av2">${seul?`<span class="gris">${i==3?"Bye":tr("Sans adversaire","No opponent")}</span>`:o&&o[1]?`<button type="button" class="lien" data-matchs="${o[1]}">${h(o[2])}</button> <span class="gris">${rang(o[0])}</span>`:tr("Joueur retiré","Removed player")}</td><td class="n">${!seul&&o?noteEncres(o):""}</td><td class="n sc"><span class="res ${c}" title="${n?tr("Nulle","Draw"):v?tr("Victoire","Win"):tr("Défaite","Loss")}">${n?tr("N","D"):v?tr("V","W"):tr("D","L")}</span>${seul?"":v||n?`${g} – ${p}`:`${p} – ${g}`}</td><td class="n">${!seul&&o&&o[9]?`<button type="button" class="vd" data-deck="${o[1]}" aria-label="${tr("Deck de ","Deck: ")}${h(o[2])}">Deck</button>`:""}</td></tr>`}).join("")}</table>${j[9]?`<div class="bas"><button type="button" class="vd" data-deck="${moi}">${tr(`Voir le deck de ${h(j[2])}`,`See ${h(j[2])}’s deck`)}</button></div>`:""}`:"<p>"+tr("Aucun match trouvé pour ce joueur.","No matches found for this player.")+"</p>")}
// Best of : image du deck le mieux classé de chaque paire de couleurs.
const srcBo=(e,c)=>`dlc/${e[0]}-bestof-${c}.webp`,nomBo=c=>[...c].map(c=>ENCRES[c][0]).join(" ");
function bestOf(){const L=(D.dlc||[]).filter(e=>(e[6]||[]).length);if(!L.length)return accueil();$("tete").append($("f"));document.body.className="fiche";
$("m").innerHTML=`<section class="encre"><div class="c"><h1>Best of</h1><p>${tr("Le deck le mieux classé de chaque combinaison de couleurs. Clique sur une image pour l’agrandir.","The highest-ranked deck of each color combination. Click an image to enlarge it.")}</p></div>${vague}</section><div class="c">${L.map((e,i)=>`<section class="carte bo${i?"":" rep"}"><h2>${h(e[1])}</h2><div class="bol" data-dlc="${e[0]}">${tr("<p>Chargement…</p></div>","<p>Loading…</p></div>")}</section>`).join("")}</div>`;scrollTo(0,0);
for(const e of L){const b=document.querySelector(`[data-dlc="${e[0]}"]`);(classements[e[0]]??=fetch(`dlc/${e[0]}.json`).then(r=>r.ok?r.json():Promise.reject())).then(({j:J})=>{const l=e[6].map(([c,i])=>J.find(j=>j[1]==i&&j[8]==c)).filter(Boolean);
b.innerHTML=l.map(j=>`<button type="button" data-bo="${j[8]}"><img loading="lazy" alt="" src="${srcBo(e,j[8])}"><b>${[...j[8]].map(goutte).join("")} ${nomBo(j[8])}</b><span class="gris">${h(j[2])}, ${rang(j[0])}</span></button>`).join("");
b.onclick=ev=>{const x=ev.target.closest("[data-bo]");if(!x)return;const j=l.find(j=>j[8]==x.dataset.bo);fenetre("Best of",e,j,J)(`<img class="boi" alt="${tr(`Deck ${nomBo(j[8])} de ${h(j[2])}, cartes et nombre de copies`,`${h(j[2])}’s ${nomBo(j[8])} deck, cards and number of copies`)}" src="${srcBo(e,j[8])}"><div class="bas"><button type="button" class="voir" data-deck="${j[1]}">${tr("Voir la liste","See the list")}</button>${e[4]?`<button type="button" class="vd" data-matchs="${j[1]}">${tr("Voir les matchs","See the matches")}</button>`:""}</div>`)}}).catch(()=>{delete classements[e[0]];b.innerHTML="<p>"+tr("Les decks n’ont pas pu être chargés. Recharge la page pour réessayer.","The decks could not be loaded. Reload the page to try again.")+"</p>"})}}
const GENRES=tr(["Personnages","Actions","Chansons","Objets","Lieux"],["Characters","Actions","Songs","Items","Locations"]);
async function montreDeck(e,j,J){const remplir=fenetre("Deck",e,j,J);let d;try{d=await charge(e[0]+"-decks")}catch{return remplir(panne)}
const l=(d.d[j[1]]||[]).map(([i,n])=>[n,...d.c[i]]).sort((a,b)=>a[3]-b[3]||a[1].localeCompare(b[1])),total=x=>x.reduce((a,c)=>a+c[0],0);
if(!remplir(`<div class="cartes">${GENRES.map((g,i)=>{const x=l.filter(c=>c[2]==i);return x.length?`<h3>${g} (${total(x)})</h3><ul>${x.map(c=>`<li><b>${c[0]}</b><span lang="en">${h(c[1])}</span></li>`).join("")}</ul>`:""}).join("")}</div><p class="gris">${total(l)}${tr(" cartes</p>"," cards</p>")}<div class="bas"><button type="button" class="voir" id="copie">${tr("Copier la liste","Copy the list")}</button>${e[4]?`<button type="button" class="vd" data-matchs="${j[1]}">${tr("Voir les matchs","See the matches")}</button>`:""}</div>`))return;
$("copie").onclick=async()=>{try{await navigator.clipboard.writeText(l.map(c=>c[0]+" "+c[1]).join("\n"));$("copie").textContent=tr("Liste copiée","List copied")}catch{$("copie").textContent=tr("Copie impossible","Could not copy")}}}
addEventListener("hashchange",()=>{const f=$("deck");if(f&&f.open)f.close()});
function dlc(id){const L=D.dlc||[],e=L.find(x=>x[0]==id)||L[0];if(!e)return accueil();$("tete").append($("f"));document.body.className="fiche";
$("m").innerHTML=`<section class="encre"><div class="c"><h1>${h(e[1])}</h1><p>${tr("Classement final de ","Final standings of ")}${e[3].toLocaleString(LOC)}${tr(" joueurs, "," players, ")}${jour(e[2])}.</p></div>${vague}</section><div class="c"><section class="carte rep"><div class="filtres"><label class="f-ou"${tr(">Tournoi<",">Tournament<")}select id="dq">${L.map(x=>`<option value="${x[0]}"${x==e?" selected":""}>${h(x[1])}</option>`).join("")}</select></label><label class="f-ou">${tr("Nom du joueur","Player name")}<input id="dn" type="search" placeholder="${tr("Chercher un nom","Search for a name")}" autocomplete="off"></label></div><fieldset class="encres"><legend>${tr("Couleurs du deck (1 ou 2)","Deck colors (1 or 2)")}</legend>${ENCRES.map((x,i)=>`<button type="button" data-i="${i}" aria-pressed="false">${goutte(i)}${x[0]}</button>`).join("")}</fieldset>${e[5]?`<div class="surink"><p>${tr("Le Play Hub ne publie pas les decks de ce tournoi. InkDecks en a une partie.","The Play Hub does not publish the decks from this tournament. InkDecks has some of them.")}</p><a class="vd" href="${h(e[5])}" target="_blank" rel="noopener">${tr("Voir les decks sur InkDecks","See the decks on InkDecks")}</a></div>`:""}${(e[6]||[]).length?`<div class="surink"><p>${tr("Le meilleur deck de chaque combinaison de couleurs, en images.","The best deck of each color combination, in pictures.")}</p><a class="vd" href="#best-of">${tr("Voir les best of","See the best of")}</a></div>`:""}<p class="gris" id="combien" aria-live="polite">${tr("Chargement du classement…","Loading the standings…")}</p><div id="dl"></div></section></div>`;
$("dq").onchange=()=>{location.hash="dlc-"+$("dq").value};scrollTo(0,0);
const boite=$("dl");let choix=[],max=50,J;
const dessine=()=>{if(!J)return;const q=norm($("dn").value),brut=$("dn").value.trim().toLowerCase(),l=J.filter(j=>(!brut||(q?norm(j[2]).includes(q):j[2].toLowerCase().includes(brut)))&&choix.every(c=>j[8].includes(c)));
const avec=J.filter(j=>j[8]).length;$("combien").textContent=`${s(l.length,"joueur")}${choix.length?`${tr(" en "," in ")}${choix.map(c=>ENCRES[c][0]).join(" / ")}${tr(`. Couleurs connues pour ${avec} joueurs sur ${J.length}`,`. Colors known for ${avec} of ${J.length} players`)}`:""}.`;
boite.innerHTML=l.length?`<div class="defile"><table class="dlc"><tr><th${tr(">Rang<",">Rank<")}/th><th${tr(">Joueur<",">Player<")}/th><th>${J.some(j=>j[10])?tr("Archétype","Archetype"):tr("Couleurs","Colors")}</th>${e[4]||J.some(j=>j[9])?"<th"+tr(">Détails<",">Details<")+"/th>":""}<th>Points</th><th${tr(">V – D – N<",">W – L – D<")}/th><th>OMW %</th><th>GW %</th><th>OGW %</th></tr>${l.slice(0,max).map(j=>`<tr><td class="n"><b class="r r${j[0]}">${rang(j[0])}</b></td><td class="qui">${D.j[j[1]]?`<a href="#j${j[1]}">${h(j[2])}</a>`:h(j[2])}</td><td class="n co">${noteEncres(j)||'<span class="gris">–</span>'}</td>${e[4]||J.some(j=>j[9])?`<td class="n de">${boutons(e,j)}</td>`:""}<td class="n pts">${j[3]}</td><td class="n">${h(j[4].split("-").join(" – "))}</td>${[5,6,7].map(k=>`<td class="n pct">${j[k].toLocaleString(LOC,{minimumFractionDigits:1})}</td>`).join("")}</tr>`).join("")}</table></div>${l.length>max?'<button class="plus">'+tr("Voir 100 joueurs de plus","See 100 more players")+'</button>':""}`:"<p>"+tr("Aucun joueur ne correspond. Enlève une couleur ou vérifie le nom.","No matching players. Remove a color or check the name.")+"</p>";
const b=boite.querySelector(".plus");if(b)b.onclick=()=>{max+=100;dessine()}};
$("dn").oninput=()=>{max=50;dessine()};
boite.onclick=ev=>ouvre(ev,e,J);
document.querySelector(".encres").onclick=ev=>{const b=ev.target.closest("button");if(!b)return;const c=b.dataset.i;choix=choix.includes(c)?choix.filter(x=>x!=c):[...choix,c].slice(-2);document.querySelectorAll(".encres button").forEach(x=>x.setAttribute("aria-pressed",choix.includes(x.dataset.i)));max=50;dessine()};
(classements[e[0]]??=fetch(`dlc/${e[0]}.json`).then(r=>r.ok?r.json():Promise.reject())).then(d=>{J=d.j;if(!boite.isConnected)return;if(!J.some(j=>j[8]))document.querySelector(".encres").innerHTML='<p class="gris" style="margin:0">'+tr("Le Play Hub ne publie pas les decks de ce tournoi : la recherche par couleur n’est pas disponible.","The Play Hub does not publish the decks from this tournament, so color search is not available.")+'</p>';dessine()}).catch(()=>{delete classements[e[0]];if(boite.isConnected)$("combien").textContent=tr("Le classement n’a pas pu être chargé. Recharge la page pour réessayer.","The standings could not be loaded. Reload the page to try again.")})}
// Matrix : taux de victoire entre les archétypes d'un DLC, en parties. Il faut les decks du tournoi pour connaître les archétypes.
const MATRIX=1323660,MIN_DECKS=20,MIN_PARTIES=20,RONDES_JOUR1=8;
function matrix(){const e=(D.dlc||[]).find(x=>x[0]==MATRIX);if(!e)return accueil();$("tete").append($("f"));document.body.className="fiche";
$("m").innerHTML=`<section class="encre"><div class="c"><h1>Matrix</h1><p>${tr("Ton deck gagne contre qui, et perd contre qui ?<br>D’après les matchs du ","Which decks do you beat, and which ones beat you?<br>Based on the matches from ")}${h(e[1])}.</p></div>${vague}</section><div class="c" id="mx"><section class="carte rep"><p>${tr("Chargement des matchs…","Loading the matches…")}</p></section></div>`;scrollTo(0,0);
const boite=$("mx");
Promise.all([charge(MATRIX+""),charge(MATRIX+"-matchs")]).then(([d,k])=>{if(!boite.isConnected)return;
const C=new Map,P={},G={},W={};let T=0;
for(const j of d.j)if(j[10]&&j[10]!="Autre"){const c=j[8]+"|"+j[10];P[c]=(P[c]||0)+1;T++;if(j[1])C.set(j[1],c)}
const plus=(o,c,v,t)=>{const x=o[c]??=[0,0];x[0]+=v;x[1]+=t};
for(const [,a,b,i,g,p] of k.m){const A=C.get(a),B=C.get(b),t=g+p;if(i>2||!A||!B||A==B||!t)continue;const va=i==2?p:g;plus(G,A+">"+B,va,t);plus(G,B+">"+A,t-va,t);plus(W,A,va,t);plus(W,B,t-va,t)}
const L=Object.keys(P).filter(c=>P[c]>=MIN_DECKS).sort((a,b)=>P[b]-P[a]);if(!L.length)throw 0;
const coul=c=>c.split("|")[0],noma=c=>h(c.split("|")[1]),enc=c=>[...coul(c)].map(x=>ENCRES[x][0]).join(" / "),gts=c=>`<span class="mxs">${[...coul(c)].map(goutte).join("")}</span>`;
const taux=(a,b)=>{const x=G[a+">"+b];return x&&x[1]>=MIN_PARTIES?Math.round(100*x[0]/x[1]):null};
const teinte=r=>r>=52?"cv":r>=45?"cj":"cr";
// Conversion : part des joueurs de chaque deck qui ont joué au moins une ronde du Day 2.
const jour2=new Set;for(const [q,a,b] of k.m)if(q>=RONDES_JOUR1){if(a)jour2.add(a);if(b)jour2.add(b)}
const N={};for(const [i,c] of C){const x=N[c]??=[0,0];x[0]++;if(jour2.has(i))x[1]++}
const moy=Math.round(100*jour2.size/d.j.length),conv=L.filter(c=>N[c]).map(c=>[c,100*N[c][1]/N[c][0]]).sort((a,b)=>b[1]-a[1]),haut=Math.max(...conv.map(x=>x[1]),1);
const conversion=jour2.size?`<section class="carte mxg mxj"><h2${tr(">Conversion au Day 2<",">Day 2 conversion<")}/h2><p class="gris">${tr("Le % des joueurs de chaque deck qui se sont rendus au Day 2. La moyenne du tournoi est de ","The % of each deck’s players who made it to Day 2. The tournament average is ")}${moy}${PC} (${jour2.size} ${tr("joueurs sur","of")} ${d.j.length.toLocaleString(LOC)}).</p><p class="mxl"><span><i class="cv"></i>${tr("Au-dessus de la moyenne","Above average")}</span><span><i class="cj"></i>${tr("Dans la moyenne","Average")}</span><span><i class="cr"></i${tr(">En dessous<",">Below average<")}/span></p><ul>${conv.map(([c,v])=>{const r=Math.round(v);return `<li><span title="${enc(c)}">${gts(c)}${noma(c)}</span><i><u class="${r>=moy+3?"cv":r>moy-4?"cj":"cr"}" style="width:${100*v/haut}%"></u></i><b>${r}${PC}</b><small class="gris">${N[c][1]} ${tr("sur","of")} ${N[c][0]}</small></li>`}).join("")}</ul></section>`:"";
const dessine=m=>{const l=L.filter(b=>b!=m).map(b=>[b,taux(m,b)]).filter(x=>x[1]!=null).sort((a,b)=>b[1]-a[1]),g=Math.round(100*W[m][0]/W[m][1]);
$("mf").innerHTML=`<div><h3>${noma(m)}</h3><p class="gris">${enc(m)}</p><b class="mxn">${g}${PC}</b><p${tr(">de parties gagnées<",">of games won<")}/p><p class="gris">${Math.round(100*P[m]/T)}${tr(" % des decks du tournoi","% of the tournament’s decks")}</p></div><ul class="mxb">${l.map(([b,r])=>`<li><span title="${enc(b)}">${gts(b)}${noma(b)}</span><i><u class="${teinte(r)}" style="width:${r}%"></u></i><b>${r}${PC}</b></li>`).join("")}</ul>`;
boite.querySelectorAll("[data-a]").forEach(x=>{const o=x.dataset.a==m;x.setAttribute("aria-pressed",o);const t=x.closest("tr");if(t)t.classList.toggle("ici",o)})};
const part=c=>Math.round(100*P[c]/T)+PC,bouton=(c,p)=>`<button type="button" data-a="${h(c)}" aria-label="${noma(c)}, ${enc(c)}${p?`, pick rate ${part(c)}`:""}">${gts(c)}${noma(c)}${p?`<span class="pick">${part(c)}</span>`:""}</button>`;
boite.innerHTML=`<section class="carte rep"><h2>${tr("Choisis un deck","Choose a deck")}</h2><div class="mxc">${L.map(c=>bouton(c)).join("")}</div><div class="mxf" id="mf" aria-live="polite"></div></section><section class="carte mxg"><div class="defile" tabindex="0" role="region" aria-label="${tr("Tous les matchups","All matchups")}"><table><thead><tr><td></td>${L.map(c=>`<th scope="col" title="${enc(c)}"><div>${gts(c)}${noma(c)}</div></th>`).join("")}</tr><tr class="pk"><td class="gris">Pick rate</td>${L.map(c=>`<td title="${tr("Pick rate de ","Pick rate: ")}${noma(c)} (${enc(c)})"><div>${part(c)}</div></td>`).join("")}</tr></thead><tbody>${L.map(a=>`<tr><th scope="row">${bouton(a,1)}</th>${L.map(b=>{const r=a==b?null:taux(a,b);return `<td class="${a==b?"cm0":r==null?"cx":teinte(r)}" title="${noma(a)} (${enc(a)}) ${tr("contre","vs.")} ${noma(b)} (${enc(b)})${a==b?tr(" : même deck",": same deck"):r==null?tr(" : pas assez de parties",": not enough games"):`${tr(" : ",": ")}${r}${PC}`}">${r==null?a==b?"":"–":r}</td>`}).join("")}</tr>`).join("")}</tbody></table></div><p class="gris">${tr("Seuls les archétypes les plus joués sont ici. Un tiret veut dire qu’il n’y a pas assez de parties pour donner un chiffre fiable.","Only the most played archetypes are shown. A dash means there are not enough games for a reliable number.")}</p><h2>${tr("Tous les matchups","All matchups")}</h2><p class="mxl"><span><i class="cv"></i${tr(">Bon<",">Good<")}/span><span><i class="cj"></i${tr(">Moyen<",">Even<")}/span><span><i class="cr"></i${tr(">Mauvais<",">Bad<")}/span></p><p class="gris">${tr("Lis de gauche à droite : le deck à gauche contre celui du haut, en % de parties gagnées. Le pick rate est la part des joueurs qui avaient ce deck.","Read from left to right: the deck on the left against the one at the top, in % of games won. The pick rate is the share of players who brought that deck.")}</p></section>${conversion}`;
boite.onclick=ev=>{const b=ev.target.closest("[data-a]");if(!b)return;dessine(b.dataset.a);if(b.closest("tr"))boite.scrollIntoView({block:"start"})};dessine(L[0])
}).catch(()=>{if(boite.isConnected)boite.innerHTML='<section class="carte rep"><p>'+tr("Les matchs n’ont pas pu être chargés. Recharge la page pour réessayer.","The matches could not be loaded. Reload the page to try again.")+'</p></section>'})}
function accueil(msg){$("tete").append($("f"));document.body.className="fiche";
if(msg){$("m").innerHTML=`<section class="encre"><div class="c"><h1${tr(">Recherche<",">Search<")}/h1></div>${vague}</section><div class="c"><section class="carte rep" aria-live="polite">${msg}</section></div>`;return scrollTo(0,0)}
const gagnants=QC.filter(t=>t[4].length>=8&&t[4].some(r=>r[1]==1&&D.j[r[0]])).slice(0,8),ac=D.ac||[],nv=D.nv||[],inv=D.inv||[];
const joueur=x=>{const [p,ps]=x.split("=").map(y=>y.trim()),q=norm(ps||p),l=q?Object.entries(D.j).filter(x=>norm(x[1])==q):[];return l.length==1?`<a href="#j${l[0][0]}">${h(p)}</a>`:`<b>${h(p)}</b>`};
$("m").innerHTML=`<section class="encre"><div class="c"><h1 class="titre-art">${tr("Lorcana, plus qu’un jeu, une communauté.","Lorcana: more than a game, a community.")}</h1><p>${tr("Les nouvelles du jeu et les derniers résultats du Québec.<br>Pour voir tes stats, écris ton pseudo du Play Hub en haut.","Game news and the latest results from Quebec.<br>To see your stats, enter your Play Hub username above.")}</p></div>${vague}</section><div class="c"><div class="deux actu"><section class="carte"><h2>${nv.length?tr("Actualités","News"):tr("Dans le monde","Around the world")}</h2>${nv.length?`<ul class="nouv">${nv.map(n=>`<li><h3><a href="#nouvelle-${n.id}">${h(n.titre)}</a></h3>${n.date?`<span class="gris">${jour(n.date)}</span>`:""}<p>${h(n.texte.split("\n")[0])}</p><a href="#nouvelle-${n.id}" aria-label="${tr("Lire : ","Read: ")}${h(n.titre)}">${tr("Lire la nouvelle","Read more")}</a></li>`).join("")}</ul>`:ac.length?`<ul class="nouv gros-titres">${ac.map(n=>`<li><a href="${h(n.lien)}" target="_blank" rel="noopener" lang="en">${h(n.titre)}</a><span class="gris">${h(n.source)}, ${jour(n.date)}</span></li>`).join("")}</ul><p class="gris leg">${tr("Articles en anglais. Chaque titre ouvre le site qui l’a publié.","Each headline opens the site that published it.")}</p>`:"<p>"+tr("Les nouvelles ne sont pas disponibles pour l’instant.","News is not available right now.")+"</p>"}<div class="lien-av"><a href="https://disneylorcana.com/en/news/" target="_blank" rel="noopener">${tr("Voir les nouvelles officielles de Disney Lorcana","See the official Disney Lorcana news")}</a></div></section><section class="carte"><h2>${tr("Derniers gagnants au Québec","Latest winners in Quebec")}</h2>${inv.length?'<p class="gris" style="margin:0 0 14px">'+tr("Joueurs invités à un championnat ou à un Local Qualifier (LQ).","Players invited to a championship or a Local Qualifier (LQ).")+'</p>':""}<ul class="nouv">${inv.length?inv.map(([p,v,t,d])=>`<li>${joueur(p)} <span class="r ${/^lq$/i.test(v)?"inlq":"nat"}">${h(v||"Invitation")}</span>${t||d?`<span class="gris">${h(t)}${t&&d?", ":""}${jour(d)}</span>`:""}</li>`).join(""):gagnants.map(t=>{const g=t[4].find(r=>r[1]==1)[0];return `<li><a href="#j${g}">${h(nom(g))}</a><span class="gris">${h(t[0])}<br>${h(t[2])}, ${jour(t[1])}, ${s(t[4].length,"joueur")}</span></li>`}).join("")}</ul></section></div></div>`;ajusteTitre()}
// Titre d'article sur une seule ligne, sauf si l'écran est trop étroit pour rester lisible.
function ajusteTitre(){const t=document.querySelector(".titre-art");if(!t)return;t.style.cssText="white-space:nowrap";const p=parseFloat(getComputedStyle(t).fontSize),n=Math.floor(p*Math.min(1,t.clientWidth/t.scrollWidth)*10)/10;t.style.cssText=n<26?"":`white-space:nowrap;font-size:${n}px`}
addEventListener("resize",ajusteTitre);document.fonts.ready.then(ajusteTitre);document.fonts.addEventListener("loadingdone",ajusteTitre);
function article(id){const n=(D.nv||[]).find(x=>x.id==id);if(!n)return accueil();$("tete").append($("f"));document.body.className="fiche";
$("m").innerHTML=`<section class="encre"><div class="c"><h1 class="titre-art">${h(n.titre)}</h1><p>${jour(n.date)}</p></div>${vague}</section><div class="c"><article class="carte rep article"${n.fr?' lang="fr"':""}>${n.fr?'<p class="gris" lang="en">This post is only available in French.</p>':""}${n.texte.split(/^## (.*)$/m).map((x,i)=>i%2?`<h2>${h(x)}</h2>`:x.trim()?`<p>${h(x.trim())}</p>`:"").join("")}<a href="#">${tr("Toutes les actualités","All news")}</a>${n.lien?`<a href="${h(n.lien)}"${n.lien.startsWith("https://lorcanaqc.github.io/")?"":' target="_blank" rel="noopener"'}>${tr("En savoir plus","Learn more")}</a>`:""}</article></div>`;ajusteTitre();scrollTo(0,0)}
function chercher(q){const n=norm(q);if(!n)return accueil();const t=Object.entries(D.j).map(([i,x])=>[i,x,norm(x)]);
let r=t.filter(x=>x[2]==n);if(!r.length)r=t.filter(x=>x[2].includes(n));
const mots=q.split(/[\s_.-]+/).map(norm).filter(x=>x.length>3);let proche=false;if(!r.length){r=t.filter(x=>mots.some(k=>x[2].includes(k)));proche=r.length>0}
if(r.length==1&&!proche)return void(location.hash="j"+r[0][0]);
accueil(r.length?`<h2>${proche?tr("Aucun résultat exact. Noms qui ressemblent","No exact match. Similar names"):tr("Plusieurs joueurs possibles","Several possible players")}</h2><ul class="choix">${r.slice(0,40).map(x=>`<li><a href="#j${x[0]}">${h(x[1])}</a> <span class="gris">${s(D.t.filter(t=>t[4].some(y=>y[0]==x[0])||t[5].some(y=>y[0]==x[0]||y[1]==x[0])).length,"tournoi")}</span></li>`).join("")}</ul>${r.length>40?"<p>"+tr("Écris un pseudo plus précis pour voir les autres.","Enter a more specific username to see the others.")+"</p>":""}`:`<p><strong>${tr(`Aucun joueur trouvé pour «&nbsp;${h(q)}&nbsp;».`,`No player found for “${h(q)}”.`)}</strong>${tr(" Le site contient "," The site covers ")}${s(D.t.length,"tournoi")}, ${tr("du","from")} ${jour(D.debut)} ${tr("au","to")} ${jour(D.maj)}${tr(". Si tu n’as joué dans aucun d’eux, tu n’apparais pas encore. Certains joueurs sont inscrits avec leur prénom et une initiale, comme «&nbsp;Alex B&nbsp;».",". If you haven’t played in any of them, you won’t appear yet. Some players are registered with their first name and an initial, like “Alex B”.")}</p>`)}
const tableau=l=>`<div class="defile"><table><tr><th${tr(">Tournoi<",">Tournament<")}/th><th>Date</th><th${tr(">Rang<",">Rank<")}/th><th${tr(">Bilan<",">Record<")}/th></tr>${l.map(([t,r,v,p,n])=>`<tr><td><b>${h(t[0])}</b>${t[8]?` <span class="r ext">${h(t[8])}</span>`:t[6]?' <span class="r r1">Set Championship</span>':""}<br><span class="gris">${h([t[2],t[3]].filter(Boolean).join(", "))}</span></td><td class="n">${jour(t[1])}</td><td class="n">${r?`<b class="r r${r}">${rang(r)}</b> ${tr("sur","of")} ${t[7]||t[4].length}`:"–"}</td><td class="n">${v} – ${p} – ${n}</td></tr>`).join("")}</table></div>`;
// Encadré Super Sealed dans le haut de la fiche, seulement pour ces joueurs (identifiants du Play Hub).
const SUPER_SEALED=["6773"]; // INK_Dikran
const superSealed=(id,T)=>{const l=T.filter(x=>/super ?sealed/i.test(x[0][0]));if(!SUPER_SEALED.includes(String(id))||!l.length)return"";const t=k=>l.reduce((a,x)=>a+x[k],0);return `<div class="sceau"><div class="gros">${t(2)} – ${t(3)} – ${t(4)}</div><b${tr(">Score total Super Sealed<",">Overall Super Sealed record<")}/b><span class="gris">${s(l.length,"tournoi")}${tr(" : victoires, défaites, nulles",": wins, losses, draws")}</span></div>`};
function profil(id){if(!D.j[id])return accueil("<p><strong>"+tr("Ce joueur n’est pas dans la base.","This player is not in the database.")+"</strong></p>");
const adv=new Map,T=[],F=[];let V=0,P=0,N=0,t1=0,t8=0,nc=0;
for(const t of D.t){const c=t[4].find(x=>x[0]==id);let v=0,p=0,n=0,la=!!c,z=[];
for(const m of t[5]){const g=m[0]==id;if(!g&&m[1]!=id)continue;la=true;const o=g?m[1]:m[0],r=m[2]==0?"n":(m[2]==1)==g?"v":"d";
r=="v"?v++:r=="d"?p++:n++;z.unshift(r);if(!o)continue;if(!adv.has(o))adv.set(o,{o,v:0,d:0,n:0,l:[]});const a=adv.get(o);a[r]++;a.l.push([r,m[3],m[4],t[1]])}
if(la){F.push(...z);T.push([t,c&&c[1],v,p,n]);V+=v;P+=p;N+=n;if(t[6]){nc++;if(c&&c[1]==1)t1++;if(c&&c[1]<=8)t8++}}}
const A=[...adv.values()].sort((a,b)=>b.l.length-a.l.length||b.v-a.v),tot=V+P+N;let ouvert=10,ot=10;
$("tete").append($("f"));document.body.className="fiche";
$("m").innerHTML=`<section class="encre"><div class="c"><div class="nom"><div class="rond gros" aria-hidden="true">${h([...nom(id)][0].toUpperCase())}</div><div><h1>${h(nom(id))}</h1><div class="gris">${s(T.length,"tournoi")}${tr(", dont ",", including ")}${s(nc,"Set Championship")}, ${s(tot,"match")}</div>${nc?`<button class="voir" id="vc">${tr("Voir les Set Championships","See the Set Championships")}</button>`:""}</div>${superSealed(id,T)}</div></div>${vague}</section><div class="c">
<div class="tuiles"><div class="carte or"><div class="gros">${t1}</div><span class="gris">Top 1<br>Set Championship</span></div><div class="carte"><div class="gros">${t8}</div><span class="gris">Top 8<br>Set Championship</span></div><div class="carte taux"><div><div class="gros">${pc(V,V+P)}</div><span class="gris"${tr(">de victoires<br>(sans les nulles)<",">win rate<br>(draws excluded)<")}/span></div><div class="anneau" style="--p:${V+P?100*V/(V+P):0}%" aria-hidden="true"></div></div><div class="carte"><div class="gros">${V} – ${P} – ${N}</div><span class="gris"${tr(">victoires, défaites, nulles<",">wins, losses, draws<")}/span></div></div>
${F.length?`<section class="carte forme"><b>${tr("Derniers matchs, du plus récent au plus ancien","Latest matches, newest to oldest")}</b>${F.slice(0,12).map(x=>`<i class="${{v:"v",d:"d",n:"e"}[x]}" title="${{v:tr("Victoire","Win"),d:tr("Défaite","Loss"),n:tr("Nulle","Draw")}[x]}">${EN?{v:"W",d:"L",n:"D"}[x]:x.toUpperCase()}</i>`).join("")}</section>`:""}
<div class="deux"><section class="carte"><h2>${tr("Contre qui tu gagnes, contre qui tu perds","Who you beat, who beats you")}</h2><div id="adv"></div></section><section class="carte nuit" id="duel" aria-live="polite"></section></div>
<details class="carte champ"><summary><h2>Set Championship</h2><span class="gris">${s(nc,"tournoi")}</span></summary>${nc?tableau(T.filter(x=>x[0][6])):"<p>"+tr("Aucun Set Championship dans la période importée pour l’instant.","No Set Championships in the imported period yet.")+"</p>"}</details>
<section class="carte"><h2>${tr("Derniers tournois","Latest tournaments")}</h2><div id="tour"></div></section></div>`;
const duel=a=>{$("duel").innerHTML=a?`<h2>${tr("Toi contre ","You vs. ")}${h(nom(a.o))}</h2><div class="gros">${a.v} – ${a.d}</div><div class="gris" style="margin-bottom:12px">${a.n?s(a.n,"nulle")+", ":""}${s(a.l.length,"match")}</div>`+a.l.slice(0,8).map(l=>`<p><b>${{v:tr("Victoire","Win"),d:tr("Défaite","Loss"),n:tr("Nulle","Draw")}[l[0]]}${l[1]!=null&&l[2]!=null&&l[0]!="n"?" "+(l[0]=="v"?l[1]+" – "+l[2]:l[2]+" – "+l[1]):""}</b><span class="gris">${jour(l[3])}</span></p>`).join(""):""+tr("<h2>Aucun duel</h2>Aucun match avec résultat pour l’instant.","<h2>No head-to-head</h2>No matches with a result yet.")+""};
const ra=()=>{$("adv").innerHTML=A.length?`<div class="defile"><table><tr><th${tr(">Adversaire<",">Opponent<")}/th><th${tr(">Matchs<",">Matches<")}/th><th${tr(">V – D – N<",">W – L – D<")}/th><th${tr(">Répartition<",">Breakdown<")}/th>${tr("<th>Victoires<","<th>Win rate<")}/th></tr>${A.slice(0,ouvert).map((a,i)=>`<tr><td><button class="lien" data-i="${i}">${h(nom(a.o))}</button></td><td class="n">${a.l.length}</td><td class="n">${a.v} – ${a.d} – ${a.n}</td><td><div class="barre" aria-hidden="true">${["v","n","d"].map((k,x)=>a[k]?`<i class="${"ved"[x]}" style="flex:${a[k]}"></i>`:"").join("")}</div></td><td class="n">${pc(a.v,a.v+a.d)}</td></tr>`).join("")}</table></div><div class="leg"><i class="v">${tr("</i>Victoires<","</i>Wins<")}i class="e">${tr("</i>Nulles<","</i>Draws<")}i class="d">${tr("</i>Défaites<","</i>Losses<")}/div>${A.length>ouvert?'<button class="plus">'+tr("Voir tous les adversaires","See all opponents")+'</button>':""}`:tr("Aucun match avec résultat pour l’instant.","No matches with a result yet.");
$("adv").onclick=e=>{const b=e.target.closest("button");if(!b)return;if(b.dataset.i)duel(A[b.dataset.i]);else{ouvert=1e9;ra()}}};
const rt=()=>{$("tour").innerHTML=tableau(T.slice(0,ot))+`${T.length>ot?'<button class="plus">'+tr("Voir tous les tournois","See all tournaments")+'</button>':""}`;const b=$("tour").querySelector("button");if(b)b.onclick=()=>{ot=1e9;rt()}};
if($("vc"))$("vc").onclick=()=>{const c=document.querySelector(".champ");c.open=true;c.scrollIntoView({behavior:matchMedia("(prefers-reduced-motion:reduce)").matches?"auto":"smooth"});c.querySelector("summary").focus({preventScroll:true})};
ra();rt();duel(A[0]);scrollTo(0,0)}
const route=()=>{const m=location.hash.match(/^#j(\d+)$/);m?profil(m[1]):location.hash.startsWith("#nouvelle-")?article(location.hash.slice(10)):/^#(classement|ranking)$/.test(location.hash)?ranking():location.hash=="#sites"?sites():location.hash=="#spoilers"?spoilers():location.hash=="#matrix"?matrix():location.hash=="#best-of"?bestOf():location.hash=="#weekly-play"?prochains("WP"):/^#dlc(-\d+)?$/.test(location.hash)?dlc(location.hash.slice(5)):/^#(local-qualifiers|prochains-lq)$/.test(location.hash)?prochains("LQ"):/^#(set-championships|prochains)/.test(location.hash)?prochains("SC"):accueil()};
const MODES=["clair","sombre","noir"],mode=()=>document.documentElement.classList.contains("noir")?2:+nuit(),bouton=()=>{const b=$("theme");b.title=EN?"Switch to "+["light","dark","black"][(mode()+1)%3]+" mode":"Passer en mode "+MODES[(mode()+1)%3];b.setAttribute("aria-label",b.title)};bouton();
$("theme").onclick=()=>{const m=(mode()+1)%3;document.documentElement.className=["","sombre","sombre noir"][m];try{localStorage.setItem("theme",MODES[m])}catch{}bouton();if(fond&&calque)fond.then(s=>calque.getMaplibreMap().setStyle(couleurs(structuredClone(s)))).catch(()=>{})};
$("langue").onclick=()=>{const l=EN?"fr":"en",u=new URL(location.href);u.searchParams.delete("lang");try{localStorage.setItem("langue",l)}catch{u.searchParams.set("lang",l)}if(u.href==location.href)location.reload();else location.replace(u)};
$("f").onsubmit=e=>{e.preventDefault();chercher($("q").value)};addEventListener("hashchange",route);route();
</script>
<script>/* Statistiques GoatCounter : chaque onglet compte comme une page, les fiches de joueurs sont regroupees */
window.goatcounter={path:()=>{const h=location.hash.slice(1);return "/"+(/^j[0-9]+$/.test(h)?"joueur":h)},title:()=>/^#j[0-9]+$/.test(location.hash)?"Fiche de joueur":document.title};
addEventListener("hashchange",()=>{if(window.goatcounter.count)window.goatcounter.count()});
</script>
<script data-goatcounter="https://simonlanthier.goatcounter.com/count" async src="https://gc.zgo.at/count.js"></script></body></html>
"""
os.makedirs("site", exist_ok=True)
if os.path.exists("apercu.jpg"):  # image montrée quand on partage le lien
    shutil.copy("apercu.jpg", "site/")
contenu = json.dumps(donnees, ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c")
with open("site/index.html", "w", encoding="utf-8") as f:
    f.write(PAGE.replace("@@DONNEES@@", contenu))
print(f"Site fabriqué : {len(donnees['t'])} tournois, {len(donnees['j'])} joueurs")
