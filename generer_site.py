#!/usr/bin/env python3
"""Fabrique site/index.html à partir de quebec.db. Une seule page, données incluses.

Pour retirer un joueur du site : écrire son identifiant dans retraits.txt (un par ligne).
"""
import json, os, sqlite3

db = sqlite3.connect("quebec.db")
retires = set()
if os.path.exists("retraits.txt"):
    with open("retraits.txt", encoding="utf-8") as f:
        retires = {int(l) for l in f if l.strip().isdigit()}

tournois = db.execute("""SELECT id, nom, date, magasin, ville FROM tournois
    WHERE id IN (SELECT tournoi FROM matchs UNION SELECT tournoi FROM classements)""").fetchall()
rangs, matchs = {}, {}
for t, j, r in db.execute("SELECT tournoi, joueur, rang FROM classements"):
    rangs.setdefault(t, []).append([0 if j in retires else j, r])
for t, a, b, res, g, pg, pp in db.execute("""SELECT tournoi, j1, j2, resultat, gagnant, parties_gagnant,
        parties_perdant FROM matchs WHERE resultat IN ('victoire','nulle') AND j2 IS NOT NULL ORDER BY tournoi, ronde"""):
    issue = 0 if res == "nulle" else 1 if g == a else 2
    matchs.setdefault(t, []).append([0 if a in retires else a, 0 if b in retires else b, issue, pg, pp])
donnees = {
    "maj": db.execute("SELECT max(date) FROM tournois").fetchone()[0],
    "debut": db.execute("SELECT min(date) FROM tournois").fetchone()[0],
    "j": {i: n for i, n in db.execute("SELECT id, nom FROM joueurs") if i not in retires},
    "t": [[n, d, m, v, rangs.get(i, []), matchs.get(i, [])] for i, n, d, m, v in tournois],
}

