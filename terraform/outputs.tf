output "network_name" {
  description = "Réseau à déclarer en external dans docker-compose.yml."
  value       = docker_network.platform.name
}

output "postgres_volume_name" {
  description = "Volume des données PostgreSQL (supprimé par terraform destroy)."
  value       = docker_volume.postgres_data.name
}

output "postgres_container_name" {
  description = "Conteneur PostgreSQL (pour docker exec, pg_dump, tests de panne)."
  value       = docker_container.postgres.name
}

output "postgres_host" {
  description = "Adresse de PostgreSQL depuis le réseau Docker."
  value       = "postgres:5432"
}

output "postgres_exporter_container_name" {
  description = "Conteneur postgres-exporter."
  value       = docker_container.postgres_exporter.name
}

output "postgres_exporter_target" {
  description = "Cible à déclarer dans prometheus.yml."
  value       = "postgres-exporter:9187"
}
