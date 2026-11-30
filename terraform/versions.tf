terraform {
  required_version = ">= 1.5.0"

  required_providers {
    docker = {
      source  = "kreuzwerker/docker"
      version = "~> 3.6"
    }
  }
}

# Sans valeur, le provider lit DOCKER_HOST puis prend le socket Unix par défaut.
# Sous Windows (Docker Desktop) : npipe:////./pipe/dockerDesktopLinuxEngine
provider "docker" {
  host = var.docker_host
}
