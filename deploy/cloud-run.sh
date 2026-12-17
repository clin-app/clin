#!/usr/bin/env bash
# Mette in servizio la piattaforma Clin su Cloud Run, in Belgio (europe-west1), con i dati in MongoDB. Si puo' rilanciare: aggiorna.
#
#   deploy/cloud-run.sh PROGETTO EMAIL_AMMINISTRATORE [EMAIL_MITTENTE]
#   CLIN_RISCRIVI=clin-mongo deploy/cloud-run.sh …      chiede di nuovo quel segreto (clin-mongo o clin-smtp)
#   CLIN_CLUSTER=utente@server.mongodb.net deploy/cloud-run.sh …      di MongoDB chiede solo la password
#   CLIN_POSTA=utente@server:465 deploy/cloud-run.sh …      del server di posta chiede solo la password
#   CLIN_LIBERA=1 deploy/cloud-run.sh …      apre l'iscrizione a tutti
#
# Il progetto Google Cloud deve esistere e avere la fatturazione attiva. Gli indirizzi di MongoDB e del server di posta si
# scrivono qui nel terminale la prima volta (non si vedono mentre si scrivono) e restano in Secret Manager, in UE.
set -euo pipefail
progetto=${1:?progetto Google Cloud}; admin=${2:?email del primo amministratore}; mittente=${3:-}
regione=europe-west1; servizio=clin
g() { gcloud --project "$progetto" --quiet "$@"; }
qui=$(cd "$(dirname "$0")/.." && pwd)

g services enable run.googleapis.com cloudbuild.googleapis.com artifactregistry.googleapis.com secretmanager.googleapis.com
numero=$(gcloud projects describe "$progetto" --format='value(projectNumber)')
conto="clin-servizio@$progetto.iam.gserviceaccount.com"      # account senza altri ruoli: legge solo i suoi segreti
g iam service-accounts describe "$conto" >/dev/null 2>&1 || g iam service-accounts create clin-servizio --display-name "Clin"

# chi costruisce l'immagine: nei progetti nuovi non sempre ha gia' il permesso
g projects add-iam-policy-binding "$progetto" --member "serviceAccount:$numero-compute@developer.gserviceaccount.com" --role roles/run.builder --condition None >/dev/null

segreto() {      # nome, domanda
  local c=; g secrets describe "$1" >/dev/null 2>&1 && c=1
  if [ -z "$c" ] || [ "${CLIN_RISCRIVI:-}" = "$1" ]; then
    local v; read -rsp "$2: " v; echo
    [ -n "$v" ] || return 1
    echo "Ricevuti ${#v} caratteri."      # una password incollata due volte si riconosce da qui
    local w; w=$(printf %s "$v" | python3 -c 'import sys,urllib.parse as u; print(u.quote(sys.stdin.read().strip(), safe=""))')
    if [ "$1" = clin-mongo ] && [ -n "${CLIN_CLUSTER:-}" ]; then      # utente@server gia' noti: si e' chiesta solo la password
      v="mongodb+srv://${CLIN_CLUSTER%@*}:$w@${CLIN_CLUSTER##*@}/clin?retryWrites=true&w=majority"
    elif [ "$1" = clin-smtp ] && [ -n "${CLIN_POSTA:-}" ]; then      # l'utente puo' contenere una chiocciola
      local n=${CLIN_POSTA%@*}; v="smtps://${n//@/%40}:$w@${CLIN_POSTA##*@}"
    fi
    [ -n "$c" ] || g secrets create "$1" --replication-policy user-managed --locations "$regione" >/dev/null
    printf %s "$v" | g secrets versions add "$1" --data-file=- >/dev/null
  fi
  g secrets add-iam-policy-binding "$1" --member "serviceAccount:$conto" --role roles/secretmanager.secretAccessor >/dev/null
}
domanda="Indirizzo di MongoDB (mongodb+srv://…)"; [ -z "${CLIN_CLUSTER:-}" ] || domanda="Password di ${CLIN_CLUSTER%@*} su MongoDB"
segreto clin-mongo "$domanda" || { echo "Senza MongoDB i dati andrebbero persi a ogni riavvio."; exit 1; }
segreti=CLIN_MONGO=clin-mongo:latest; variabili="CLIN_INDIRIZZO=https://$servizio-$numero.$regione.run.app,CLIN_PROXY=1,CLIN_ADMIN=$admin"
domanda="Server di posta (smtps://utente:password@server:465), invio per saltare"; [ -z "${CLIN_POSTA:-}" ] || domanda="Chiave di invio di ${CLIN_POSTA%@*}"
if segreto clin-smtp "$domanda"; then
  [ -n "$mittente" ] || { echo "Manca EMAIL_MITTENTE, l'indirizzo da cui partono i messaggi."; exit 1; }
  segreti+=,CLIN_SMTP=clin-smtp:latest; variabili+=",CLIN_MITTENTE=$mittente"
  [ -z "${CLIN_LIBERA:-}" ] || variabili+=",CLIN_LIBERA=1"      # iscrizione aperta a tutti: solo se chiesta, e solo se le email partono
else
  echo "Senza posta l'iscrizione resta chiusa; il collegamento dell'amministratore esce nei registri del servizio."
fi

# parte solo cio' che il Dockerfile copia
tmp=$(mktemp -d); trap 'rm -rf "$tmp"' EXIT
(cd "$qui" && tar cf - --exclude __pycache__ $(sed -n 's/^COPY \(.*\) [^ ]*$/\1/p' piattaforma/Dockerfile)) | tar xf - -C "$tmp"
cp "$qui/piattaforma/Dockerfile" "$tmp/Dockerfile"
# una sola istanza: i dati stanno in memoria e MongoDB ne e' la copia sicura
g run deploy "$servizio" --source "$tmp" --region "$regione" --service-account "$conto" --allow-unauthenticated \
  --min-instances 0 --max-instances 1 --concurrency 16 --memory 512Mi --cpu 1 --timeout 300 \
  --set-env-vars "$variabili" --set-secrets "$segreti"

indirizzo="https://$servizio-$numero.$regione.run.app"
curl -fsS "$indirizzo/v1/chiave" >/dev/null && echo "In servizio: $indirizzo"
echo "Per rendere obbligatorio l'account nelle app:  python3 tools/attiva.py $indirizzo"
