#!/usr/bin/env python3
"""Importe les DLC de dlc.txt. Pour en relire un : supprimer son fichier dans dlc/ et relancer."""
import json, os, urllib.error
from fiche_duel_quebec import get, nom_de, pages

ENCRES = ("amber", "amethyst", "emerald", "ruby", "sapphire", "steel")

GENRES = {"Character": 0, "Action": 1, "Item": 3, "Location": 4}  # 2 = chanson

def lire_deck(deck, cartes):
    """Renvoie (couleurs, liste). Couleurs : 0 ambre, 1 améthyste, 2 émeraude, 3 rubis, 4 saphir, 5 acier.
    Liste : [numéro de carte, quantité]. Les cartes nouvelles sont ajoutées à cartes : nom -> [numéro, genre, coût]."""
    d, vues, liste = get(f"/deckbuilder/decks/{deck}/"), set(), {}
    for section in d.get("sections") or []:
        for c in section.get("cards") or []:
            carte = c.get("card") or {}
            infos = carte.get("attribute_values") or {}
            nom, encre = carte.get("display_name") or carte.get("name") or "?", infos.get("Ink") or []
            if nom not in cartes:
                chanson = '"Song"' in json.dumps(infos.get("Classifications") or [])
                cartes[nom] = [len(cartes), 2 if chanson else GENRES.get(carte.get("type"), 1), infos.get("Ink Cost") or 0]
            liste[cartes[nom][0]] = liste.get(cartes[nom][0], 0) + (c.get("quantity") or 0)
            for o in encre if isinstance(encre, list) else [encre]:
                o = str(o.get("option") if isinstance(o, dict) else o).lower()
                if o in ENCRES:
                    vues.add(ENCRES.index(o))
    return "".join(map(str, sorted(vues))), [list(x) for x in liste.items()]


def complet(i):
    """Vrai si le classement est là, avec ses decks quand le Play Hub en publie."""
    if not os.path.exists(f"dlc/{i}.json"):
        return False
    with open(f"dlc/{i}.json", encoding="utf-8") as f:
        return os.path.exists(f"dlc/{i}-decks.json") or not any(j[8] for j in json.load(f)["j"])


def importer_matchs(i, phases):
    """Écrit dlc/<identifiant>-matchs.json. r : nom des rondes. e : couleurs affichées par le Play Hub, par joueur.
    m : [ronde, joueur A, joueur B, issue, parties du gagnant, parties du perdant].
    Issue : 0 nulle, 1 A gagne, 2 B gagne, 3 bye, 4 défaite sans adversaire."""
    noms, matchs, encres = [], [], {}
    for phase in phases:
        for r in phase.get("rounds") or []:
            lus = list(pages(f"/tournament-rounds/{r['id']}/matches/paginated/"))
            elimination = "ELIMINATION" in (phase.get("round_type") or "")
            noms.append(f"Ronde {r['round_number']}" if not elimination else "Finale" if len(lus) == 1 else f"Top {2 * len(lus)}")
            for m in lus:
                ids = []
                for x in sorted(m.get("player_match_relationships") or [], key=lambda x: x.get("player_order") or 0):
                    pid = (x.get("player") or {}).get("id")
                    if pid is None:
                        continue
                    ids.append(pid)
                    etiquette = (x.get("user_event_status") or {}).get("deck_descriptor_label") or {}
                    vues = {ENCRES.index(c.strip().lower()) for c in (etiquette.get("label") or "").split(",") if c.strip().lower() in ENCRES}
                    if vues:
                        encres[pid] = "".join(map(str, sorted(vues)))
                if not ids:
                    continue
                g, a, b = m.get("winning_player"), ids[0], ids[1] if len(ids) > 1 else 0
                if m.get("match_is_bye") or not b:
                    issue = 4 if m.get("match_is_loss") else 3
                elif m.get("match_is_intentional_draw") or m.get("match_is_unintentional_draw"):
                    issue = 0
                elif g in ids:
                    issue = 1 if g == a else 2
                else:
                    continue
                matchs.append([len(noms) - 1, a, b, issue, m.get("games_won_by_winner") or 0, m.get("games_won_by_loser") or 0])
    with open(f"dlc/{i}-matchs.json", "w", encoding="utf-8") as f:
        json.dump({"r": noms, "e": encres, "m": matchs}, f, ensure_ascii=False, separators=(",", ":"))
    print(f"{i} : {len(matchs)} matchs, couleurs de {len(encres)} joueurs", flush=True)


def importer_dlc():
    """Classement final des DLC de dlc.txt dans dlc/<identifiant>.json, decks dans <identifiant>-decks.json. Un DLC déjà importé n'est pas relu."""
    os.makedirs("dlc", exist_ok=True)
    for ligne in open("dlc.txt", encoding="utf-8-sig"):
        i, _, nom = (x.strip() for x in ligne.partition("|"))
        if not i.isdigit():
            continue
        fichier = f"dlc/{i}.json"
        avec_matchs = os.path.exists(f"dlc/{i}-matchs.json")
        if complet(i) and avec_matchs:
            continue
        ev = get(f"/events/{i}/")
        rondes = [r for ph in ev.get("tournament_phases") or [] for r in ph.get("rounds") or []]
        if not rondes or any(r.get("status") != "COMPLETE" for r in rondes):
            print(f"{nom} : pas encore terminé", flush=True)
            continue
        if not avec_matchs:
            importer_matchs(i, ev["tournament_phases"])
        if complet(i):
            continue
        decks = {(r.get("user") or {}).get("id"): r["deck_id"]
                 for r in pages(f"/events/{i}/registrations/") if r.get("deck_id")}
        joueurs, echecs, cartes, listes = [], 0, {}, {}
        classement = []  # dernière ronde qui a un classement : certains side events finissent par des rondes vides
        for r in sorted(rondes, key=lambda r: r["round_number"], reverse=True):
            classement = list(pages(f"/tournament-rounds/{r['id']}/standings/paginated/"))
            if classement:
                break
        for s in classement:
            pid, encres = (s.get("player") or {}).get("id"), ""
            if pid in decks:
                try:
                    encres, liste = lire_deck(decks[pid], cartes)
                    if liste:
                        listes[pid] = liste
                except (urllib.error.URLError, TimeoutError, ValueError):
                    echecs += 1
            joueurs.append([s["rank"], pid, nom_de(s) or "?", s.get("match_points") or 0, s.get("match_record") or s.get("record") or "",
                            *(round(100 * (s.get(k) or 0), 1) for k in ("opponent_match_win_percentage",
                              "game_win_percentage", "opponent_game_win_percentage")), encres])
        joueurs.sort(key=lambda j: j[0])
        with open(fichier, "w", encoding="utf-8") as f:
            json.dump({"date": (ev.get("start_datetime") or "")[:10], "j": joueurs}, f, ensure_ascii=False, separators=(",", ":"))
        if listes:
            with open(f"dlc/{i}-decks.json", "w", encoding="utf-8") as f:
                json.dump({"c": [[n, *x[1:]] for n, x in cartes.items()], "d": listes}, f, ensure_ascii=False, separators=(",", ":"))
        print(f"{nom} : {len(joueurs)} joueurs, {len(listes)} decks, {sum(bool(j[8]) for j in joueurs)} avec couleurs, {echecs} decks illisibles", flush=True)


if __name__ == "__main__":
    importer_dlc()
