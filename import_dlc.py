#!/usr/bin/env python3
"""Importe les DLC de dlc.txt. Pour en relire un : supprimer son fichier dans dlc/ et relancer."""
import json, os, urllib.error
from fiche_duel_quebec import get, nom_de, pages

ENCRES = ("amber", "amethyst", "emerald", "ruby", "sapphire", "steel")

def encres_du_deck(deck):
    """Couleurs d'un deck, en chiffres : 0 ambre, 1 améthyste, 2 émeraude, 3 rubis, 4 saphir, 5 acier."""
    d, vues = get(f"/deckbuilder/decks/{deck}/"), set()
    for section in d.get("sections") or []:
        for c in section.get("cards") or []:
            encre = ((c.get("card") or {}).get("attribute_values") or {}).get("Ink") or []
            for o in encre if isinstance(encre, list) else [encre]:
                o = str(o.get("option") if isinstance(o, dict) else o).lower()
                if o in ENCRES:
                    vues.add(ENCRES.index(o))
    return "".join(map(str, sorted(vues)))


def importer_dlc():
    """Classement final et couleurs des DLC de dlc.txt, dans dlc/<identifiant>.json. Un DLC déjà importé n'est pas relu."""
    os.makedirs("dlc", exist_ok=True)
    for ligne in open("dlc.txt", encoding="utf-8-sig"):
        i, _, nom = (x.strip() for x in ligne.partition("|"))
        if not i.isdigit():
            continue
        fichier = f"dlc/{i}.json"
        if os.path.exists(fichier):
            continue
        ev = get(f"/events/{i}/")
        rondes = [r for ph in ev.get("tournament_phases") or [] for r in ph.get("rounds") or []]
        if not rondes or any(r.get("status") != "COMPLETE" for r in rondes):
            print(f"{nom} : pas encore terminé", flush=True)
            continue
        decks = {(r.get("user") or {}).get("id"): r["deck_id"]
                 for r in pages(f"/events/{i}/registrations/") if r.get("deck_id")}
        joueurs, echecs = [], 0
        derniere = max(rondes, key=lambda r: r["round_number"])
        for s in pages(f"/tournament-rounds/{derniere['id']}/standings/paginated/"):
            pid, encres = (s.get("player") or {}).get("id"), ""
            if pid in decks:
                try:
                    encres = encres_du_deck(decks[pid])
                except (urllib.error.URLError, TimeoutError, ValueError):
                    echecs += 1
            joueurs.append([s["rank"], pid, nom_de(s) or "?", s.get("match_points") or 0, s.get("match_record") or s.get("record") or "",
                            *(round(100 * (s.get(k) or 0), 1) for k in ("opponent_match_win_percentage",
                              "game_win_percentage", "opponent_game_win_percentage")), encres])
        joueurs.sort(key=lambda j: j[0])
        with open(fichier, "w", encoding="utf-8") as f:
            json.dump({"date": (ev.get("start_datetime") or "")[:10], "j": joueurs}, f, ensure_ascii=False, separators=(",", ":"))
        print(f"{nom} : {len(joueurs)} joueurs, {sum(bool(j[8]) for j in joueurs)} avec couleurs, {echecs} decks illisibles", flush=True)


if __name__ == "__main__":
    importer_dlc()
