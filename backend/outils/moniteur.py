"""Génère data/moniteur.html : tableau de bord statique agrégeant scan, essais, contrats, recherche, news et carnet.

Appelé en ligne de commande (`uv run -m backend.outils.moniteur`), ponctuellement ou en boucle.
N'exécute aucun JavaScript côté client et n'interroge aucune IA."""
import argparse
import json
import os
import sys
import time
from datetime import datetime
from html import escape
from urllib.parse import urlsplit

from backend.chemins import MONITEUR as PAGE
from backend.outils import carnet, marche, veille

STYLE = """:root{color-scheme:light dark}body{font:16px/1.45 system-ui,sans-serif;max-width:46rem;margin:auto;
padding:1rem;overflow-wrap:anywhere}li{margin:.5rem 0}small{opacity:.7}.avis{border:2px solid;padding:.6rem;
font-weight:700}"""


def e(v):
    return "—" if v is None or v == "" else escape(str(v), quote=True)


def lien(url, texte):
    try:
        sur = urlsplit(str(url)).scheme in ("http", "https")
    except ValueError:
        sur = False
    return f'<a href="{e(url)}" rel="noreferrer">{e(texte)}</a>' if sur else e(texte)


def liste(lignes, vide="Rien à afficher."):
    return "<ul>" + "".join(f"<li>{x}</li>" for x in lignes) + "</ul>" if lignes else f"<p>{vide}</p>"


THEMES = {"geopolitique": "Géopolitique", "ia_tech": "IA et tech", "science_sante": "Science et santé",
          "energie": "Énergie", "matieres": "Matières premières", "crypto": "Crypto", "marches": "Marchés",
          "defense": "Défense"}


def dollars(x):
    return "—" if x is None else f"{x:,.0f} $".replace(",", " ")


def couverture(c):
    if not c:
        return ""
    return f"<p><small>Couverture : {e(' ; '.join(f'{k} = {v}' for k, v in c.items()))}</small></p>"


def rendu(scan, essais, news, score, contrats, recherche, erreurs, maj, recharge):
    """Chaque section vaut None si sa source a échoué (détail dans erreurs)."""
    indispo = "<p>Indisponible pour le moment.</p>"
    h = [f'<!doctype html><html lang="fr"><head><meta charset="utf-8">'
         f'<meta name="viewport" content="width=device-width,initial-scale=1">'
         f'<meta http-equiv="refresh" content="{int(recharge)}">'
         f"<title>Moniteur</title><style>{STYLE}</style></head><body><h1>Moniteur</h1>"
         f'<p class="avis">À étudier, ce n\'est pas un ordre d\'achat</p><p>Mis à jour : {e(maj)}</p>']
    h.append("<h2>Candidats du scan</h2>")
    h.append(indispo if scan is None else liste([
        f"<b>{e(c.get('ticker'))}</b> {e(c.get('nom'))} : {e(c.get('prix'))} {e(c.get('devise'))}, "
        f"score {e(c.get('score'))}<br><small>{e(' ; '.join(map(str, c.get('raisons') or [])))}"
        f"<br>Alertes : {e(' ; '.join(map(str, c.get('alertes') or [])))}</small>"
        for c in scan.get("candidats", [])]))
    h.append(couverture((scan or {}).get("couverture")))
    h.append("<h2>Essais de phase 3 à venir (sociétés cotées identifiées)</h2>")
    h.append(indispo if essais is None else liste([
        f"{e(x['fin_prevue'])} <b>{e(x['ticker'])}</b> {e(x['sponsor'])} : {lien(x['url'], x['titre'])}"
        for x in [x for x in essais["essais"] if x["ticker"]][:30]]))
    h.append("<h2>Nouveaux contrats de l'État américain</h2>")
    h.append(indispo if contrats is None else liste([
        f"{e(c['date'])} <b>{e(c['ticker'])}</b> {e(c['entreprise'])} : {dollars(c['montant_usd'])}"
        f"<br>{lien(c['url'], c['description'] or 'voir le contrat')}<br><small>{e(c['agence'])}</small>"
        for c in sorted(contrats["contrats"], key=lambda c: c["ticker"] is None)[:20]]))
    h.append(couverture((contrats or {}).get("couverture")))
    h.append("<h2>Recherche récente</h2>")
    h.append(indispo if recherche is None else liste([
        f"{lien(r['url'], r['titre'])}<br><small>{e(r['source'])} · {e(r['date'])}</small>"
        for r in recherche["resultats"][:20]]))
    h.append("<h2>News</h2>")
    if news is None:
        h.append(indispo)
    else:
        h.append(couverture(news.get("couverture")))
        themes = {}
        for a in news["articles"]:
            themes.setdefault(a["theme"], []).append(a)
        for theme, articles in themes.items():
            h.append(f"<h3>{e(THEMES.get(theme, theme))}</h3>" + liste([
                f"{lien(a['url'], a['titre'])}<br><small>{e(a['source'])} · {e(a['date'])}</small>"
                for a in articles]))
    h.append("<h2>Carnet</h2>")
    if score is None:
        h.append(indispo)
    else:
        h.append(f"<p>{len(score['conseils'])} conseil(s), {e(score['conseils_echus'])} échu(s). "
                 f"{escape(score['avertissement'] or '')}</p>")
        h.append(liste([f"{e(v)} à {j} j : {r['bons']}/{r['nb']} bons, écart moyen {e(r['ecart_moyen_pct'])} %"
                        for v, par_j in score["resume"].items() for j, r in par_j.items() if r["nb"]],
                       "Aucun conseil échu."))
        h.append(liste([f"{e(c['date'])} <b>{e(c['ticker'])}</b> {e(c['verdict'])} ({e(c['confiance'])}/100) : "
                        f"{e(c['raison'])}" + (f"<br><small>{e(c['erreur'])}</small>" if c.get("erreur") else "")
                        for c in score["conseils"][-10:][::-1]], "Aucun conseil enregistré."))
    h.append("<h2>Sources en erreur</h2>" + liste([e(x) for x in erreurs], "Aucune."))
    return "".join(h) + "</body></html>"


