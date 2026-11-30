# ---------------------------------------------------------------------------
# Connexion au démon Docker
# ---------------------------------------------------------------------------

variable "docker_host" {
  description = "Adresse du démon Docker. null = DOCKER_HOST ou socket Unix par défaut."
  type        = string
  default     = null
}

# ---------------------------------------------------------------------------
# Nommage
# ---------------------------------------------------------------------------

variable "project_name" {
  description = "Préfixe des ressources Docker créées par Terraform."
  type        = string
  default     = "sales-platform"
}

variable "network_name" {
  description = "Nom du réseau partagé. Docker Compose le déclare en external."
  type        = string
  default     = "sales-platform-net"
}

# ---------------------------------------------------------------------------
# Images (versions figées, jamais latest)
# ---------------------------------------------------------------------------

variable "postgres_image" {
  description = "Image PostgreSQL."
  type        = string
  default     = "postgres:16.4"

  validation {
    condition     = !endswith(var.postgres_image, ":latest") && strcontains(var.postgres_image, ":")
    error_message = "L'image doit porter une version précise (pas de latest)."
  }
}

variable "postgres_exporter_image" {
  description = "Image de l'exporter Prometheus pour PostgreSQL."
  type        = string
  default     = "quay.io/prometheuscommunity/postgres-exporter:v0.15.0"

  validation {
    condition     = !endswith(var.postgres_exporter_image, ":latest") && strcontains(var.postgres_exporter_image, ":")
    error_message = "L'image doit porter une version précise (pas de latest)."
  }
}

# ---------------------------------------------------------------------------
# Ressources
# ---------------------------------------------------------------------------

variable "postgres_memory_mb" {
  description = "Limite mémoire du conteneur PostgreSQL (Mo)."
  type        = number
  default     = 1024
}

variable "postgres_exporter_memory_mb" {
  description = "Limite mémoire du conteneur postgres-exporter (Mo)."
  type        = number
  default     = 128
}

# ---------------------------------------------------------------------------
# Secrets : fournis par TF_VAR_* (lus depuis .env par le script de déploiement)
# ---------------------------------------------------------------------------

variable "postgres_user" {
  description = "Superutilisateur PostgreSQL, réservé à l'administration."
  type        = string
  default     = "postgres"
}

variable "postgres_password" {
  description = "Mot de passe du superutilisateur PostgreSQL."
  type        = string
  sensitive   = true
}

variable "airflow_db_password" {
  description = "Mot de passe du rôle airflow (base de métadonnées)."
  type        = string
  sensitive   = true
}

variable "exporter_db_password" {
  description = "Mot de passe du rôle de supervision utilisé par postgres-exporter."
  type        = string
  sensitive   = true
}