PAGE = r"""<!DOCTYPE html>
<html lang="fr-CA"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="robots" content="noindex"><title>Fiche de duel</title>
<style>
@import url("https://fonts.googleapis.com/css2?family=Barlow:wght@400;600&family=Barlow+Condensed:wght@700&display=swap");
*{box-sizing:border-box}body{margin:0;background:#ebeff8;color:#131a2b;font:16px/1.5 Barlow,system-ui,sans-serif}
h1,h2,.gros{font-family:"Barlow Condensed","Arial Narrow",sans-serif;line-height:1.1;margin:0}
header{background:#fff}header>div,main{max-width:1080px;margin:auto;padding:16px 20px}
header>div{display:flex;flex-wrap:wrap;gap:12px;align-items:center;justify-content:space-between}
header a{font:700 24px "Barlow Condensed",sans-serif;color:inherit;text-decoration:none}
form{display:flex;gap:8px;flex:0 1 440px}input{flex:1;min-width:0;padding:10px 12px;font:inherit;border:2px solid #131a2b;border-radius:4px;background:#fff;color:inherit}
button{font:600 16px Barlow,sans-serif;cursor:pointer}form button{padding:10px 16px;border:0;border-radius:4px;background:#ffc83d;color:#131a2b}
:focus-visible{outline:3px solid #1f4fbf;outline-offset:2px}
main{padding-top:32px;padding-bottom:48px}h1{font-size:52px;overflow-wrap:anywhere}h2{font-size:26px;margin-bottom:10px}.gris{color:#525c73}
.tuiles{display:grid;grid-template-columns:repeat(auto-fit,minmax(170px,1fr));gap:12px;margin:24px 0}
.carte{background:#fff;border-radius:6px;padding:18px 20px;min-width:0}.nuit{background:#131a2b;color:#fff}.nuit .gris{color:#b9c2d8}
.gros{font-size:42px;font-weight:700}.or{color:#ffc83d}
.deux{display:grid;grid-template-columns:minmax(0,2fr) minmax(0,1fr);gap:16px;align-items:start;margin-bottom:16px}
.defile{overflow-x:auto}table{width:100%;border-collapse:collapse}th{text-align:left;font-weight:600;font-size:14px;color:#525c73}
td,th{padding:8px 10px 8px 0;border-bottom:1px solid #e1e6f1}td.n{white-space:nowrap;font-variant-numeric:tabular-nums}
.lien{background:none;border:0;padding:0;color:#1f4fbf;text-align:left;text-decoration:underline}
.barre{display:flex;gap:2px;height:10px;min-width:90px}.barre i{display:block}.v{background:#1f4fbf}.e{background:#a4abbd}.d{background:#f0994a}
.leg{font-size:14px;margin-top:10px}.leg i{display:inline-block;width:10px;height:10px;margin:0 5px 0 12px}.leg i:first-child{margin-left:0}
#duel p{display:flex;justify-content:space-between;gap:10px;margin:0;padding:8px 0;border-top:1px solid #39435c}
.choix{list-style:none;padding:0}.choix li{padding:6px 0}.plus{margin-top:12px;padding:8px 14px;border:1px solid #525c73;border-radius:4px;background:#fff;color:inherit}
footer{max-width:1080px;margin:auto;padding:0 20px 40px;font-size:14px}
@media(max-width:760px){.deux{grid-template-columns:minmax(0,1fr)}h1{font-size:40px}form{flex:1 1 100%}}
</style></head><body>
<header><div><a href="#">Fiche de duel</a><form id="f"><input id="q" aria-label="Pseudo du Play Hub" placeholder="Ton pseudo" autocomplete="off"><button>Voir mes stats</button></form></div></header>
<main id="m"></main><footer class="gris" id="pied"></footer>
<script id="d" type="application/json">@@DONNEES@@</script>
<script>
const D=JSON.parse(document.getElementById("d").textContent),$=i=>document.getElementById(i);
const h=s=>String(s??"").replace(/[&<>"']/g,c=>"&#"+c.charCodeAt(0)+";");
const norm=s=>s.normalize("NFD").replace(/[\u0300-\u036f]/g,"").toLowerCase().replace(/[^\p{L}\p{N}]/gu,"");
const nom=i=>D.j[i]||"Joueur retiré",jour=d=>d?new Date(d+"T12:00").toLocaleDateString("fr-CA",{day:"numeric",month:"short",year:"numeric"}):"";
const rang=r=>r==1?"1er":r+"e",pc=(v,t)=>t?Math.round(100*v/t)+" %":"–",s=(n,m)=>n+" "+m+(n>1?"s":"");
D.t.sort((a,b)=>(b[1]||"").localeCompare(a[1]||""));
const nb=D.t.reduce((a,t)=>a+t[5].length,0);
$("pied").textContent=`${s(D.t.length,"tournoi")} du Québec, ${s(nb,"match")}, du ${jour(D.debut)} au ${jour(D.maj)}. Site de fans, non affilié à Disney ni à Ravensburger. Les résultats viennent du Play Hub et peuvent contenir des erreurs.`;
function accueil(msg){$("m").innerHTML=`<h1>Combien de Top 1&nbsp;?</h1><p>Écris ton pseudo du Play Hub pour voir tes victoires, tes classements et ton bilan contre chaque joueur.</p>${msg||""}`}
function chercher(q){const n=norm(q);if(!n)return accueil();const t=Object.entries(D.j).map(([i,x])=>[i,x,norm(x)]);
let r=t.filter(x=>x[2]==n);if(!r.length)r=t.filter(x=>x[2].includes(n));
const mots=q.split(/[\s_.-]+/).map(norm).filter(x=>x.length>3);let proche=false;if(!r.length){r=t.filter(x=>mots.some(k=>x[2].includes(k)));proche=r.length>0}
if(r.length==1&&!proche)return void(location.hash="j"+r[0][0]);
accueil(r.length?`<h2>${proche?"Aucun résultat exact. Noms qui ressemblent":"Plusieurs joueurs possibles"}</h2><ul class="choix">${r.slice(0,40).map(x=>`<li><a href="#j${x[0]}">${h(x[1])}</a> <span class="gris">${s(D.t.filter(t=>t[4].some(y=>y[0]==x[0])||t[5].some(y=>y[0]==x[0]||y[1]==x[0])).length,"tournoi")}</span></li>`).join("")}</ul>${r.length>40?"<p>Écris un pseudo plus précis pour voir les autres.</p>":""}`:`<p><strong>Aucun joueur trouvé pour «&nbsp;${h(q)}&nbsp;».</strong> Le site contient ${s(D.t.length,"tournoi")}, du ${jour(D.debut)} au ${jour(D.maj)}. Si tu n’as joué dans aucun d’eux, tu n’apparais pas encore. Certains joueurs sont inscrits avec leur prénom et une initiale, comme «&nbsp;Alex B&nbsp;».</p>`)}
function profil(id){if(!D.j[id])return accueil("<p><strong>Ce joueur n’est pas dans la base.</strong></p>");
const adv=new Map,T=[];let V=0,P=0,N=0,t1=0,t4=0;
for(const t of D.t){const c=t[4].find(x=>x[0]==id);let v=0,p=0,n=0,la=!!c;
for(const m of t[5]){const g=m[0]==id;if(!g&&m[1]!=id)continue;la=true;const o=g?m[1]:m[0],r=m[2]==0?"n":(m[2]==1)==g?"v":"d";
r=="v"?v++:r=="d"?p++:n++;if(!adv.has(o))adv.set(o,{o,v:0,d:0,n:0,l:[]});const a=adv.get(o);a[r]++;a.l.push([r,m[3],m[4],t[1]])}
if(la){T.push([t,c&&c[1],v,p,n]);V+=v;P+=p;N+=n;if(c&&c[1]==1)t1++;if(c&&c[1]<=4)t4++}}
const A=[...adv.values()].sort((a,b)=>b.l.length-a.l.length||b.v-a.v),tot=V+P+N;let ouvert=10,ot=10;
$("m").innerHTML=`<h1>${h(nom(id))}</h1><div class="gris">${s(T.length,"tournoi")}, ${s(tot,"match")}</div>
<div class="tuiles"><div class="carte nuit"><div class="gros or">${t1}</div>fois Top 1</div><div class="carte"><div class="gros">${t4}</div><span class="gris">fois dans le Top 4</span></div><div class="carte"><div class="gros">${pc(V,tot)}</div><span class="gris">de matchs gagnés</span></div><div class="carte"><div class="gros">${V} – ${P} – ${N}</div><span class="gris">victoires, défaites, nulles</span></div></div>
<div class="deux"><section class="carte"><h2>Contre qui tu gagnes, contre qui tu perds</h2><div id="adv"></div></section><section class="carte nuit" id="duel" aria-live="polite"></section></div>
<section class="carte"><h2>Derniers tournois</h2><div id="tour"></div></section>`;
const duel=a=>{$("duel").innerHTML=a?`<h2>Toi contre ${h(nom(a.o))}</h2><div class="gros">${a.v} – ${a.d}</div><div class="gris" style="margin-bottom:12px">${a.n?s(a.n,"nulle")+", ":""}${s(a.l.length,"match")}</div>`+a.l.slice(0,8).map(l=>`<p><b>${{v:"Victoire",d:"Défaite",n:"Nulle"}[l[0]]}${l[1]!=null&&l[2]!=null&&l[0]!="n"?" "+(l[0]=="v"?l[1]+" – "+l[2]:l[2]+" – "+l[1]):""}</b><span class="gris">${jour(l[3])}</span></p>`).join(""):"<h2>Aucun duel</h2>Aucun match avec résultat pour l’instant."};
const ra=()=>{$("adv").innerHTML=A.length?`<div class="defile"><table><tr><th>Adversaire</th><th>Matchs</th><th>V – D – N</th><th>Répartition</th><th>Victoires</th></tr>${A.slice(0,ouvert).map((a,i)=>`<tr><td><button class="lien" data-i="${i}">${h(nom(a.o))}</button></td><td class="n">${a.l.length}</td><td class="n">${a.v} – ${a.d} – ${a.n}</td><td><div class="barre" aria-hidden="true">${["v","n","d"].map((k,x)=>a[k]?`<i class="${"ved"[x]}" style="flex:${a[k]}"></i>`:"").join("")}</div></td><td class="n">${pc(a.v,a.l.length)}</td></tr>`).join("")}</table></div><div class="leg"><i class="v"></i>Victoires<i class="e"></i>Nulles<i class="d"></i>Défaites</div>${A.length>ouvert?'<button class="plus">Voir tous les adversaires</button>':""}`:"Aucun match avec résultat pour l’instant.";
$("adv").onclick=e=>{const b=e.target.closest("button");if(!b)return;if(b.dataset.i)duel(A[b.dataset.i]);else{ouvert=1e9;ra()}}};
const rt=()=>{$("tour").innerHTML=`<div class="defile"><table><tr><th>Tournoi</th><th>Date</th><th>Rang</th><th>Bilan</th></tr>${T.slice(0,ot).map(([t,r,v,p,n])=>`<tr><td><b>${h(t[0])}</b><br><span class="gris">${h([t[2],t[3]].filter(Boolean).join(", "))}</span></td><td class="n">${jour(t[1])}</td><td class="n">${r?`<b>${rang(r)}</b> sur ${t[4].length}`:"–"}</td><td class="n">${v} – ${p} – ${n}</td></tr>`).join("")}</table></div>${T.length>ot?'<button class="plus">Voir tous les tournois</button>':""}`;const b=$("tour").querySelector("button");if(b)b.onclick=()=>{ot=1e9;rt()}};
ra();rt();duel(A[0]);scrollTo(0,0)}
const route=()=>{const m=location.hash.match(/^#j(\d+)$/);m?profil(m[1]):accueil()};
$("f").onsubmit=e=>{e.preventDefault();chercher($("q").value)};addEventListener("hashchange",route);route();
</script></body></html>
"""
os.makedirs("site", exist_ok=True)
contenu = json.dumps(donnees, ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c")
with open("site/index.html", "w", encoding="utf-8") as f:
    f.write(PAGE.replace("@@DONNEES@@", contenu))
print(f"Site fabriqué : {len(donnees['t'])} tournois, {len(donnees['j'])} joueurs")
