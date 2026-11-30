# Cadrage : plateforme de données d'un réseau de magasins

**Module :** Infrastructure Orchestration & Automation
**Cas d'usage :** A, ventes d'un réseau de magasins
**Équipe :** Tristan RETALI et Abdoul DIAW

## 1. Contexte et périmètre

### 1.1 Cas d'usage

Chaque magasin d'un réseau fictif dépose un fichier de ventes par jour. La plateforme contrôle et nettoie ces fichiers, calcule le chiffre d'affaires (CA) par magasin et par produit, stocke les résultats dans PostgreSQL et les expose par une API en lecture seule.

La logique métier reste volontairement simple : l'effort porte sur l'orchestration, le déploiement, la supervision et la sécurité.

### 1.2 Données

Les données sont entièrement fictives et seront produites par un script rendu avec le code.

- **Format :** un fichier CSV par magasin et par jour, une ligne par article vendu.
- **Volume visé :** 10 magasins × environ 1 000 lignes par jour, avec au moins 7 jours d'historique, soit environ 70 000 lignes.

| Colonne | Description | Règle de validité |
|---|---|---|
| `ticket_id` | Identifiant du ticket | Obligatoire |
| `line_no` | Numéro de ligne dans le ticket | Obligatoire, entier ≥ 1 |
| `store_id` | Code du magasin | Obligatoire, magasin connu |
| `sold_at` | Date et heure de la vente | Obligatoire, non située dans le futur |
| `product_id` | Code du produit | Obligatoire |
| `quantity` | Quantité vendue | Entier de 1 à 100 |
| `unit_price` | Prix unitaire en euros | Supérieur à 0, au plus 10 000 |

Une ligne est identifiée par le triplet `(store_id, ticket_id, line_no)`. Les bornes sont des hypothèses métier de départ.

Des anomalies seront injectées volontairement (valeurs manquantes, doublons, valeurs hors plage), avec deux profils : un profil **normal** (environ 1 à 2 % de lignes invalides) et un profil **corrompu** (environ 20 %) pour provoquer l'échec du contrôle de qualité.

### 1.3 Objectifs

| Objectif | Critère de réussite |
|---|---|
| Déploiement reproductible | Démarrage depuis un dossier neuf en suivant uniquement le README |
| Traitement automatique | DAG planifié, avec reprises, qui alimente PostgreSQL sans intervention |
| Qualité des données | Un lot non conforme fait échouer le DAG et n'atteint pas les tables de résultats |
| Rejouabilité | Rejouer un lot ne crée aucun doublon |
| Supervision | Dashboard chargé au démarrage, chaque alerte déclenchée au moins une fois en test |
| Sécurité et résilience | Audit d'au moins 8 constats, restauration testée et chronométrée |
| Optimisation | Une amélioration chiffrée avant et après, et une amélioration opérationnelle |

## 2. Architecture

### 2.1 Outils retenus

| Besoin | Outil | Justification |
|---|---|---|
| Orchestration | Airflow | Exécute des tâches en parallèle sans la charge d'un broker et de workers Celery |
| Stockage | PostgreSQL | Recommandé par l'énoncé, adapté aux agrégations SQL |
| API | FastAPI (Python) | Légère et simple à instrumenter |
| Conteneurisation | Docker Compose | Gère les services applicatifs |
| Infrastructure en code | Terraform, provider Docker | Gère le socle de données |
| Supervision | Prometheus et Grafana | Outils du module |

Les versions précises des images seront fixées dans le code, en partant de celles des TP.

### 2.2 Schéma