def scanner():
    return marche.scan(10)


def tour(recharge):
    donnees, erreurs = {}, []
    for nom, f in (("scan", scanner), ("essais", veille.essais), ("news", veille.news), ("score", carnet.score),
                    ("contrats", veille.contrats), ("recherche", veille.recherche)):
        try:
            d = f()
            if not d.get("ok"):
                raise RuntimeError(d.get("erreur", "échec"))
            donnees[nom] = d
            erreurs += d.get("sources_en_erreur", [])
        except Exception as ex:
            donnees[nom] = None
            erreurs.append(f"{nom} : {ex}")
    for x in erreurs:
        print(x, file=sys.stderr)
    # le carnet est local : lui seul ne suffit pas à remplacer une page valide
    if not any(donnees[n] for n in ("scan", "essais", "news", "contrats", "recherche")):
        raise RuntimeError("aucune source disponible, page précédente conservée")
    page = rendu(**donnees, erreurs=erreurs, maj=datetime.now().astimezone().isoformat(timespec="minutes"),
                 recharge=recharge)
    PAGE.parent.mkdir(exist_ok=True)
    tmp = PAGE.with_suffix(".tmp")
    tmp.write_text(page, encoding="utf-8", errors="replace")
    os.replace(tmp, PAGE)
    return {"ok": True, "fichier": str(PAGE), "sources_en_erreur": erreurs}


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    try:
        p = argparse.ArgumentParser(exit_on_error=False)
        p.add_argument("--boucle", type=int, metavar="MINUTES")
        a = p.parse_args()
        if a.boucle is not None and a.boucle < 1:
            raise ValueError("--boucle : au moins 1 minute")
    except Exception as ex:
        print(json.dumps({"ok": False, "erreur": str(ex)}, ensure_ascii=False))
        sys.exit(1)
    while True:
        try:
            print(json.dumps(tour((a.boucle or 15) * 60), ensure_ascii=False), flush=True)
        except Exception as ex:
            print(ex, file=sys.stderr)
            print(json.dumps({"ok": False, "erreur": str(ex)}, ensure_ascii=False), flush=True)
            if not a.boucle:
                sys.exit(1)
        if not a.boucle:
            return
        time.sleep(a.boucle * 60)


if __name__ == "__main__":
    main()
