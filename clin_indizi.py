"""
Clin - indizi indiretti nel testo libero.

Un testo senza nomi puo' ancora far riconoscere una persona: «sindaco del paese, caduto alla sagra». Qui si
cercano le frasi di questo tipo e si segnalano a chi controlla: e' un avviso, non una cancellazione, perche'
la stessa frase puo' servire alla cura. L'elenco non e' completo: chi approva legge comunque il testo.

Solo espressioni regolari, nessuna dipendenza: lo stesso file gira nell'app, nell'estensione e nell'app web.
"""
from __future__ import annotations

import re
from typing import Dict, List

_CODA = r"(?:[ \t]+[^\s.,;:()\[\]]+){0,4}"      # qualche parola dopo, per capire la frase senza aprire il documento

# categoria -> espressioni (italiano, inglese, francese, tedesco)
_REGOLE = {
    "Ruolo pubblico o persona nota": [
        r"(?:vice)?sindac[oa]|assessor[ea]|consiglier[ea] (?:comunale|regionale)|parroco|vescovo|suora|deputat[oa]|senat(?:ore|rice)"
        r"|prefetto|questore|magistrat[oa]|notai[oa]|calciat(?:ore|rice)|attore|attrice|cantante|giornalista|influencer|youtuber|regista"
        r"|(?:ex )?campion(?:e|essa) (?:d[ie]|olimpic[oa]|italian[oa]|mondiale)|president(?:e|essa) (?:d[ie]l?|della|dell['’])|personaggio pubblico",
        r"(?-i:mayor|priest|bishop|singer|actor|actress|senator)|member of parliament|footballer|journalist|celebrity|public figure",   # minuscolo: Bishop e Singer sono anche cognomi e scale
        r"maire|curé|évêque|député[e]?|sénat(?:eur|rice)|footballeu(?:r|se)|act(?:eur|rice)|chant(?:eur|euse)|journaliste|personnalité publique",
        r"Bürgermeister(?:in)?|Pfarrer(?:in)?|Bischof|Abgeordnete[rn]?|Fußballspieler(?:in)?|Schauspieler(?:in)?|Sänger(?:in)?|Journalist(?:in)?",
    ],
    "Lavoro riconoscibile": [
        r"(?:titolare|proprietari[oa]|gestore|fondat(?:ore|rice)|preside) (?:d[ie]l?|della|dell['’]|dello)",
        r"(?:lavora|insegna|impiegat[oa]|operai[oa]) (?:presso|alla|al|all['’]|per la) (?-i:[A-ZÀ-Ý])[^\s.,;:]+",
        r"(?:owner|founder|headteacher|shop manager) of (?:the|a)|works (?:at|for) (?-i:[A-Z])[^\s.,;:]+",
        r"(?:propriétaire|gérante?|fondat(?:eur|rice)) d(?:e|u)|travaille (?:chez|à) (?-i:[A-ZÀ-Ý])[^\s.,;:]+",
        r"(?:Inhaber|Gründer)(?:in)? (?:de[rs]|einer?s?)|arbeitet (?:bei|für) (?-i:[A-ZÄÖÜ])[^\s.,;:]+",
    ],
    "Evento riconoscibile": [
        r"(?:alla|durante la|durante il|al|nel corso del(?:la)?|nell['’])[ ]?(?:sagra|processione|festa (?:d[ie]|patronale)|palio|carnevale|maratona|concerto|comizio"
        r"|alluvione|terremoto|crollo|attentato|rapina|naufragio|sparatoria)",
        r"(?:incidente|disastro) (?:ferroviario|aereo|nautico|in miniera)|(?:vittima|testimone) d(?:i|ella?|ell['’]) ?(?:aggressione|rapina|attentato|violenza|stalking|sparatoria)",
        r"(?:sui|dai|nei) giornali|fatto di cronaca|noto alle cronache|in televisione|sui social",
        r"detenut[oa]|in carcere|arrestat[oa]|latitante",
        r"(?:at|during) the (?:village )?(?:fair|festival|carnival|marathon|concert|flood|earthquake|robbery|shooting)|train crash|plane crash|in the (?:news|newspapers?)|in prison|inmate",
        r"(?:à|pendant|lors de) la (?:fête|foire|procession|marathon|fusillade)|accident (?:de train|d['’]avion|ferroviaire)|dans (?:la presse|les journaux)|en prison|détenue?",
        r"(?:beim|auf dem|während des) (?:Volksfest|Dorffest|Karneval|Marathon|Konzert|Hochwassers?|Überfalls?)|Zugunglück|Flugzeugabsturz|in der (?:Zeitung|Presse)|im Gefängnis|Häftling",
    ],
    "Caso unico o raro": [
        r"(?:unic[oa]|prim[oa]) (?:cas[oa]|paziente|trapianto|intervento|donna|uomo) (?:al mondo|in (?:Italia|Europa|regione|provincia)|d(?:i|el|ella) (?:paese|comune|provincia|regione|zona))"
        r"|caso unico|un[oa] de[il] pochi(?:ssimi)? (?:casi|pazienti)|malattia (?:ultra-?rara|rarissima)",
        r"(?:only|first) (?:case|patient|transplant) in (?:the )?(?:world|country|region|Italy|Europe|village|UK|US)|one of the few (?:cases|patients)|ultra-?rare disease",
        r"(?:seul|premier)e? (?:cas|patiente?|greffe) (?:au monde|en (?:France|Europe|Suisse)|de la région|du village)|maladie (?:ultra-?rare|rarissime)",
        r"(?:einzige[rn]?|erste[rn]?) (?:Fall|Patient(?:in)?|Transplantation) (?:weltweit|in (?:Deutschland|Europa|der Region|der Schweiz))|extrem seltene Erkrankung",
    ],
    "Piccola località": [
        r"(?:frazione|contrada|borgo|paesino|paese|comune|isola|valle) di (?-i:[A-ZÀ-Ý])[^\s.,;:]+|(?:unic[oa]|sol[oa]) \w+ del paese|del paese\b",
        r"(?:village|hamlet|island|small town) of (?-i:[A-Z])[^\s.,;:]+",
        r"(?:village|hameau|île|bourg) d(?:e |['’])(?-i:[A-ZÀ-Ý])[^\s.,;:]+",
        r"(?:Dorf|Weiler|Insel|Ortsteil) (?-i:[A-ZÄÖÜ])[^\s.,;:]+",
    ],
    "Età molto avanzata": [
        r"(?:di|età|anni)?[ ]?(?:9\d|1[01]\d) ?anni(?! fa)|ultracentenari[oa]|centenari[oa]",
        r"(?:9\d|1[01]\d)[- ]years?[- ]old|aged (?:9\d|1[01]\d)|centenarian",
        r"(?:âgée? de )?(?:9\d|1[01]\d) ans|centenaire",
        r"(?:9\d|1[01]\d)(?:-?jährige?[rns]?| Jahre alt)|Hundertjährige[rn]?",
    ],
    "Famiglia riconoscibile": [
        r"(?:fratell[oi]|sorell[ae]) gemell[aeio]|parto (?:tri|quadri)gemin[oa]|(?:madre|padre) di (?:[6-9]|1\d|sei|sette|otto|nove|dieci|undici|dodici) figli",
        r"twin (?:brother|sister)|(?:mother|father) of (?:[6-9]|1\d|six|seven|eight|nine|ten) children|triplets",
        r"(?:frère jumeau|sœur jumelle|triplés)|(?:mère|père) de (?:[6-9]|1\d|six|sept|huit|neuf|dix) enfants",
        r"Zwillings(?:bruder|schwester)|Drillinge|(?:Mutter|Vater) von (?:[6-9]|1\d|sechs|sieben|acht|neun|zehn) Kindern",
    ],
    "Segno particolare": [
        r"tatuaggi[o]? (?:raffigurant[ei]|con (?:la )?scritt[ae]|con il nome)[^.,;\n]{0,40}",
        r"tattoo (?:of|with|reading|depicting)[^.,;\n]{0,40}", r"tatouage (?:représentant|avec)[^.,;\n]{0,40}", r"Tätowierung (?:mit|eines?)[^.,;\n]{0,40}",
    ],
}
_RX = [(tipo, re.compile(r"(?<!\w)(?:" + r"|".join(f"(?:{r})" for r in regole) + r")(?!\w)" + _CODA, re.I)) for tipo, regole in _REGOLE.items()]
_FINE = re.compile(r"(?:[ \t]+(?:e|ed|o|di|del|della|a|al|alla|il|la|lo|in|con|che|per|da|dal|un|una|and|or|of|the|to|in|with|et|de|la|le|und|der|die|das|mit|im))+$", re.I)


def trova(testo: str, massimo: int = 40) -> List[Dict[str, object]]:
    """Frasi da guardare a mano: [{"tipo", "testo", "inizio", "fine"}], una volta ciascuna, nell'ordine del testo."""
    trovati, visti = [], set()
    for tipo, rx in _RX:
        for m in rx.finditer(testo or ""):
            frase = _FINE.sub("", m.group(0).strip())
            if not frase or frase.casefold() in visti:
                continue
            visti.add(frase.casefold())
            inizio = testo.index(frase, m.start())
            trovati.append({"tipo": tipo, "testo": frase, "inizio": inizio, "fine": inizio + len(frase)})
    fuori, fine = [], -1
    for t in sorted(trovati, key=lambda t: (t["inizio"], -t["fine"])):
        if t["fine"] > fine:            # una frase dentro l'altra si dice una volta sola
            fuori.append(t)
            fine = t["fine"]
    return fuori[:massimo]