![Schéma d'architecture de la plateforme](architecture_projet.jpeg)

Les flèches indiquent le sens des données, sauf pour la collecte, les requêtes et la lecture par l'API, orientées depuis le service qui les lance.

### 2.3 Services

| Service | Rôle | Géré par | Port publié sur l'hôte (`127.0.0.1`) |
|---|---|---|---|
| `postgres` | Instance unique : bases `sales` (métier) et `airflow` (métadonnées) | Terraform | aucun |
| `postgres-exporter` | Métriques de PostgreSQL | Terraform | aucun |
| `airflow-webserver` | Interface Airflow | Compose | 8080 |
| `airflow-scheduler` | Planification et exécution des tâches | Compose | aucun |
| `api` | Consultation du CA et métriques métier | Compose | 8000 |
| `statsd-exporter` | Conversion des métriques Airflow pour Prometheus | Compose | aucun |
| `prometheus` | Collecte et règles d'alerte | Compose | 9090 |
| `grafana` | Dashboard | Compose | 3000 |

Un conteneur éphémère d'initialisation d'Airflow s'ajoutera à cette liste. Les noms des services Airflow dépendront de la version retenue.

Une seule instance PostgreSQL héberge deux bases distinctes : cela limite la consommation de mémoire et le nombre de services à exploiter, tout en séparant les données et les droits. En contrepartie, l'instance est un point de défaillance unique : si elle tombe, Airflow et l'accès aux données métier sont interrompus. Les deux bases partagent aussi les mêmes ressources.

### 2.4 Répartition entre Terraform et Docker Compose

- **Terraform** gère le socle, qui change rarement et porte les données : le réseau, le volume PostgreSQL. Il couvre ainsi le minimum demandé (un réseau, un volume, deux conteneurs).
- **Docker Compose** gère les applications, redéployées souvent.
- **Aucune ressource n'est gérée deux fois :** Compose déclare le réseau de Terraform comme `external` et s'y connecte sans le gérer.
- **Ordre de démarrage :** `terraform apply`, puis `docker compose up`, enchaînés par un script unique. À l'arrêt, l'ordre est inversé.

Cette séparation se transpose au cloud : le socle correspondrait à un réseau et à une base managée, les applications à un déploiement distinct.

### 2.5 DAG Airflow prévu

```mermaid
flowchart LR
    A[detect_files] --> B[load_staging] --> C[clean_transform] --> D{quality_check} --> E[load_sales]
    E --> F[aggregate_by_store]
    E --> G[aggregate_by_product]
    F --> H[finalize_run]
    G --> H
```

- **Parallélisme :** les deux agrégations sont indépendantes.
- **Planification :** toutes les 10 minutes pour la démonstration. En production, une exécution quotidienne après l'arrivée des fichiers suffirait. Une exécution sans nouveau fichier est enregistrée comme réussie.
- **Nettoyage :** `clean_transform` écarte les lignes invalides vers une table de rejets, avec le motif, et enregistre les compteurs.
- **Contrôle de qualité :** `quality_check` échoue si le taux de rejet dépasse 5 %, ou si les données nettoyées contiennent encore des doublons, des valeurs critiques manquantes ou des valeurs hors plage. Les données ne sont alors pas publiées.
- **Reprises :** 2 reprises espacées d'une minute pour les erreurs transitoires, aucune sur `quality_check`, dont l'échec sur un même lot est déterministe.
- **Échecs :** un callback journalise l'incident et l'enregistre en base si celle-ci est disponible. Les fichiers d'un lot refusé sont marqués comme tels et ne sont pas repris automatiquement.
- **Idempotence :** la clé unique des ventes et le recalcul des agrégats par date évitent les doublons.
- **Traçabilité :** chaque vente conserve son fichier source, l'identifiant d'exécution et sa date de chargement.

Tables prévues : ventes brutes et ventes nettoyées (zone tampon), ventes validées, rejets, CA par magasin et par jour, CA par produit et par jour, suivi des fichiers et des exécutions.

### 2.6 Sécurité et gouvernance

- Secrets dans un `.env` non versionné, accompagné d'un `.env.example`. Terraform les reçoit par des variables `TF_VAR_*` déclarées `sensitive`.
- Ports limités aux interfaces utiles et liés à `127.0.0.1`. Aucune base n'est publiée.
- Rôles PostgreSQL à droits limités : un rôle pour les métadonnées d'Airflow (base `airflow`), écriture dans `sales` pour l'ETL, lecture seule des résultats et du suivi pour l'API, rôle de supervision pour l'exporter.
- Droit de connexion par défaut (`PUBLIC`) retiré sur les deux bases, puis accordé aux seuls rôles qui en ont besoin. Le superutilisateur est réservé à l'administration.
- API exécutée par un utilisateur non root.

| Donnée | Accès | Conservation visée |
|---|---|---|
| Fichiers CSV sources | ETL (lecture) | 30 jours |
| Zone tampon et rejets | ETL | 30 jours |
| Ventes détaillées | ETL | 13 mois |
| Agrégats de CA | ETL (écriture), API (lecture) | 3 ans |

Ces durées sont des propositions. Le mécanisme de purge reste à définir.

### 2.7 Supervision prévue

**Cibles :** `api`, `postgres-exporter` et `statsd-exporter`.

**Métriques métier :** l'API lit la table de suivi des exécutions et expose les lignes traitées, les lignes rejetées, la durée du traitement et la date de la dernière réussite. Ce choix évite d'ajouter un Pushgateway. En contrepartie, ces métriques sont indisponibles si l'API tombe.

| Alerte prévue | Condition envisagée | Incident de test |
|---|---|---|
| Taux de rejet élevé (flux) | Plus de 5 % sur le dernier lot traité | Déposer un lot corrompu |
| Pipeline en retard (flux) | Aucune exécution réussie depuis 30 minutes | Arrêter le scheduler |
| API indisponible | Cible `api` injoignable pendant 1 minute | Arrêter l'API |
| PostgreSQL indisponible | `pg_up` à 0 pendant 1 minute | Arrêter `postgres` |

L'arrêt de `postgres` affecte aussi Airflow et l'API. Le test devra relever les effets en cascade et vérifier le retour à la normale.

### 2.8 Résilience et optimisation

| Cible provisoire | Valeur | Justification |
|---|---|---|
| RPO | 24 h | Sauvegarde quotidienne par `pg_dump`. Les ventes postérieures peuvent être rejouées tant que les CSV sources sont disponibles |
| RTO | 15 min | La consultation du CA n'est pas critique à la minute près, et le volume reste faible |

La sauvegarde portera sur la base `sales` et sera stockée hors du volume PostgreSQL. La restauration sera testée et chronométrée. La base `airflow` ne sera pas sauvegardée : elle pourra être réinitialisée, au prix de la perte de l'historique d'Airflow.

| Piste d'optimisation | Mesure envisagée |
|---|---|
| Chargement par `COPY` au lieu d'insertions ligne par ligne | Durée de `load_staging` sur un même lot, médiane de plusieurs exécutions |
| Index sur les ventes (date, magasin) | `EXPLAIN ANALYZE` d'un recalcul filtré, avant et après |
| Déploiement par un script unique (efficacité opérationnelle) | Nombre d'étapes manuelles et durée du déploiement |

Le gain n'est pas acquis, en particulier pour l'index sur ce volume : seuls les résultats mesurés seront retenus.

## 3. Risques anticipés

| # | Risque | Probabilité | Impact | Parade |
|---|---|---|---|---|
| R1 | Mémoire insuffisante, Airflow instable | Élevée | Élevé | Allouer si possible 6 Go à Docker (4 Go au minimum), fixer des limites, mesurer la consommation tôt |
| R2 | Compose démarre avant que le socle Terraform soit prêt, ce qui bloque Airflow (`depends_on` ne couvre pas les conteneurs de Terraform) | Moyenne | Élevé | Script unique, healthchecks, attente de l'état sain par Terraform |
| R3 | Le provider Docker ne trouve pas le socket, dont le chemin varie selon la machine | Moyenne | Moyen | Rendre l'adresse configurable par une variable, tester sur les deux postes |
| R4 | Secrets exposés dans Git, le zip ou le `.tfstate`, qui les contient en clair | Moyenne | Élevé | `.gitignore` dès le départ, contrôle du contenu du zip |
| R5 | `terraform destroy` supprime le volume PostgreSQL, donc les deux bases | Moyenne | Élevé | Sauvegarder hors du volume avant tout `destroy`, avertir dans le README |
| R6 | Doublons après une reprise ou un rejeu | Moyenne | Élevé | Traitement idempotent, clé unique, test de rejeu |
| R7 | Alertes jamais déclenchées ou fausses alertes | Moyenne | Élevé | Provoquer chaque incident, noter le délai et conserver une capture |
| R8 | Manque de temps (environ 14 h) | Élevée | Élevé | Obtenir d'abord un pipeline minimal de bout en bout, réduire les améliorations facultatives |
| R9 | La plateforme ne démarre pas chez le correcteur (droits sur les volumes, architecture processeur, ports occupés) | Moyenne | Élevé | Test depuis un dossier neuf, si possible sur la seconde machine, prérequis documentés |
| R10 | Une seule personne maîtrise une partie de la plateforme | Moyenne | Moyen | Relecture croisée et point commun à chaque demi-journée |
| R11 | Panne ou saturation de l'instance PostgreSQL unique, qui touche à la fois Airflow et les données métier | Moyenne | Élevé | Healthcheck, politique de redémarrage, limites de ressources mesurées, test de panne |

## 4. Répartition des tâches

- **Tristan (T) :** flux de données (générateur, schéma SQL, DAG, qualité, API) et optimisation.
- **Abdoul DIAW :** infrastructure (Compose, Terraform) et supervision.

| Demi-journée | Tristan | Abdoul DIAW | En commun | Jalon |
|---|---|---|---|---|
| Jour 5, matin | Générateur de données, schéma SQL | Premier `docker-compose.yml` | Cadrage, validation, dépôt Git | Cadrage validé, premiers services démarrés |
| Jour 5, après-midi | DAG de bout en bout, contrôle de qualité, API | Terraform, intégration avec Compose | Test d'intégration | Une donnée va du CSV à l'API |
| Jour 6, matin | Métriques métier, optimisation, rôles SQL | Prometheus, Grafana, alertes, sauvegarde et restauration | Audit, corrections, tests d'incident | Alertes et restauration prouvées |
| Jour 6, après-midi | Rapport : sections 3 et 7 | Rapport : sections 4 et 5 | Sections 1, 2, 6, 8 et 9, README, test depuis zéro, zip | Livrable vérifié |

Chaque membre relit le travail de l'autre et doit pouvoir expliquer tous les fichiers rendus. Les captures et les commandes sont conservées au fil de l'eau. Le tableau de répartition du rapport reflétera le travail réellement effectué.

## 5. Points à faire valider avant de coder

1. Le cas d'usage A, avec les données et le périmètre décrits.
2. L'instance PostgreSQL unique à deux bases, et la répartition entre Terraform (socle de données) et Docker Compose (applications).
3. La planification toutes les 10 minutes pour la démonstration.
4. L'exposition des métriques métier par l'API à partir de la table de suivi.
5. Le seuil de rejet de 5 % et les cibles provisoires de RPO (24 h) et de RTO (15 min).
