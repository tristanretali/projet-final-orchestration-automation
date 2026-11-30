# Socle de données : réseau, volume PostgreSQL, PostgreSQL et son exporter.
# Les applications (Airflow, API, Prometheus, Grafana) sont gérées par Docker
# Compose, qui rejoint le réseau ci-dessous en le déclarant "external".

locals {
  init_scripts_dir = abspath("${path.module}/../database/init")

  labels = {
    "com.sales-platform.managed-by" = "terraform"
    "com.sales-platform.project"    = var.project_name
  }
}

# ---------------------------------------------------------------------------
# Réseau et volume
# ---------------------------------------------------------------------------

resource "docker_network" "platform" {
  name   = var.network_name
  driver = "bridge"

  dynamic "labels" {
    for_each = local.labels
    content {
      label = labels.key
      value = labels.value
    }
  }
}

# ATTENTION : terraform destroy supprime ce volume, donc les bases sales et
# airflow. Faire une sauvegarde (scripts/backup) avant tout destroy.
resource "docker_volume" "postgres_data" {
  name = "${var.project_name}-pgdata"

  dynamic "labels" {
    for_each = local.labels
    content {
      label = labels.key
      value = labels.value
    }
  }
}

# ---------------------------------------------------------------------------
# Images
# ---------------------------------------------------------------------------

resource "docker_image" "postgres" {
  name         = var.postgres_image
  keep_locally = true
}

resource "docker_image" "postgres_exporter" {
  name         = var.postgres_exporter_image
  keep_locally = true
}

# ---------------------------------------------------------------------------
# PostgreSQL : instance unique, bases sales et airflow
# ---------------------------------------------------------------------------

resource "docker_container" "postgres" {
  name     = "${var.project_name}-postgres"
  image    = docker_image.postgres.image_id
  hostname = "postgres"
  restart  = "unless-stopped"

  # Aucun port publié sur l'hôte : seuls les services du réseau y accèdent.

  env = [
    "POSTGRES_USER=${var.postgres_user}",
    "POSTGRES_PASSWORD=${var.postgres_password}",
    "POSTGRES_DB=sales",
    "AIRFLOW_DB_PASSWORD=${var.airflow_db_password}",
    "EXPORTER_DB_PASSWORD=${var.exporter_db_password}",
  ]

  memory = var.postgres_memory_mb

  networks_advanced {
    name    = docker_network.platform.id
    aliases = ["postgres"]
  }

  volumes {
    volume_name    = docker_volume.postgres_data.name
    container_path = "/var/lib/postgresql/data"
  }

  # Scripts exécutés uniquement au premier démarrage (volume vide).
  volumes {
    host_path      = local.init_scripts_dir
    container_path = "/docker-entrypoint-initdb.d"
    read_only      = true
  }

  healthcheck {
    test         = ["CMD-SHELL", "pg_isready -U \"$POSTGRES_USER\" -d sales"]
    interval     = "10s"
    timeout      = "5s"
    retries      = 5
    start_period = "30s"
  }

  # terraform apply attend l'état "healthy" avant de rendre la main (risque R2).
  wait         = true
  wait_timeout = 120

  dynamic "labels" {
    for_each = local.labels
    content {
      label = labels.key
      value = labels.value
    }
  }
}

# ---------------------------------------------------------------------------
# postgres-exporter : métriques de PostgreSQL pour Prometheus
# ---------------------------------------------------------------------------

resource "docker_container" "postgres_exporter" {
  name     = "${var.project_name}-postgres-exporter"
  image    = docker_image.postgres_exporter.image_id
  hostname = "postgres-exporter"
  restart  = "unless-stopped"

  # Port 9187 non publié : Prometheus le collecte via le réseau interne.

  env = [
    "DATA_SOURCE_URI=postgres:5432/postgres?sslmode=disable",
    "DATA_SOURCE_USER=exporter",
    "DATA_SOURCE_PASS=${var.exporter_db_password}",
  ]

  memory = var.postgres_exporter_memory_mb

  networks_advanced {
    name    = docker_network.platform.id
    aliases = ["postgres-exporter"]
  }

  healthcheck {
    test         = ["CMD", "wget", "-q", "-O", "/dev/null", "http://localhost:9187/metrics"]
    interval     = "15s"
    timeout      = "5s"
    retries      = 3
    start_period = "10s"
  }

  depends_on = [docker_container.postgres]

  dynamic "labels" {
    for_each = local.labels
    content {
      label = labels.key
      value = labels.value
    }
  }
}
